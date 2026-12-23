"""Shared configuration for the Settings window and the dashboard."""
from copy import deepcopy
from pathlib import PurePosixPath

SYSTEM_FIELDS = ("cpu", "ram", "disk", "cpu_temperature", "uptime")
NETWORK_FIELDS = ("download", "upload")
MODULE_FIELDS = {
    "weather": ("enabled", "locations"),
    "syncthing": ("enabled", "endpoint", "peer", "folders", "sync_buttons", "api_key_config", "api_key_env"),
    "servers": ("enabled", "targets"),
}


def preferences(config: dict) -> dict:
    settings = config.get("settings", {})
    if not isinstance(settings, dict):
        raise ValueError("settings: ожидается словарь")
    titles = settings.get("section_titles", {})
    if not isinstance(titles, dict) or any(
        k not in ("system", "weather", "syncthing", "servers") or
        not isinstance(v, str) or not v.isprintable() or "$" in v or len(v) > 22
        for k, v in titles.items()
    ):
        raise ValueError("Название раздела / Section name: 1–22 символа / characters, без / no $")
    visibility = settings.get("visibility", {})
    if not isinstance(visibility, dict) or any(
        key not in SYSTEM_FIELDS + NETWORK_FIELDS or type(value) is not bool
        for key, value in visibility.items()
    ):
        raise ValueError("settings.visibility: неизвестный показатель или значение")
    disks = settings.get("disks", [{"path": "/", "name": "Disk"}])
    if not isinstance(disks, list) or (not disks and visibility.get("disk", True)):
        raise ValueError("settings.disks: выберите хотя бы одну файловую систему")
    seen = set()
    for disk in disks:
        if not isinstance(disk, dict):
            raise ValueError("settings.disks: ожидаются точка монтирования и имя")
        path, name = disk.get("path"), disk.get("name")
        if (not isinstance(path, str) or not path.startswith("/") or not path.isprintable()
                or str(PurePosixPath(path)) != path or ".." in PurePosixPath(path).parts or path in seen
                or not isinstance(name, str) or not name.strip() or not name.isprintable() or len(name) > 16):
            raise ValueError("settings.disks: укажите уникальные абсолютные пути и имена длиной до 16 знаков")
        seen.add(path)
    if settings.get("language", "legacy") not in ("legacy", "ru", "en"):
        raise ValueError("settings.language: доступны ru и en")
    if settings.get("temperature_unit", "C") not in ("C", "F"):
        raise ValueError("settings.temperature_unit: доступны C и F")
    return settings


def effective_profile(config: dict) -> dict:
    settings = preferences(config)
    overrides = settings.get("modules", {})
    if not isinstance(overrides, dict) or any(
        key not in MODULE_FIELDS or not isinstance(value, dict)
        or any(field not in MODULE_FIELDS[key] for field in value)
        for key, value in overrides.items()
    ):
        raise ValueError("settings.modules: неизвестный модуль или параметр")
    if not overrides:
        return config
    profile = deepcopy(config)
    modules = profile.get("modules")
    if not isinstance(modules, list):
        raise ValueError("modules должен быть списком")
    existing = {entry.get("id"): entry for entry in modules
                if isinstance(entry, dict) and isinstance(entry.get("id"), str)}
    for key, override in overrides.items():
        if key not in existing:
            module = {"id": key, "enabled": False, "interval_seconds": {
                "weather": 900, "syncthing": 30, "servers": 60,
            }[key]}
            modules.append(module)
        else:
            module = existing[key]
        module.update(override)
    return profile


def metric_visibility(settings: dict, enabled) -> dict[str, bool]:
    overrides = settings.get("visibility", {})
    return {
        field: overrides.get(field, module in enabled)
        for module, fields in (("system", SYSTEM_FIELDS), ("network", NETWORK_FIELDS))
        for field in fields
    }


def temperature(value: float, unit: str) -> int:
    return round(value if unit == "C" else value * 9 / 5 + 32)
