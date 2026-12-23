import argparse
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass
from functools import partial
from datetime import datetime
import json
from math import isfinite
from pathlib import Path
import re
import signal
import sys
from tempfile import NamedTemporaryFile
from time import CLOCK_BOOTTIME, clock_gettime, monotonic, sleep

import psutil
import yaml

from .appearance import Appearance, dashboard_appearance
from .live_profile import atomic_write, live_session, publish, revision
from .preferences import effective_profile, metric_visibility, preferences
from .network import NetworkSampler, selected_interfaces
from .panel import panel_text
from .servers import server_collector
from .syncthing import syncthing_collector
from .weather import weather_collector


def read_config(path: Path) -> dict:
    return parse_config(path.read_text(encoding="utf-8"))


def parse_config(text: str) -> dict:
    try:
        config = yaml.safe_load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        location = f", строка {mark.line + 1}, столбец {mark.column + 1}" if mark else ""
        raise ValueError(f"некорректный YAML{location}") from None

    if not isinstance(config, dict):
        raise ValueError("корень конфигурации должен быть словарём")
    version = config.get("schema_version")
    if type(version) is not int or version != 1:
        raise ValueError("schema_version должна быть целым числом 1")
    return config


def read_theme(dashboard: dict, directory: Path) -> tuple[dict, Path | None]:
    if "theme" not in dashboard:
        return {}, None
    name = dashboard["theme"]
    if not isinstance(name, str) or not name.strip():
        raise ValueError("dashboard.theme должна быть непустым путём к файлу темы")
    path = directory / name
    try:
        return read_config(path), path
    except (OSError, ValueError) as error:
        raise ValueError(f"dashboard.theme ({path}): {error}") from error


def theme_settings(dashboard: dict, directory: Path) -> tuple[str | int, ...]:
    theme, path = read_theme(dashboard, directory)
    for section in ("colors", "font", "layout"):
        if not isinstance(theme.get(section, {}), dict):
            raise ValueError(f"{path}: {section} должен быть словарём")

    defaults = {"panel": "#17232D", "text": "#E9F0F3", "accent": "#5CC8BA"}
    colors = theme.get("colors", {})
    for key in defaults:
        color = colors.get(key, defaults[key])
        if not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError(f"{path}: colors.{key} должен быть цветом в формате #RRGGBB")
        defaults[key] = color

    font = theme.get("font", {})
    sizes = []
    for key in ("size_pt", "heading_size_pt"):
        size = font.get(key, 11)
        if type(size) is not int or not 1 <= size <= 96:
            raise ValueError(f"{path}: font.{key} должен быть целым числом от 1 до 96")
        sizes.append(size)

    layout = theme.get("layout", {})
    padding = layout.get("padding_px", 12)
    if type(padding) is not int or not 0 <= padding <= 32767:
        raise ValueError(f"{path}: layout.padding_px должен быть целым числом от 0 до 32767")
    opacity = layout.get("opacity", 0.90)
    if type(opacity) not in (int, float) or not 0 <= opacity <= 1:
        raise ValueError(f"{path}: layout.opacity должна быть числом от 0 до 1")
    return *defaults.values(), *sizes, padding, round(opacity * 255)


def panel_layout(config: dict, directory: Path) -> tuple[str | int, ...]:
    appearance = dashboard_appearance(config)
    dashboard = config.get("dashboard", {})
    position = dashboard.get("position", "left")
    if position not in ("left", "right", "middle_left"):
        raise ValueError("dashboard.position должна быть left, right или middle_left")
    width = dashboard.get("width_px", 0)
    if type(width) is not int or not 0 <= width <= 32767:
        raise ValueError("dashboard.width_px должна быть целым числом от 0 до 32767")
    refresh = dashboard.get("refresh_seconds", 1)
    if type(refresh) is not int or not 1 <= refresh <= 2**31 - 1:
        raise ValueError("dashboard.refresh_seconds должна быть целым числом от 1 до 2147483647")
    gaps = []
    for key in ("gap_x_px", "gap_y_px"):
        value = dashboard.get(key, "auto")
        if value != "auto" and (type(value) is not int or not 0 <= value <= 32767):
            raise ValueError(f"dashboard.{key} должен быть целым числом от 0 до 32767 или auto")
        gaps.append(value)
    return position, width, refresh, *gaps, *theme_settings(dashboard, directory), appearance.logo, appearance.title


