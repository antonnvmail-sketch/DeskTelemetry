#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
app=$stage/usr/share/desktelemetry
menu=$stage/usr/share/applications
mkdir -p "$stage"/{DEBIAN,usr/bin,etc/xdg/autostart} "$app"/{scripts,src/desktelemetry,config,examples/conky/fonts} "$menu" dist/0.1.4
cp packaging/control "$stage/DEBIAN/control"
mkdir -p "$stage/usr/share/doc/desktelemetry"
cp README*.md "$stage/usr/share/doc/desktelemetry/"
cp LICENSE "$stage/usr/share/doc/desktelemetry/copyright"
ln -s copyright "$stage/usr/share/doc/desktelemetry/LICENSE"
cp src/desktelemetry/*.py "$app/src/desktelemetry/"
cp config/*.yaml "$app/config/"
cp scripts/{*.sh,*.awk,conky-sync-input.py} "$app/scripts/"
cp examples/conky/*.conf "$app/examples/conky/"
cp examples/conky/fonts/DeskTelemetryMeter.ttf "$app/examples/conky/fonts/"
for mode in panel settings; do
    name=DeskTelemetry
    bin=desktelemetry
    icon=utilities-system-monitor
    if [[ $mode == settings ]]; then
        name="DeskTelemetry Settings"
        bin=desktelemetry-settings
        icon=preferences-system
    fi
    printf '#!/bin/sh\nexec /usr/share/desktelemetry/scripts/run-%s.sh "$@"\n' "$mode" > "$stage/usr/bin/$bin"
    chmod 755 "$stage/usr/bin/$bin"
    cat > "$menu/$bin.desktop" <<ENTRY
[Desktop Entry]
Type=Application
Name=$name
Comment=Desktop monitoring panel by Anton Volkov
Comment[ru]=Мониторинг системы на рабочем столе. Автор — Антон Волков
Exec=$bin
Icon=$icon
Terminal=false
Categories=System;Monitor;
ENTRY
done
sed 's/^Exec=.*/Exec=desktelemetry --autostart/; $aOnlyShowIn=GNOME;X-Cinnamon;' "$menu/desktelemetry.desktop" > "$stage/etc/xdg/autostart/desktelemetry.desktop"
chmod 755 "$stage"
chmod -R go-w "$stage"
dpkg-deb --root-owner-group --build "$stage" dist/0.1.4/
(cd dist/0.1.4 && sha256sum desktelemetry_0.1.4_all.deb > SHA256SUMS)
(
    cd dist/0.1.4
    iso=DeskTelemetry-0.1.4-test.iso
    deb=desktelemetry_0.1.4_all.deb
    genisoimage -quiet -R -J -V DESKTELEMETRY -o "$iso" "$deb" SHA256SUMS
    isoinfo -R -i "$iso" -x "/$deb" | cmp - "$deb"
    sha256sum "$iso" > "$iso.sha256"
)
