from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from shlex import quote
import subprocess


REMOTE_SAMPLE = """
import json
import shutil
import time

def cpu():
    with open('/proc/stat') as source:
        fields = list(map(int, source.readline().split()[1:9]))
    return sum(fields), fields[3] + fields[4]

total_before, idle_before = cpu()
time.sleep(0.5)
total, idle = cpu()
with open('/proc/meminfo') as source:
    memory = dict(line.split(':', 1) for line in source)
memory_total = int(memory['MemTotal'].split()[0])
memory_available = int(memory['MemAvailable'].split()[0])
disk = shutil.disk_usage('/')
with open('/proc/uptime') as source:
    uptime = int(float(source.read().split()[0]))
print(json.dumps({
    'cpu_percent': 100 * (1 - (idle - idle_before) / max(1, total - total_before)),
    'memory_percent': 100 * (1 - memory_available / memory_total),
    'disk_percent': 100 * disk.used / disk.total,
    'uptime_seconds': uptime,
}))
"""


@dataclass(frozen=True)
class Target:
    name: str
    host: str | None
    username: str | None
    port: int | None
    key: Path | None
    jump_host: str | None = None


def server_collector(config: dict, directory: Path):
    index, module = next(
        (index, module) for index, module in enumerate(config["modules"])
        if module["id"] == "servers"
    )
    field = f"modules[{index}]"
    timeout = module.get("timeout_seconds", 8)
    if type(timeout) is not int or not 1 <= timeout <= 30:
        raise ValueError(f"{field}.timeout_seconds должен быть целым числом от 1 до 30")
    entries = module.get("targets")
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{field}.targets должен быть непустым списком")

    targets = []
    names = set()
    for position, entry in enumerate(entries):
        item = f"{field}.targets[{position}]"
        if not isinstance(entry, dict):
            raise ValueError(f"{item} должен быть словарём")
        name = entry.get("name")
        if (
            not isinstance(name, str) or not 1 <= len(name.strip()) <= 32
            or any(not char.isprintable() for char in name) or name.strip() in names
        ):
            raise ValueError(f"{item}.name: укажите уникальное имя длиной до 32 символов")
        names.add(name.strip())
        if entry.get("adapter", "ssh") != "ssh":
            raise ValueError(f"{item}.adapter: доступен только ssh")
        host = entry.get("host")
        if "host" not in entry or (
            host is not None and (
                not isinstance(host, str) or not re.fullmatch(r"[A-Za-z0-9:][A-Za-z0-9.:%_-]*", host)
                or host.rstrip(".").lower().endswith(".example")
            )
        ):
            raise ValueError(f"{item}.host: укажите реальный адрес, SSH-алиас или null")
        username = entry.get("username")
        if username is not None and (
            not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", username)
        ):
            raise ValueError(f"{item}.username: недопустимое имя SSH-пользователя")
        port = entry.get("port")
        if port is not None and (type(port) is not int or not 1 <= port <= 65535):
            raise ValueError(f"{item}.port должен быть целым числом от 1 до 65535")
        jump_host = entry.get("jump_host")
        if jump_host is not None and (
            not isinstance(jump_host, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", jump_host)
        ):
            raise ValueError(f"{item}.jump_host: укажите SSH-алиас переходника")
        identity = entry.get("identity_file")
        if identity is not None and (not isinstance(identity, str) or not identity.strip() or "\0" in identity):
            raise ValueError(f"{item}.identity_file: укажите путь к ключу")
        key = directory / Path(identity).expanduser() if identity is not None else None
        targets.append(Target(name.strip(), host, username, port, key, jump_host))

    last_success = {}

    def measure(target: Target) -> dict:
        result = sample(target, timeout)
        return {**result, "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    def collect():
        with ThreadPoolExecutor(max_workers=min(len(targets), 4)) as pool:
            results = list(pool.map(measure, targets))
        for result in results:
            name = result["name"]
            if result["status"] == "ok":
                last_success[name] = result
            elif name in last_success:
                previous = last_success[name]
                result.update(
                    status="stale",
                    last_successful_at=previous["checked_at"],
                    last_metrics=previous["metrics"],
                )
        return {"targets": results}
    return collect


def sample(target: Target, timeout: int) -> dict:
    if target.host is None:
        return {"name": target.name, "status": "unconfigured"}

    args = [
        "ssh", "-T", "-a", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", "ClearAllForwardings=yes", "-o", "PermitLocalCommand=no",
        "-o", f"ConnectTimeout={timeout}",
    ]
    if target.username is not None:
        args.extend(("-l", target.username))
    if target.port is not None:
        args.extend(("-p", str(target.port)))
    if target.jump_host is not None:
        args.extend(("-J", target.jump_host))
    if target.key is not None:
        if not target.key.is_file():
            return {"name": target.name, "status": "unavailable", "reason": "SSH key not found"}
        args.extend(("-o", "IdentitiesOnly=yes", "-i", str(target.key)))
    args.extend(("--", target.host, "python3 -c " + quote(REMOTE_SAMPLE)))

    try:
        result = subprocess.run(args, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"name": target.name, "status": "unavailable", "reason": "SSH timeout"}
    except OSError:
        return {"name": target.name, "status": "unavailable", "reason": "SSH unavailable"}
    if result.returncode:
        reason = "SSH access failed" if result.returncode == 255 else "Remote collection failed"
        return {"name": target.name, "status": "unavailable", "reason": reason}
    try:
        metrics = json.loads(result.stdout)
        for key in ("cpu_percent", "memory_percent", "disk_percent"):
            if type(metrics[key]) not in (int, float) or not 0 <= metrics[key] <= 100:
                raise ValueError(key)
        if type(metrics["uptime_seconds"]) is not int or metrics["uptime_seconds"] < 0:
            raise ValueError("uptime_seconds")
        metrics = {key: metrics[key] for key in ("cpu_percent", "memory_percent", "disk_percent", "uptime_seconds")}
    except (KeyError, TypeError, ValueError):
        return {"name": target.name, "status": "unavailable", "reason": "Invalid VPS response"}
    return {"name": target.name, "status": "ok", "metrics": metrics}
