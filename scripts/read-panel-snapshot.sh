#!/bin/sh

snapshot=${DESKTELEMETRY_SNAPSHOT:-/dev/null}
case "$snapshot" in
    /*) ;;
    *) snapshot="./$snapshot" ;;
esac

if [ -n "$(find "$snapshot" -maxdepth 0 -type f -newermt '15 seconds ago' -print 2>/dev/null)" ]; then
    cat -- "$snapshot" && exit 0
fi
printf 'No recent data\n'
