from datetime import datetime
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from xml.etree import ElementTree


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def syncthing_collector(config: dict, directory: Path):
    index, module = next(
        (index, module) for index, module in enumerate(config["modules"]) if module["id"] == "syncthing"
    )
    field = f"modules[{index}]"
    endpoint = module.get("endpoint", "http://127.0.0.1:8384")
    if not isinstance(endpoint, str) or not re.fullmatch(
        r"http://(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?/?", endpoint
    ):
        raise ValueError(f"{field}.endpoint: укажите локальный HTTP-адрес Syncthing")
    try:
        port = urlsplit(endpoint).port
    except ValueError as error:
        raise ValueError(f"{field}.endpoint: недопустимый порт") from error
    if port == 0:
        raise ValueError(f"{field}.endpoint: порт должен быть больше нуля")
    names = module.get("folders")
    if not isinstance(names, list) or not names or any(
        not isinstance(name, str) or not name.strip() or not name.isprintable() for name in names
    ) or len(set(names)) != len(names):
        raise ValueError(f"{field}.folders: укажите список уникальных имён или ID папок")
    peer = module.get("peer")
    if peer is not None and (not isinstance(peer, str) or not peer.strip() or not peer.isprintable()):
        raise ValueError(f"{field}.peer: укажите имя или ID устройства")
    key_env = module.get("api_key_env", "DESKTELEMETRY_SYNCTHING_API_KEY")
    if not isinstance(key_env, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key_env):
        raise ValueError(f"{field}.api_key_env: укажите имя переменной окружения")
    key_config = module.get("api_key_config")
    if key_config is not None and (
        not isinstance(key_config, str) or not key_config.strip() or not key_config.isprintable()
    ):
        raise ValueError(f"{field}.api_key_config: укажите путь к config.xml")
    try:
        key_path = directory / Path(key_config).expanduser() if key_config is not None else None
    except RuntimeError as error:
        raise ValueError(f"{field}.api_key_config: не удалось развернуть путь") from error
    api = build_opener(ProxyHandler({}), NoRedirect())

    def collect():
        key = os.getenv(key_env)
        if not key and key_path is not None:
            try:
                key = ElementTree.parse(key_path).findtext("gui/apikey")
            except (OSError, ElementTree.ParseError):
                pass
        if not key or not key.isascii() or not key.isprintable():
            return {"reason": "API key unavailable"}

        def get(path, **query):
            url = endpoint.rstrip("/") + "/rest/" + path
            if query:
                url += "?" + urlencode(query)
            request = Request(url, headers={"X-API-Key": key}, method="GET")
            with api.open(request, timeout=2) as result:
                return json.load(result)

        try:
            folders = get("config/folders")
            device = None
            connected = False
            if peer is not None:
                device = find_item(get("config/devices"), peer, "deviceID", "name")
                if device is None:
                    return {"reason": "Peer not found"}
                device = device["deviceID"]
                connections = get("system/connections")["connections"]
                connected = connections.get(device, {}).get("connected") is True

            results = [
                {"name": name, "state": folder_state(get, folders, name, device, connected)}
                for name in names
            ]
            if any(result["state"] == "Synced" for result in results):
                add_last_synced_times(get, folders, results)
            return {"folders": results}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {"reason": "API unavailable"}

    return collect


def add_last_synced_times(get, folders, results):
    try:
        stats = get("stats/folder")
        for result in results:
            if result["state"] != "Synced":
                continue
            folder = find_item(folders, result["name"], "id", "label")
            value = stats.get(folder["id"], {}).get("lastFile", {}).get("at")
            if not isinstance(value, str):
                continue
            try:
                timestamp = datetime.fromisoformat(value)
            except ValueError:
                continue
            if timestamp.tzinfo is not None and timestamp.year > 1:
                result["last_synced_file_at"] = timestamp.isoformat(timespec="seconds")
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return


def find_item(items: list[dict], value: str, identifier: str, label: str) -> dict | None:
    match = next((item for item in items if item.get(identifier) == value), None)
    if match is not None:
        return match
    labels = [item for item in items if item.get(label) == value]
    return labels[0] if len(labels) == 1 else None


def folder_state(get, folders, label, device, connected) -> str:
    folder = find_item(folders, label, "id", "label")
    if folder is None:
        return "Unavailable"
    if folder.get("paused"):
        return "Paused"
    if device is not None:
        if not any(item.get("deviceID") == device for item in folder.get("devices", [])):
            return "Not shared"
        if not connected:
            return "Peer offline"
    try:
        local = get("db/completion", folder=folder["id"])
        remote = get("db/completion", folder=folder["id"], device=device) if device else None
    except HTTPError:
        return "Unavailable"
    if remote is not None:
        state = remote.get("remoteState")
        if state == "paused":
            return "Paused"
        if state == "notSharing":
            return "Not shared"
        if state != "valid":
            return "Unavailable"
    for sample in (local,) if remote is None else (local, remote):
        completion = sample.get("completion")
        if type(completion) not in (int, float) or not 0 <= completion <= 100:
            return "Unavailable"
        if completion != 100 or sample.get("needItems") != 0 or sample.get("needDeletes") != 0:
            return "Syncing"
    return "Synced"