def enabled_modules(config: dict, *, watch: bool) -> dict[str, int]:
    modules = config.get("modules")
    if not isinstance(modules, list):
        raise ValueError("modules должен быть списком")

    seen = set()
    enabled = {}
    for index, module in enumerate(modules):
        field = f"modules[{index}]"
        if not isinstance(module, dict):
            raise ValueError(f"{field} должен быть словарём")
        module_id = module.get("id")
        if not isinstance(module_id, str) or not module_id.strip():
            raise ValueError(f"{field}.id должен быть непустой строкой")
        if module_id in seen:
            raise ValueError(f"{field}.id повторяет идентификатор {module_id!r}")
        seen.add(module_id)
        if not isinstance(module.get("enabled"), bool):
            raise ValueError(f"{field}.enabled должен быть true или false")
        if module["enabled"]:
            interval = module.get("interval_seconds")
            if watch and (type(interval) is not int or not 1 <= interval <= sys.maxsize):
                raise ValueError(f"{field}.interval_seconds должен быть положительным целым числом")
            enabled[module_id] = interval if watch else 0
    return enabled


def clock_metrics() -> dict:
    return {"local_time": datetime.now().astimezone().isoformat(timespec="seconds")}


def cpu_temperature() -> float | None:
    try:
        sensors = psutil.sensors_temperatures()
    except (OSError, psutil.Error):
        return None

    # Prefer package readings, then fall back to identified CPU cores.
    preferred = []
    fallback = []
    for driver in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal"):
        for reading in sensors.get(driver, ()):
            if reading.current is None or not isfinite(reading.current):
                continue
            label = reading.label.lower()
            readings = preferred if label.startswith("package") or label == "tdie" else fallback
            readings.append(reading.current)
    return max(preferred or fallback, default=None)


def system_metrics(disks=()) -> dict:
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    extra_disks = []
    mounted = {item.mountpoint for item in psutil.disk_partitions(all=True)} if disks else set()
    for entry in disks:
        path = entry["path"]
        percent = None
        if path == "/":
            percent = disk.percent
        elif path in mounted:
            try:
                percent = psutil.disk_usage(path).percent
            except OSError:
                pass
        extra_disks.append({**entry, "percent": percent})
    return {
        **({"disks": extra_disks} if disks else {}),
        "cpu_percent": psutil.cpu_percent(interval=0.1),
        "memory_total_bytes": memory.total,
        "memory_available_bytes": memory.available,
        "memory_percent": memory.percent,
        "root_disk_total_bytes": disk.total,
        "root_disk_used_bytes": disk.used,
        "root_disk_percent": disk.percent,
        "cpu_temperature_celsius": cpu_temperature(),
        "uptime_seconds": int(clock_gettime(CLOCK_BOOTTIME)),
    }


def write_snapshot(text: str, output: Path | None) -> None:
    if output is None:
        print(text, flush=True)
        return

    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text + "\n")
            stream.close()
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)


def module_result(metrics: dict) -> dict:
    return {
        "status": "ok" if metrics and "reason" not in metrics else "unavailable",
        "metrics": metrics,
    }


@dataclass
class CollectionPlan:
    modules: dict
    collectors: dict[str, Callable[[], dict]]
    signatures: dict
    display: dict
    appearance: Appearance


