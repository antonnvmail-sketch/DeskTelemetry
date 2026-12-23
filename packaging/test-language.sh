#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
unset LC_ALL LC_MESSAGES LANGUAGE
for lang in ru ru_RU.UTF-8 ru_KZ.UTF-8 en_US.UTF-8 fr_FR.UTF-8 C; do
    export XDG_CONFIG_HOME="$tmp/$lang"
    profile=$(LANG="$lang" scripts/profile.sh)
    expected=en
    [[ $lang == ru* ]] && expected=ru
    grep -qx "  language: $expected" "$profile"
    cp "$profile" "$tmp/saved"
    LANG=en_US.UTF-8 scripts/profile.sh >/dev/null
    LANG=ru_RU.UTF-8 scripts/profile.sh >/dev/null
    cmp "$tmp/saved" "$profile"
done
profile=$(XDG_CONFIG_HOME="$tmp/preferred" LANG=en_US.UTF-8 LANGUAGE=ru:en scripts/profile.sh)
grep -qx '  language: ru' "$profile"
sed -i "s/^  language: ru$/  language: en/" "$profile"
XDG_CONFIG_HOME="$tmp/preferred" LANG=ru_RU.UTF-8 scripts/profile.sh >/dev/null
grep -qx "  language: en" "$profile"
echo 'First launch and existing profiles OK'
