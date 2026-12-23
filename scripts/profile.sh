#!/bin/bash
set -eu
umask 077
root=$(cd "$(dirname "$0")/.." && pwd)
dir=${XDG_CONFIG_HOME:-$HOME/.config}/desktelemetry
mkdir -p "$dir"
for file in theme-dark.yaml config.yaml; do
    if [[ ! -e "$dir/$file" ]]; then
        tmp=$(mktemp "$dir/.init.XXXXXX")
        if [[ $file == config.yaml ]]; then
            # Follow the user's desktop message language only on profile creation.
            locale_name=${LC_ALL:-${LC_MESSAGES:-${LANG:-C}}}
            if [[ $locale_name != C && $locale_name != POSIX && -n ${LANGUAGE:-} ]]; then
                locale_name=${LANGUAGE%%:*}
            fi
            case "${locale_name,,}" in
                ru|ru_*|ru-*|ru.*|ru@*) language=ru ;;
                *) language=en ;;
            esac
            sed "s/^  language: ru$/  language: $language/" "$root/config/dashboard.yaml" > "$tmp"
        else
            cp "$root/config/$file" "$tmp"
        fi
        ln "$tmp" "$dir/$file" || test -f "$dir/$file"
        rm "$tmp"
    fi
done
echo "$dir/config.yaml"