def prepare_config(config: dict, directory: Path, *, watch: bool, layout: bool) -> CollectionPlan:
    settings = preferences(config)
    config = effective_profile(config)
    if layout:
        panel_layout(config, directory)
    modules = enabled_modules(config, watch=watch)
    entries = {item["id"]: item for item in config["modules"]}
    visibility = metric_visibility(settings, modules)
    for module, fields in (
        ("system", ("cpu", "ram", "disk", "cpu_temperature", "uptime")),
        ("network", ("download", "upload")),
    ):
        if module not in modules and any(visibility[field] for field in fields):
            interval = entries.get(module, {}).get("interval_seconds", 5)
            if type(interval) is not int or interval < 1 or interval > sys.maxsize:
                raise ValueError(f"{module}.interval_seconds: ожидается положительное целое число")
            modules[module] = interval if watch else 0

    disks = settings.get("disks", [])
    collectors = {"clock": clock_metrics, "system": partial(system_metrics, disks)}
    if "network" in modules:
        interfaces = selected_interfaces(config) if "network" in entries else None
        collectors["network"] = NetworkSampler(interfaces, watch=watch)
    if "servers" in modules:
        collectors["servers"] = server_collector(config, directory)
    if "syncthing" in modules:
        collectors["syncthing"] = syncthing_collector(config, directory)
    if "weather" in modules:
        collector = weather_collector(config)
        if collector is None:
            del modules["weather"]
        else:
            collectors["weather"] = collector
    unsupported = [module for module in modules if module not in collectors]
    if unsupported:
        raise ValueError(f"модули пока не поддерживаются: {', '.join(unsupported)}")

    signatures = {name: (interval, entries.get(name)) for name, interval in modules.items()}
    if "system" in signatures:
        signatures["system"] += (disks,)
    display = {
        "section_titles": settings.get("section_titles", {}),
        "visibility": visibility,
        "language": settings.get("language", "legacy"),
        "unit": settings.get("temperature_unit", "C"),
    }
    return CollectionPlan(modules, collectors, signatures, display, dashboard_appearance(config))


def write_appearance(appearance: Appearance, output: Path) -> None:
    logo = appearance.logo
    if appearance.png is not None:
        logo = "logo-" + revision(appearance.png) + ".png"
        path = output.parent / logo
        if not path.exists():
            atomic_write(path, appearance.png)
    atomic_write(output, f"{logo} {appearance.title}\n".encode())


def collect(
    plan: CollectionPlan,
    *,
    watch: bool,
    format_name: str,
    output: Path | None,
    pool: ThreadPoolExecutor,
    reload_profile=None,
    acknowledge=None,
    appearance_output: Path | None = None,
) -> None:
    deadlines = dict.fromkeys(plan.modules, 0.0)
    snapshot = dict.fromkeys(plan.modules)
    background_modules = {"servers", "syncthing", "weather"}
    pending = {}
    retired = {}
    last_write = -float("inf")
    if appearance_output is not None:
        write_appearance(plan.appearance, appearance_output)

    while True:
        candidate = reload_profile() if reload_profile else None
        if candidate is not None:
            unchanged = {name for name, sig in candidate.signatures.items()
                         if plan.signatures.get(name) == sig}
            for name in unchanged:
                candidate.collectors[name] = plan.collectors[name]
            for name in pending.keys() - unchanged:
                retired[name] = pending.pop(name)
            deadlines = {name: deadlines[name] if name in unchanged else 0.0 for name in candidate.modules}
            snapshot = {name: snapshot[name] if name in unchanged else None for name in candidate.modules}
            if appearance_output is not None and candidate.appearance != plan.appearance:
                write_appearance(candidate.appearance, appearance_output)
            plan = candidate

        updated = candidate is not None
        for module, interval in plan.modules.items():
            if module in retired:
                if not retired[module].done():
                    snapshot[module] = {"status": "pending", "metrics": {}}
                    continue
                retired.pop(module)
            if module in pending:
                if pending[module].done():
                    snapshot[module] = module_result(pending.pop(module).result())
                    deadlines[module] = monotonic() + interval
                    updated = True
                continue
            if monotonic() < deadlines[module]:
                continue
            if watch and module in background_modules:
                pending[module] = pool.submit(plan.collectors[module])
                if snapshot[module] is None:
                    snapshot[module] = {"status": "pending", "metrics": {}}
                    updated = True
                continue
            try:
                metrics = plan.collectors[module]()
            except (OSError, psutil.Error):
                metrics = {}
            snapshot[module] = module_result(metrics)
            deadlines[module] = monotonic() + interval
            updated = True

        if updated or not watch or (output is not None and monotonic() - last_write >= 2):
            text = panel_text(snapshot, styled=output is not None, **plan.display) if format_name == "panel" else json.dumps(
                snapshot, ensure_ascii=False, indent=None if watch and output is None else 2
            )
            write_snapshot(text, output)
            last_write = monotonic()
            if acknowledge:
                acknowledge()

        if not watch or (not plan.modules and output is None):
            return
        now = monotonic()
        next_update = min(
            (deadline for name, deadline in deadlines.items() if name not in pending),
            default=now + 5,
        )
        if pending or retired:
            next_update = min(next_update, now + 0.25)
        if output is not None:
            next_update = min(next_update, last_write + 2)
        sleep(max(0, min(0.5 if reload_profile else 5, next_update - now)))


