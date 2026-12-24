#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
mkdir -p "$root/var/lib/dpkg/"{updates,info,triggers}
touch "$root/var/lib/dpkg/status"
# Use an empty, disposable package database. APT checks dependencies separately.
isolated_dpkg() {
    dpkg --root="$root" --admindir="$root/var/lib/dpkg" --force-not-root --force-bad-path --force-depends --log="$root/test.log" "$@"
}
export PATH="$PATH:/usr/sbin"
# A non-root test database needs payload ownership mapped to the test user.
dpkg-deb -R dist/0.1.4/desktelemetry_0.1.4_all.deb "$root/tree"
dpkg-deb -b "$root/tree" "$root/test.deb"
if [[ -n ${1:-} ]]; then
    dpkg-deb -R "$1" "$root/old"
    dpkg-deb -b "$root/old" "$root/old.deb"
    isolated_dpkg -i "$root/old.deb"
    original=$(XDG_CONFIG_HOME="$root/config" "$root/usr/share/desktelemetry/scripts/profile.sh")
    echo '# upgrade test' >> "$original"
    cp -a "$root/config" "$root/before"
fi
for pass in 1 2; do
    isolated_dpkg -i "$root/test.deb"
    test -x "$root/usr/bin/desktelemetry"
    test -x "$root/usr/bin/desktelemetry-settings"
    profile=$(XDG_CONFIG_HOME="$root/config" "$root/usr/share/desktelemetry/scripts/profile.sh")
    if [[ $pass == 1 && -d "$root/before" ]]; then
        diff -r "$root/before" "$root/config"
        echo "Upgrade preserved profile and theme"
    fi
    if [[ $pass == 1 ]]; then echo '# preserved' >> "$profile"; fi
    grep -q preserved "$profile"
done
isolated_dpkg -r desktelemetry
test ! -e "$root/usr/bin/desktelemetry"
test ! -e "$root/etc/xdg/autostart/desktelemetry.desktop"
isolated_dpkg -P desktelemetry
grep -q preserved "$profile"
echo "Lifecycle OK"
