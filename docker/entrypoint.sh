#!/bin/sh
set -eu

app_home="/home/app"
evidence_dir="${STOCKTAKE_EVIDENCE_STORAGE_DIR:-/app/.data/stocktake-evidence}"
evidence_parent="$(dirname "$evidence_dir")"
mkdir -p "$app_home" "$evidence_dir"
chown app:app "$app_home" "$evidence_parent" "$evidence_dir"
export HOME="$app_home"

exec setpriv --reuid=100 --regid=101 --init-groups "$@"