class LiveReload:
    def __init__(self, profile: Path, status: Path, data: bytes):
        self.profile = profile
        self.status = status
        self.current = revision(data)
        self.unconfirmed = self.current

    def check(self):
        try:
            data = self.profile.read_bytes()
        except OSError:
            return None
        digest = revision(data)
        if digest == self.current:
            return None
        self.current = digest
        try:
            plan = prepare_config(parse_config(data.decode()), self.profile.parent, watch=True, layout=True)
        except (OSError, ValueError):
            publish(self.status, digest, False)
            return None
        self.unconfirmed = digest
        return plan

    def acknowledge(self):
        if self.unconfirmed is not None:
            publish(self.status, self.unconfirmed, True)
            self.unconfirmed = None


def main() -> int:
    parser = argparse.ArgumentParser(description="Снимок локальных метрик DeskTelemetry")
    parser.add_argument("--config", type=Path, default=Path("config/dashboard.yaml"))
    parser.add_argument("--format", choices=("json", "panel"), default="json")
    parser.add_argument("--watch", action="store_true", help="обновлять модули по их интервалам")
    parser.add_argument("--output", type=Path, help="атомарно сохранять последний снимок в файл")
    parser.add_argument("--appearance-output", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--live-settings", action="store_true", help="перечитывать профиль и подтверждать изменения")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--layout", action="store_true", help="вывести параметры окна для запуска Conky")
    mode.add_argument("--check-config", action="store_true", help="проверить конфигурацию без сбора метрик")
    args = parser.parse_args()

    if args.live_settings and (not args.watch or args.output is None or args.layout or args.check_config):
        parser.error("--live-settings требует --watch и --output")
    args.config = args.config.resolve()
    try:
        if args.output and args.output.resolve() == args.config:
            raise ValueError("файл снимка должен отличаться от файла конфигурации")
        if args.appearance_output and args.appearance_output.resolve() in (args.config, args.output and args.output.resolve()):
            raise ValueError("Файл заголовка должен отличаться от файла профиля и снимка.")
        with live_session(args.config) if args.live_settings else nullcontext() as status:
            data = args.config.read_bytes()
            config = parse_config(data.decode())
            if args.layout:
                print(*panel_layout(config, args.config.parent))
                return 0
            plan = prepare_config(config, args.config.parent, watch=args.watch or args.check_config,
                                  layout=args.check_config)
            if args.check_config:
                print(f"{args.config}: конфигурация корректна")
                return 0
            reload = LiveReload(args.config, status, data) if status is not None else None
            signal.signal(signal.SIGTERM, stop)
            with ThreadPoolExecutor(max_workers=3) as pool:
                collect(plan, watch=args.watch, format_name=args.format, output=args.output, pool=pool,
                        reload_profile=reload.check if reload else None,
                        acknowledge=reload.acknowledge if reload else None,
                        appearance_output=args.appearance_output)
    except KeyboardInterrupt:
        return 0
    except OSError as error:
        print(f"{args.config}: {error}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"{args.config}: {error}", file=sys.stderr)
        return 2
    return 0


def stop(signum, frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    raise SystemExit(main())
