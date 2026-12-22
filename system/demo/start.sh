#!/bin/sh
# The footage may not be redistributed, so the site never starts without a password.
set -eu
if [ -z "${DEMO_PASSWORD:-}" ]; then
  echo "DEMO_PASSWORD is not set. Add it in the project's environment variables." >&2
  exit 1
fi
DEMO_HASH="$(printf '%s\n' "$DEMO_PASSWORD" | caddy hash-password)"
export DEMO_HASH DEMO_USER="${DEMO_USER:-demo}"
unset DEMO_PASSWORD
exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
