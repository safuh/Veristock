#!/bin/sh
set -eu

app_home="/home/app"
evidence_dir="${STOCKTAKE_EVIDENCE_STORAGE_DIR:-/app/.data/stocktake-evidence}"
evidence_parent="$(dirname "$evidence_dir")"
mkdir -p "$app_home" "$evidence_dir"
chown app:app "$app_home" "$evidence_parent" "$evidence_dir"
export HOME="$app_home"

# Optional, one-time platform-owner bootstrap. Credentials are supplied as
# temporary Render environment variables, consumed before the API starts, and
# never passed as command-line arguments.
if [ -n "${BOOTSTRAP_ADMIN_EMAIL:-}" ] || [ -n "${BOOTSTRAP_ADMIN_PASSWORD:-}" ]; then
    if [ -z "${BOOTSTRAP_ADMIN_EMAIL:-}" ] || [ -z "${BOOTSTRAP_ADMIN_PASSWORD:-}" ]; then
        echo "Both BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD are required." >&2
        exit 1
    fi
    setpriv --reuid=100 --regid=101 --init-groups \
        /app/.venv/bin/python /app/scripts/bootstrap_platform_admin.py
fi
unset BOOTSTRAP_ADMIN_EMAIL BOOTSTRAP_ADMIN_PASSWORD

exec setpriv --reuid=100 --regid=101 --init-groups "$@"
