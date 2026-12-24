"""Offline regression tests for DeskTelemetry. No access to real Syncthing or Thunderbird."""
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
from urllib.parse import urlparse, parse_qs

from desktelemetry import syncthing as st
from desktelemetry.panel import panel_text
from desktelemetry.preferences import preferences

folder = dict(id="f", label="Projects", devices=[dict(deviceID="phone")])
archive = dict(id="thunderbird-archive", paused=True, devices=folder["devices"])
conn = dict(connected=False)
remote = dict(remoteState="valid", completion=100, needItems=0, needDeletes=0)
local = dict(completion=100, needItems=0, needDeletes=0)
status = dict(state="idle")
scans = []
pending = {"files": []}


class API:
    def open(self, req, timeout):
        u = urlparse(req.full_url)
        query = parse_qs(u.query)
        if req.method == "POST":
            assert u.path == "/rest/db/scan"
            scans.append(query)
            return BytesIO()
        if u.path == "/rest/db/remoteneed":
            assert query == dict(folder=["f"], device=["phone"], page=["1"], perpage=["1"])
            if isinstance(pending, Exception):
                raise pending
            return BytesIO(json.dumps(pending).encode())
        return BytesIO(json.dumps({
            "config/folders": [folder, archive],
            "config/devices": [dict(deviceID="phone", name="Huawei")],
            "system/connections": {"connections": {"phone": conn}},
            "db/completion": remote if "device" in query else local,
            "db/status": status,
        }[u.path.removeprefix("/rest/")]).encode())


module = dict(id="syncthing", folders=["Projects", archive["id"]], peer="Huawei",
              archive_status_file="legacy", enabled=True)
with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_STATE_HOME=tmp,
        DESKTELEMETRY_SYNCTHING_API_KEY="fake"), patch.object(st, "build_opener", return_value=API()), \
        patch.object(st, "archive_ready", return_value=True):
    def read():
        return st.syncthing_collector({"modules": [module]}, Path(tmp))
    off, tb = read()()["folders"]
    assert off["state"] == "Peer offline" and "confirmed_at" not in off
    assert tb["name"] == "Thunderbird" and read()(tb["button"]) == {"archive": True}
    conn["connected"] = True
    for left, right, expected in [(100, 67.8, 67), (0, 100, 0), (99.99, 100, 99), (45, 34, 34)]:
        local["completion"], remote["completion"] = left, right
        metrics = read()()
        item = metrics["folders"][0]
        assert item["state"] == "Syncing" and item["progress"] == expected
        assert "confirmed_at" not in item
        for lang, label in [("ru", "Обмен"), ("en", "Syncing")]:
            text = panel_text(dict(syncthing=dict(status="ok", metrics=metrics)), language=lang)
            assert f"{label} {expected}%" in text and len(text.splitlines()[1]) == 33
    del module["peer"]
    assert read()()["folders"][0]["progress"] == 45
    module["peer"] = "Huawei"
    local["completion"] = 100
    for bad in (None, True, -1, 101, float("nan")):
        remote["completion"] = bad
        assert read()()["folders"][0]["state"] == "Unavailable"
    remote["completion"] = 100
    remote["needDeletes"] = 1
    assert read()()["folders"][0]["state"] == "Checking"
    remote["needDeletes"] = 0
    status["pullErrors"] = 1
    assert read()()["folders"][0]["state"] == "Unavailable"
    status["pullErrors"] = 0
    # Syncthing 1.29.5 reports 100% and zero needItems during the first upload.
    remote.update(sequence=0, globalItems=1)
    pending = {"files": [{"name": "out"}]}
    metrics = read()()
    assert metrics["folders"][0] == {"name": "Projects", "state": "Syncing"}
    for lang, label in [("ru", "Обмен"), ("en", "Syncing")]:
        line = panel_text(dict(syncthing=dict(status="ok", metrics=metrics)), language=lang).splitlines()[1]
        assert label in line and "%" not in line
    for pending in (None, {}, {"files": None}, {"files": "bad"}, TimeoutError()):
        assert read()()["folders"][0] == {"name": "Projects", "state": "Checking"}
    conn["connected"] = False
    assert "confirmed_at" not in read()()["folders"][0]
    conn["connected"] = True
    pending = {"files": []}
    remote["sequence"] = 1
    stamp = read()()["folders"][0]["confirmed_at"]
    conn["connected"] = False
    metrics = read()()
    assert metrics["folders"][0]["confirmed_at"] == stamp
    assert st.confirmation("http://127.0.0.1:8384", "other", "f", False) is None
    module["sync_buttons"] = ["Projects"]
    item, hidden = read()()["folders"]
    assert "button" not in hidden and read()(tb["button"]).get("reason")
    assert read()(item["button"])["scanned"] and scans == [{"folder": ["f"]}]
    folder["paused"] = True
    assert not read()(item["button"]).get("scanned") and len(scans) == 1
    snap = dict(system=dict(status="ok", metrics=dict(cpu_percent=1, memory_percent=2,
                root_disk_percent=3, uptime_seconds=10, cpu_temperature_celsius=45)),
                network=dict(status="ok", metrics=dict(received_bytes=0, sent_bytes=0)),
                syncthing=dict(status="ok", metrics=metrics), servers=dict(status="pending", metrics={}),
                weather=dict(status="pending", metrics={}))
    titles = dict(system="System!", syncthing="Синхронизация", servers="VPS", weather="Прогноз")
    for lang in ("ru","en"):
        text = panel_text(snap, language=lang, section_titles=titles, styled=True)
        rendered = subprocess.check_output(["awk", "-v", "body_size=11", "-f", "scripts/style-panel.awk"],
                                           input=text, text=True)
        for value in (*titles.values(), "CPU Temp", "Uptime", "Download", "Upload", "[Sync]",
                      st.datetime.fromisoformat(stamp).strftime("%d.%m.%Y %H:%M")):
            assert value in rendered, value
        assert "@section" not in rendered and "@sync" not in rendered
    assert "СЕРВЕРЫ" in panel_text(snap, language="ru")
    for value in ("$exec", "a\nb", "A"*23):
        try:
            preferences({"settings": {"section_titles": {"system": value}}})
        except ValueError:
            continue
        raise AssertionError(value)
print("Dashboard headings, labels, offline history, peer isolation and button dispatch OK")
