"""Apply a validated profile atomically and acknowledge collector reloads."""
from contextlib import contextmanager, suppress
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from time import monotonic, sleep

import yaml


def atomic_write(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def revision(data: bytes) -> str:
    return sha256(data).hexdigest()


def runtime_paths(profile: Path) -> tuple[Path, Path]:
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
    directory = runtime / f"desktelemetry-reload-{os.getuid()}"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
        raise OSError("Небезопасный каталог подтверждений DeskTelemetry.")
    stem = revision(os.fsencode(profile.resolve()))
    return directory / (stem + ".lock"), directory / (stem + ".json")


@contextmanager
def live_session(profile: Path):
    lock, status = runtime_paths(profile)
    with lock.open("a") as handle:
        flock(handle, LOCK_EX | LOCK_NB)
        try:
            status.unlink(missing_ok=True)
            yield status
        finally:
            status.unlink(missing_ok=True)


def publish(status: Path, digest: str, accepted: bool) -> None:
    atomic_write(status, json.dumps({"revision": digest, "accepted": accepted}).encode())


def live_running(lock: Path) -> bool:
    with lock.open("a") as handle:
        try:
            flock(handle, LOCK_EX | LOCK_NB)
        except BlockingIOError:
            return True
        return False


def update_settings(data: bytes, settings: dict) -> bytes:
    """Replace only the managed YAML block, preserving the original profile."""
    text = data.decode()
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    if root.flow_style:
        profile = yaml.safe_load(text)
        profile["settings"] = settings
        return yaml.safe_dump(profile, allow_unicode=True, sort_keys=False).encode()
    lines = text.splitlines(keepends=True)
    block = yaml.safe_dump({"settings": settings}, allow_unicode=True, sort_keys=False)
    for key, value in root.value:
        if key.value != "settings":
            continue
        end = value.end_mark.line + bool(value.end_mark.column)
        lines[key.start_mark.line:end] = [block]
        break
    else:
        lines.insert(root.start_mark.line, block)
    return "".join(lines).encode()


def save_settings(profile: Path, expected: bytes, settings: dict) -> bool:
    """Return whether a live collector accepted the profile."""
    from .__main__ import parse_config, prepare_config

    profile = profile.resolve()
    with profile.with_name(profile.name + ".settings.lock").open("a") as writer:
        try:
            flock(writer, LOCK_EX | LOCK_NB)
        except BlockingIOError:
            raise ValueError("Профиль уже обновляется. Повторите попытку.") from None
        previous = profile.read_bytes()
        if previous != expected:
            raise ValueError("Профиль изменился на диске. Откройте настройки заново.")
        candidate = update_settings(previous, settings)
        written = parse_config(candidate.decode())
        original = parse_config(previous.decode())
        if written.get("settings") != settings or (
            {key: value for key, value in written.items() if key != "settings"}
            != {key: value for key, value in original.items() if key != "settings"}
        ):
            raise ValueError("Не удалось заменить блок settings без изменения остальных настроек.")
        prepare_config(written, profile.parent, watch=True, layout=True)
        lock, status = runtime_paths(profile)
        online = live_running(lock)
        if candidate == previous:
            return online
        atomic_write(profile.with_name(profile.name + ".last-good"), previous)
        atomic_write(profile, candidate)
        if not online:
            return False

        digest = revision(candidate)
        deadline = monotonic() + 8
        while monotonic() < deadline and live_running(lock):
            with suppress(OSError, ValueError):
                response = json.loads(status.read_bytes())
                if response.get("revision") == digest:
                    if response.get("accepted") is True:
                        return True
                    break
            sleep(0.12)
        if profile.read_bytes() == candidate:
            atomic_write(profile, previous)
            raise ValueError("Панель не подтвердила применение. Исходный профиль восстановлен.")
        raise ValueError("Профиль изменился во время применения. Сверьте его содержимое.")
