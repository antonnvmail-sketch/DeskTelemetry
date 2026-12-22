#!/bin/bash
set -eu
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
dir=${XDG_CONFIG_HOME:-$HOME/.config}/desktelemetry
mkdir -p "$dir"
for file in theme-dark.yaml config.yaml; do
    if [[ ! -e "$dir/$file" ]]; then
        tmp=$(mktemp "$dir/.init.XXXXXX")
        cp "$root/config/${file/config.yaml/dashboard.yaml}" "$tmp"
        ln "$tmp" "$dir/$file" || test -f "$dir/$file"
        rm "$tmp"
    fi
done
echo "$dir/config.yaml"
