from datetime import datetime
import json
import hashlib
from .live_profile import atomic_write
import subprocess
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
    buttons = module.get("sync_buttons", ["thunderbird-archive"] if module.get("archive_status_file") else [])
    if not isinstance(buttons, list) or not all(isinstance(b, str) for b in buttons):
        raise ValueError("sync_buttons: expected folder names")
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

    def collect(action=None):
        key = os.getenv(key_env)
        if not key and key_path is not None:
            try:
                key = ElementTree.parse(key_path).findtext("gui/apikey")
            except (OSError, ElementTree.ParseError):
                pass
        if not key or not key.isascii() or not key.isprintable():
            return {"reason": "API key unavailable"}

        def get(path, *, scan=False, **query):
            url = endpoint.rstrip("/") + "/rest/" + path
            if query:
                url += "?" + urlencode(query)
            request = Request(url, headers={"X-API-Key": key}, method="POST" if scan else "GET")
            with api.open(request, timeout=30 if scan else 2) as result:
                if scan:
                    return {"scanned": True}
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

            results = []
            for name in names:
                folder = find_item(folders, name, "id", "label")
                ident = folder.get("id") if folder else None
                archive = name == "thunderbird-archive" or ident == "thunderbird-archive"
                shared = bool(folder and (not device or any(
                    d.get("deviceID") == device for d in folder.get("devices", []))))
                token = digest(endpoint, device, ident, name) if shared and ident and name in buttons else None
                if action is not None:
                    if token != action:
                        continue
                    if archive:
                        if not folder.get("paused") or not archive_ready():
                            return {"reason": "Archive unavailable"}
                        return {"archive": True}
                    if folder.get("paused"):
                        return {"reason": "Paused"}
                    return get("db/scan", folder=ident, scan=True)
                state, progress = folder_state(get, folders, name, device, connected)
                result = {"name": "Thunderbird" if archive else name, "state": state}
                if progress is not None:
                    result["progress"] = progress
                if token and ((archive and state == "Paused" and archive_ready()) or
                              (not archive and state in ("Synced", "Syncing", "Peer offline"))):
                    result["button"] = token
                if device and shared and state in ("Synced", "Peer offline"):
                    stamp = confirmation(endpoint, device, ident, state == "Synced")
                    if stamp:
                        result["confirmed_at"] = stamp
                results.append(result)
            if action is not None:
                return {"reason": "Folder unavailable"}
            if not device and any(result["state"] == "Synced" for result in results):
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


def folder_state(get, folders, label, device, connected) -> tuple[str, int | None]:
    folder = find_item(folders, label, "id", "label")
    if folder is None:
        return "Unavailable", None
    if folder.get("paused"):
        return "Paused", None
    if device is not None:
        if not any(item.get("deviceID") == device for item in folder.get("devices", [])):
            return "Not shared", None
        if not connected:
            return "Peer offline", None
    try:
        local = get("db/completion", folder=folder["id"])
        remote = get("db/completion", folder=folder["id"], device=device) if device else None
    except HTTPError:
        return "Unavailable", None
    if device and not isinstance(remote, dict):
        return "Unavailable", None
    if remote is not None:
        state = remote.get("remoteState")
        if state == "paused":
            return "Paused", None
        if state == "notSharing":
            return "Not shared", None
        if state != "valid":
            return "Unavailable", None
    samples = (local,) if remote is None else (local, remote)
    # A completed local copy does not imply that the peer has caught up.
    percentages = [sample.get("completion") for sample in samples]
    if any(type(v) not in (int, float) or not 0 <= v <= 100 for v in percentages):
        return "Unavailable", None
    progress = min(percentages)
    if progress < 100:
        return "Syncing", int(progress)
    if any(sample.get("needItems") != 0 or sample.get("needDeletes") != 0 for sample in samples):
        return "Checking", None
    if device:
        status = get("db/status", folder=folder["id"])
        if status.get("pullErrors") or status.get("invalid") or status.get("state") == "error":
            return "Unavailable", None
        if status.get("state") != "idle" or status.get("needTotalItems") or status.get("receiveOnlyTotalItems"):
            return "Checking", None
        # On a peer's first index, completion can report 100% while a file
        # is still being sent. Only one outstanding item is needed to veto it.
        try:
            pending = get("db/remoteneed", folder=folder["id"], device=device, page=1, perpage=1)
        except (OSError, ValueError):
            return "Checking", None
        if not isinstance(pending, dict) or not isinstance(pending.get("files"), list):
            return "Checking", None
        if pending["files"]:
            return "Syncing", None
    return "Synced", None


def digest(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def archive_ready():
    return all(os.access(Path.home() / ".local/bin" / ("thunderbird-archive-" + suffix), os.X_OK)
               for suffix in ("ssh", "sync"))


def confirmation(endpoint, device, folder_id, complete):
    """Last observed two-sided completion, recorded at most once per minute."""
    root = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
    path = root / "desktelemetry" / "sync" / digest(endpoint.rstrip("/"), device, folder_id)
    now = datetime.now().astimezone().replace(second=0, microsecond=0)
    try:
        saved = datetime.fromisoformat(path.read_text().strip())
        if saved.tzinfo and saved <= now and (not complete or saved == now):
            return saved.isoformat()
    except (ValueError, OSError):
        pass
    if not complete:
        return None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        atomic_write(path, now.isoformat().encode())
    except OSError:
        pass
    return now.isoformat()


def run_action(profile, token):
    from .__main__ import parse_config
    from .preferences import effective_profile
    try:
        config = effective_profile(parse_config(profile.read_text()))
        module = next(m for m in config["modules"] if m["id"] == "syncthing")
        if not module.get("enabled") or not re.fullmatch("[0-9a-f]{64}", token):
            return
        result = syncthing_collector(config, profile.parent)(action=token)
        if result.get("archive"):
            subprocess.run(["sh", "scripts/thunderbird-sync-click.sh"], check=True)
            return
        ru = config.get("settings", {}).get("language") == "ru"
        if result.get("scanned"):
            message = "Проверка папки завершена" if ru else "Folder scan completed"
        else:
            message = "Не удалось проверить папку" if ru else "Could not scan folder"
    except (ValueError, OSError, StopIteration, KeyError, subprocess.SubprocessError):
        message = "Sync unavailable"
    try:
        subprocess.run(["notify-send", "DeskTelemetry", message], check=False)
    except FileNotFoundError:
        print(message)


if __name__ == "__main__":
    import sys
    run_action(Path(sys.argv[1]), sys.argv[2])
