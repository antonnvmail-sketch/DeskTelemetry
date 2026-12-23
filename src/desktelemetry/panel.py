from datetime import datetime

from .preferences import temperature

MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
ROW_WIDTH = 33
RUSSIAN_STATUS = {
    "Unavailable": "Нет данных", "API unavailable": "API недоступен",
    "API key unavailable": "Нет ключа API", "Peer not found": "Устройство не найдено",
    "Peer offline": "Устройство не в сети", "Not shared": "Нет общего доступа",
    "Synced": "Готово", "Syncing": "Обмен", "Paused": "Пауза",
    "Checking": "Проверка", "Verified": "Проверено",
    "SSH key not found": "Нет ключа SSH", "SSH timeout": "Тайм-аут SSH",
    "SSH unavailable": "SSH недоступен", "SSH access failed": "Ошибка входа SSH",
    "Remote collection failed": "Ошибка опроса", "Invalid VPS response": "Неверный ответ VPS",
}


def gibibytes(value: int) -> str:
    return f"{value / 1024**3:.2f} GiB"


def uptime_text(seconds: int) -> str:
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    clock = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{days}d {clock}" if days else clock


def transfer_rate(value: float | None) -> str:
    if value is None:
        return "—"
    if value >= 1024**2:
        return f"{value / 1024**2:.2f} MiB/s"
    return f"{value / 1024:.2f} KiB/s"


def metric_row(label: str, value: str) -> str:
    return label + " " * max(1, ROW_WIDTH - len(label) - len(value)) + value


def utilization_row(label: str, percent: float) -> str:
    width = 12
    filled = round(min(100, max(0, percent)) * width / 100)
    bar = "▃" * filled + "▂" * (width - filled)
    return f"{label:<8}{bar}{percent:>12.0f}%"


def temperature_text(value, unit, separator="") -> str:
    return "—" if value is None else f"{temperature(value, unit)}{separator}°{unit}"


def system_lines(metrics: dict, visible, language: str, unit: str) -> list[str]:
    labels = ("CPU Temp", "Uptime")
    rows = []
    if visible("cpu"):
        rows.append(utilization_row("CPU", metrics["cpu_percent"]))
    if visible("ram"):
        rows.append(utilization_row("RAM", metrics["memory_percent"]))
    if visible("disk"):
        disks = metrics.get("disks", [{"name": "Disk", "percent": metrics["root_disk_percent"]}])
        for disk in disks:
            name, percent = disk["name"], disk["percent"]
            if name == "Disk" and percent is not None:
                rows.append(utilization_row(name, percent))
            else:
                rows.append(metric_row(name, "—" if percent is None else f"{percent:.0f}%"))
    if visible("cpu_temperature"):
        rows.append(metric_row(labels[0], temperature_text(metrics["cpu_temperature_celsius"], unit, " ")))
    if visible("uptime"):
        uptime = uptime_text(metrics["uptime_seconds"])
        rows.append(metric_row(labels[1], uptime))
    return [("SYSTEM" if language == "en" else "СИСТЕМА"), *rows] if rows else []


def network_lines(metrics: dict, visible, language: str) -> list[str]:
    rows = []
    labels = ("Download", "Upload")
    for field, count, label in zip(("download", "upload"), ("received_bytes", "sent_bytes"), labels):
        if visible(field):
            speed = field + "_bytes_per_second"
            value = transfer_rate(metrics[speed]) if speed in metrics else gibibytes(metrics[count])
            rows.append(metric_row(label, value))
    return rows


def panel_text(snapshot: dict, *, section_titles=None, styled=False, visibility=None, language="legacy", unit="C") -> str:
    if not snapshot:
        return "Нет активных модулей" if language == "ru" else "No enabled modules"

    def visible(field):
        return visibility is None or visibility[field]

    def heading(key, default):
        title = (section_titles or {}).get(key, "").strip() or default
        return f"@section:{key}\t{title}" if styled else title

    display = []
    system_heading = False
    for module, entry in snapshot.items():
        if module in ("servers", "syncthing", "weather"):
            continue
        if entry["status"] != "ok":
            fields = {
                "system": ("cpu", "ram", "disk", "cpu_temperature", "uptime"),
                "network": ("download", "upload"),
            }
            if module in fields and not any(visible(field) for field in fields[module]):
                continue
            labels = ("Часы", "Система", "Сеть") if language == "ru" else ("Clock", "System", "Network")
            label = dict(zip(("clock", "system", "network"), labels))[module]
            display.append(metric_row(label, "Нет данных" if language == "ru" else "Unavailable"))
            continue

        metrics = entry["metrics"]
        if module == "clock":
            local_time = datetime.fromisoformat(metrics["local_time"])
            date = (local_time.strftime("%d.%m.%Y") if language == "ru"
                    else f"{local_time.day} {MONTHS[local_time.month - 1]} {local_time.year}")
            display.append(metric_row(local_time.strftime("%H:%M:%S"), date))
        elif module == "system":
            rows = system_lines(metrics, visible, language, unit)
            if rows:
                rows[0] = heading("system", rows[0])
                system_heading = True
                display.extend(rows)
        elif module == "network":
            rows = network_lines(metrics, visible, language)
            if rows and not system_heading:
                display.append(heading("system", "СИСТЕМА" if language == "ru" else "SYSTEM"))
                system_heading = True
            display.extend(rows)

    for module, render in (("syncthing", syncthing_lines), ("servers", server_lines), ("weather", weather_lines)):
        if module in snapshot:
            if display:
                display.append("─" * ROW_WIDTH)
            rows = (render(snapshot[module], language, unit, styled=styled) if module == "syncthing"
                    else render(snapshot[module], language, unit))
            rows[0] = heading(module, rows[0])
            display.extend(rows)
    return "\n".join(display)


