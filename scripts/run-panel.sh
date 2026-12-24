#!/usr/bin/env bash
set -eu

if (( $# > 1 )); then
    printf 'Использование: %s [путь к dashboard.yaml]\n' "$0" >&2
    exit 2
fi

if [[ ${1:-} == --autostart ]]; then
    config=${XDG_CONFIG_HOME:-$HOME/.config}/desktelemetry/config.yaml
    [[ -f "$config" ]] || exit 0
    /usr/bin/python3 -B -c 'import sys,yaml
with open(sys.argv[1]) as f:
    sys.exit(yaml.safe_load(f).get("settings", {}).get("autostart") is not True)' "$config" || exit 0
    shift
fi
config=$("$(dirname "$0")/profile.sh")
if (( $# == 1 )); then
    config=$(realpath -m -- "$1")
fi
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

if ! command -v conky >/dev/null; then
    printf 'Conky не найден. Установите conky-all.\n' >&2
    exit 1
fi
config=$(realpath -m -- "$config")
if [[ ! -r "$config" ]]; then
    printf 'Нет доступа к конфигурации: %s\n' "$config" >&2
    exit 2
fi

layout=$(PYTHONPATH=src /usr/bin/python3 -B -m desktelemetry --config "$config" --layout)
read -r position width refresh gap_x gap_y panel_color text_color accent_color \
    body_size heading_size padding opacity _header <<< "$layout"
position=${DESKTELEMETRY_POSITION:-$position}
# Some Ubuntu renderers omit the wide private-use glyphs for the bars.
if [[ -z ${DESKTELEMETRY_BAR_STYLE:-} ]] && grep -Eq '^ID="?ubuntu"?$' /etc/os-release; then
    export DESKTELEMETRY_BAR_STYLE=portable
fi
meter_dpi=96
if command -v xrdb >/dev/null; then
    detected_dpi=$(xrdb -query 2>/dev/null | awk '$1 == "Xft.dpi:" { print $2; exit }') || detected_dpi=
    meter_dpi=${detected_dpi:-$meter_dpi}
fi
case "$position" in
    left|right|middle_left) ;;
    *) printf 'DESKTELEMETRY_POSITION: ожидается left, right или middle_left.\n' >&2; exit 2 ;;
esac

runtime_dir=$(mktemp -d "${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/desktelemetry.XXXXXXXX")
snapshot="$runtime_dir/panel.txt"
appearance="$runtime_dir/appearance.txt"
window_title="DeskTelemetry (${runtime_dir##*.})"
collector_pid=
panel_pid=
sync_input_pid=

stop_renderer() {
    local pid
    for pid in "$sync_input_pid" "$panel_pid"; do
        [[ -z $pid ]] || kill -TERM "$pid" 2>/dev/null || true
    done
    for pid in "$sync_input_pid" "$panel_pid"; do
        [[ -z $pid ]] || wait "$pid" 2>/dev/null || true
    done
    sync_input_pid=
    panel_pid=
}

cleanup() {
    stop_renderer
    if [[ $collector_pid ]]; then
        kill -TERM "$collector_pid" 2>/dev/null || true
        wait "$collector_pid" 2>/dev/null || true
    fi
    find "$runtime_dir" -mindepth 1 -maxdepth 1 -type f -delete
    rmdir -- "$runtime_dir"
}

trap cleanup EXIT
trap 'exit 0' INT TERM

PYTHONPATH=src /usr/bin/python3 -B -m desktelemetry --config "$config" \
    --watch --live-settings --format panel --output "$snapshot" \
    --appearance-output "$appearance" &
collector_pid=$!

# Give the collector a chance to report preparation errors before opening the panel.
while [[ ! -f $snapshot ]]; do
    if ! kill -0 "$collector_pid" 2>/dev/null; then
        wait "$collector_pid"
        exit 1
    fi
    sleep 0.1
done

# Zorin Desktop Icons can intercept clicks on windows in the below layer.
export DESKTELEMETRY_WINDOW_LAYER=below
if [[ ${XDG_SESSION_TYPE:-} == wayland && -r /etc/os-release ]] &&
    ( . /etc/os-release && [[ ${ID:-} == zorin ]] ); then
    export DESKTELEMETRY_WINDOW_LAYER=normal
fi

start_renderer() {
    local logo title logo_file=
    IFS= read -r header_state < "$appearance"
    read -r logo title <<< "$header_state"
    case "$logo" in
        logo-*.png)
            logo_file="$runtime_dir/$logo"
            logo=custom
            ;;
    esac

    DESKTELEMETRY_SOURCE=cache DESKTELEMETRY_SNAPSHOT="$snapshot" \
        DESKTELEMETRY_WINDOW_TITLE="$window_title" DESKTELEMETRY_SETTINGS_BUTTON=1 \
        FONTCONFIG_FILE="$PWD/examples/conky/fonts.conf" DESKTELEMETRY_ROUNDED_BARS=1 DESKTELEMETRY_DPI="$meter_dpi" \
        DESKTELEMETRY_POSITION="$position" DESKTELEMETRY_WIDTH="$width" \
        DESKTELEMETRY_REFRESH="$refresh" DESKTELEMETRY_GAP_X="${DESKTELEMETRY_GAP_X:-$gap_x}" \
        DESKTELEMETRY_GAP_Y="${DESKTELEMETRY_GAP_Y:-$gap_y}" DESKTELEMETRY_PANEL_COLOR="$panel_color" \
        DESKTELEMETRY_TEXT_COLOR="$text_color" DESKTELEMETRY_ACCENT_COLOR="$accent_color" \
        DESKTELEMETRY_BODY_SIZE="$body_size" DESKTELEMETRY_HEADING_SIZE="$heading_size" \
        DESKTELEMETRY_PADDING="$padding" DESKTELEMETRY_OPACITY="$opacity" \
        DESKTELEMETRY_TITLE="$title" DESKTELEMETRY_LOGO="$logo" DESKTELEMETRY_LOGO_FILE="$logo_file" \
        conky -c examples/conky/gnome-xwayland.conf &
    panel_pid=$!
    start_input
}

start_input() {
    input_retry_at=$((SECONDS + 5))

    if [[ ${DISPLAY:-} && -x /usr/bin/xwininfo ]]; then
        scale=$(LC_ALL=C awk -v size="$body_size" -v dpi="$meter_dpi" 'BEGIN {print size * dpi / (11 * 96)}')
        PYTHONPATH=src /usr/bin/python3 -B scripts/conky-sync-input.py "$scale" "$padding" \
            "$window_title" "$PWD/scripts/run-settings.sh" "$config" "$snapshot" &
        sync_input_pid=$!
    fi
}
start_renderer


while kill -0 "$collector_pid" 2>/dev/null && kill -0 "$panel_pid" 2>/dev/null; do
    IFS= read -r current_header < "$appearance"
    if [[ "$current_header" != "$header_state" ]]; then
        stop_renderer
        start_renderer
    elif [[ $sync_input_pid ]] && (( SECONDS >= input_retry_at )) &&
        ! kill -0 "$sync_input_pid" 2>/dev/null; then
        status=0
        wait "$sync_input_pid" || status=$?
        printf 'DeskTelemetry: input handler exited (%s), restarting\n' "$status" >&2
        sync_input_pid=
        start_input
    fi
    sleep 0.25
done
if ! kill -0 "$collector_pid" 2>/dev/null; then
    wait "$collector_pid"
else
    wait "$panel_pid"
fi
