#!/bin/sh
if [ "${1:-}" = --testmon-noselect ]; then
  echo baseline > "$TESTMON_DATAFILE"
fi
printf '%s\n' "$@"