def server_lines(entry: dict, language="legacy", _unit="C") -> list[str]:
    title = "СЕРВЕРЫ" if language == "ru" else "SERVERS"
    if entry["status"] != "ok":
        message = "Waiting for data" if entry["status"] == "pending" else "Unavailable"
        return [title, {"Waiting for data": "Ожидание данных", "Unavailable": "Нет данных"}[message] if language == "ru" else message]

    lines = [title]
    targets = entry["metrics"]["targets"]
    if any(target["status"] == "ok" for target in targets):
        lines.append(f"{'':15}{'CPU':>6}{'RAM':>6}{'Disk':>6}")
    for target in targets:
        name = target["name"]
        name = name if len(name) <= 6 else name[:5] + "…"
        if target["status"] == "unconfigured":
            message = "Нет настроек" if language == "ru" else "Not configured"
            lines.append(f"· {name:<6} {message}")
            continue
        if target["status"] == "stale":
            last_success = datetime.fromisoformat(target["last_successful_at"]).astimezone()
            if language == "ru":
                status = f"УСТАР. {last_success:%d.%m %H:%M}"
            else:
                month = MONTHS[last_success.month - 1][:3]
                status = f"STALE  last {last_success.day} {month} {last_success:%H:%M}"
            lines.append(f"◐ {name:<6} {status}")
            continue
        if target["status"] != "ok":
            reason = target["reason"]
            lines.append(f"○ {name:<6} {RUSSIAN_STATUS.get(reason, reason) if language == 'ru' else reason}")
            continue
        metrics = target["metrics"]
        cpu, ram, disk = (f"{metrics[key]:.0f}%" for key in ("cpu_percent", "memory_percent", "disk_percent"))
        status = "В СЕТИ" if language == "ru" else "ONLINE"
        lines.append(f"● {name:<6} {status}{cpu:>6}{ram:>6}{disk:>6}")
    return lines


def syncthing_lines(entry: dict, language="legacy", _unit="C", *, styled=False) -> list[str]:
    if entry["status"] == "pending":
        return ["SYNCTHING", "Ожидание данных" if language == "ru" else "Waiting for data"]
    metrics = entry["metrics"]
    if "folders" not in metrics:
        reason = metrics.get("reason", "Unavailable")
        return ["SYNCTHING", RUSSIAN_STATUS.get(reason, reason) if language == "ru" else reason]

    lines = ["SYNCTHING"]
    for folder in metrics["folders"]:
        state = folder["state"]
        icon = {
            "Synced": "●", "Verified": "●", "Syncing": "◐", "Paused": "◐",
            "Checking": "◐",
        }.get(state, "○")
        if state == "Peer offline":
            icon = "◌"
        name = folder["name"]
        button = folder.get("button")
        value = RUSSIAN_STATUS.get(state, state) if language == "ru" else state
        if state == "Syncing" and folder.get("progress") is not None:
            value += f" {folder['progress']}%"
        elif state in ("Synced", "Peer offline") and folder.get("confirmed_at"):
            updated = datetime.fromisoformat(folder["confirmed_at"]).astimezone()
            value = updated.strftime("%d.%m.%Y %H:%M")
        elif state == "Peer offline":
            value = "Нет истории" if language == "ru" else "No history"
        elif state == "Synced" and folder.get("last_synced_file_at"):
            updated = datetime.fromisoformat(folder["last_synced_file_at"]).astimezone()
            value = updated.strftime("%d.%m.%Y %H:%M")
        if button:
            if state == "Peer offline" and not folder.get("confirmed_at"):
                value = "—"
            value += " [Sync]"
        limit = max(4, min(15, ROW_WIDTH - len(value) - 3))
        if len(name) > limit:
            name = name[:limit - 1] + "…"
        prefix = f"@sync:{button}\t" if styled and button else ""
        lines.append(prefix + metric_row(f"{icon} {name}", value))
    return lines


def weather_icon(code: int, is_day: bool) -> str:
    if code == 0:
        return "☀" if is_day else "☾"
    if code in (1, 2):
        return "◑" if is_day else "◒"
    if code == 3:
        return "☁"
    if code in (45, 48):
        return "≋"
    if code in (71, 73, 75, 77, 85, 86):
        return "❄"
    if code >= 95:
        return "ϟ"
    if 51 <= code <= 82:
        return "☂"
    return "·"


def weather_lines(entry: dict, language="legacy", unit="C") -> list[str]:
    if language == "en":
        title, today, tomorrow, pending, unavailable = "WEATHER", "Today", "Tomorrow", "Waiting for forecast", "Unavailable"
    else:
        title, today, tomorrow, pending, unavailable = "ПОГОДА", "Сегодня", "Завтра", "Загрузка прогноза", "Нет данных"
    if entry["status"] != "ok":
        return [title, pending if entry["status"] == "pending" else unavailable]

    lines = [title, f"{'':17}{today:>7}│{tomorrow:>9}"]
    for place in entry["metrics"]["locations"]:
        name = place["name"]
        name = name if len(name) <= 15 else name[:14] + "…"
        if place["status"] != "ok":
            lines.append(metric_row(f"○ {name}", unavailable))
            continue
        icon = weather_icon(place["weather_code"], place["is_day"])
        now = temperature_text(place["temperature_celsius"], unit)
        low = temperature(place["tomorrow_min_celsius"], unit)
        high = temperature(place["tomorrow_max_celsius"], unit)
        forecast = f"{low}/{high}°{unit}"
        label = f"{icon} {name}"
        lines.append(f"{label:17}{now:>7}│{forecast:>9}")
    return lines
