#!/bin/sh

case "$1" in
    --check) check=1 ;;
    *) check=0 ;;
esac

if ! command -v pgrep >/dev/null; then
    message='Cannot check whether Thunderbird is closed.'
elif pgrep -u "$(id -u)" -x 'thunderbird|thunderbird-bin' >/dev/null; then
    message='Close Thunderbird before starting archive sync.'
elif [ "$?" -ne 1 ]; then
    message='Cannot check whether Thunderbird is closed.'
elif ! state=$(SSH_ORIGINAL_COMMAND=probe "$HOME/.local/bin/thunderbird-archive-ssh"); then
    message='Unable to check the Thunderbird archive.'
elif ! printf '%s' "$state" | python3 -c 'import json,sys; sys.exit(json.load(sys.stdin)["archive_paused"] is not True)'; then
    message='The archive folder is already active. Check Syncthing before opening Thunderbird.'
else
    if [ "$check" -eq 1 ]; then
        message='Lenovo is ready to request an archive sync.'
    elif message=$("$HOME/.local/bin/thunderbird-archive-sync" queue 2>&1); then
        :
    fi
fi

if [ "$check" -eq 1 ]; then
    printf '%s\n' "$message"
else
    if command -v zenity >/dev/null; then
        zenity --info --no-markup --title='Thunderbird Sync' --text="$message" --width=340
    else
        notify-send 'Thunderbird Sync' "$message"
    fi
fi
