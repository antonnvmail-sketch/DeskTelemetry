#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
suite="$PWD/packaging/test-dashboard.py"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export GDK_BACKEND=${GDK_BACKEND:-wayland}
export HOME=$tmp XDG_CONFIG_HOME=$tmp/config XDG_RUNTIME_DIR=$tmp/run XDG_CACHE_HOME=$tmp/cache
mkdir -p -m700 "$XDG_RUNTIME_DIR"
dpkg-deb -x dist/0.1.4/desktelemetry_0.1.4_all.deb "$tmp/root"
cmp LICENSE "$tmp/root/usr/share/doc/desktelemetry/copyright"
cmp LICENSE "$tmp/root/usr/share/doc/desktelemetry/LICENSE"
desktop-file-validate "$tmp"/root/{usr/share/applications,etc/xdg/autostart}/*.desktop
cd "$tmp/root/usr/share/desktelemetry"
export PYTHONPATH=$PWD/src
/usr/bin/python3 -B "$suite"
for file in scripts/*.sh; do bash -n "$file"; done
scripts/run-panel.sh --autostart
test ! -f "$XDG_CONFIG_HOME/desktelemetry/config.yaml"
profile=$(scripts/profile.sh)
scripts/run-panel.sh --autostart
scripts/run-settings.sh --help >/dev/null
/usr/bin/python3 -B -m desktelemetry --config "$profile" --check-config
/usr/bin/python3 -B -m desktelemetry --config "$profile" --format panel > "$tmp/snapshot"
awk -v body_size=11 -v heading_size=13 -f scripts/style-panel.awk "$tmp/snapshot" >/dev/null
cat "$tmp/snapshot"
/usr/bin/python3 -B - <<'PY'
from desktelemetry.settings import SettingsWindow, Adw, default_profile, save_settings
from desktelemetry.__main__ import prepare_config, parse_config
from pathlib import Path
import subprocess
p=default_profile()
assert p.stat().st_mode & 0o077 == 0
plan=prepare_config(parse_config(p.read_text()),p.parent,watch=True,layout=True)
assert set(plan.collectors)=={'clock','network','system'}
from desktelemetry.settings_profile import load_profile
from desktelemetry.settings import Gtk
from time import sleep
settings, modules, visible=load_profile(p.read_bytes())
assert len(visible)==7 and all(visible.values())
assert modules["servers"]["targets"]==modules["syncthing"]["folders"]==[]
assert modules["weather"]["locations"]==[{"enabled":False}]*5
settings.update(language="en", autostart=True)
save_settings(p,p.read_bytes(),settings)
data=p.read_bytes()
subprocess.run(['scripts/profile.sh'],check=True)
assert data==p.read_bytes()
snapshot=p.parent/'panel'
with subprocess.Popen(['/usr/bin/python3','-B','-m','desktelemetry','--config',str(p),'--watch','--format','panel','--live-settings','--output',str(snapshot)]) as proc:
    try:
        for i in range(60):
            if snapshot.exists(): break
            sleep(.1)
        assert "SYSTEM" in snapshot.read_text()
        settings.update(language='ru',autostart=False)
        assert save_settings(p,data,settings)
        for i in range(60):
            if "СИСТЕМА" in snapshot.read_text(): break
            sleep(.1)
        assert "СИСТЕМА" in snapshot.read_text()
    finally:
        proc.terminate()
print("Profile, defaults, persistence and live reload OK")
if Gtk.init_check() and __import__('gi.repository.Gdk',fromlist=['Display']).Display.get_default():
    Adw.init()
    app=Adw.Application()
    app.register(None)
    w=SettingsWindow(app,p)
    assert len(w.metrics)==7 and len(w.forms["weather"].items)==5
    assert w.draft()==w.settings
    w.appearance.section.set_text("System!")
    w.forms["weather"].section.set_text("Прогноз")
    sync=w.forms["syncthing"]
    sync.add_item({"name":"Photos"})
    sync.items[-1][2]["sync"].set_active(True)
    draft=w.draft()
    assert draft["section_titles"]=={"system":"System!","weather":"Прогноз"}
    assert draft["modules"]["syncthing"]["sync_buttons"]==["Photos"]
    assert w.autostart.get_title() == "Запускать при входе в систему"
    from unittest.mock import patch
    from types import SimpleNamespace
    mounts = [SimpleNamespace(mountpoint=m, fstype=t, device="/dev/test") for m,t in
              [("/snap/foo/1","squashfs"), ("/boot/efi","vfat"), ("/media/DVD","iso9660"),
               ("/media/USB","vfat"), ("/home","ext4")]]
    settings.update(language="en")
    save_settings(p,p.read_bytes(),settings)
    with patch("psutil.disk_partitions",return_value=mounts):
        w.build()
    assert set(w.disks) == {"/","/media/USB","/home"}
    assert w.autostart.get_title() == "Start at login"
    theme=Gtk.IconTheme.get_for_display(w.get_display())
    for key,title in zip(["system","weather","syncthing","servers"],["System","Weather","Syncthing","Servers"]):
        tab=w.stack.get_page(w.stack.get_child_by_name(key))
        assert tab.get_title()==title and theme.has_icon(tab.get_icon_name())
    print("GTK, RU/EN, tab icons and disk filters OK")
else:
    print("SKIP GTK window (no display)")
PY
/usr/bin/python3 -B - <<'PY'
import os, subprocess
for label in ("CPU", "RAM", "Disk"):
    for percent in (0, 25, 50, 100):
        line = f"{label}     {percent}%\n"
        result = subprocess.check_output(["awk","-v","body_size=11","-f","scripts/style-panel.awk"],
            env=dict(os.environ, DESKTELEMETRY_BAR_STYLE="portable", DESKTELEMETRY_ROUNDED_BARS="1"),
            input=line, text=True)
        assert result.count("▃")==20 and result.strip().endswith(f"{percent}%")
        assert result.split("${color0}")[0].count("▃")==percent//5
print("Portable meters OK")
PY
