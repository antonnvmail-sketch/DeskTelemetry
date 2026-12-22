#!/bin/bash
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
if (( $# == 0 )); then
    profile=$("$root/scripts/profile.sh")
    set -- --config "$profile"
fi
export PYTHONPATH="$root/src"
exec /usr/bin/python3 -B -m desktelemetry.settings "$@"
