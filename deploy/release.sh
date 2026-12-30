#!/usr/bin/env bash
set -euo pipefail
umask 077
base=/opt/gorodpozadi
export RELEASE_SHA="${1:?expected SHA}"
[[ "$RELEASE_SHA" =~ ^[0-9a-f]{40}$ && "$PWD" == "$base/releases/$RELEASE_SHA" ]] || exit 64
env_file="$base/production.env"
[[ -r "$env_file" ]] || exit 65
# Read only plain hostname and port values. Docker reads all secrets from --env-file.
SITE_DOMAIN="$(sed -n 's/^SITE_DOMAIN=//p' "$env_file")"
PORTAL_PORT="$(sed -n 's/^PORTAL_PORT=//p' "$env_file")"
export SITE_DOMAIN PORTAL_PORT
[[ "$SITE_DOMAIN" =~ ^[a-z0-9.-]+$ && "$SITE_DOMAIN" != *.example.com && "$PORTAL_PORT" =~ ^[0-9]{4,5}$ ]] || exit 65
dc() { docker compose --env-file "$env_file" -p gorodpozadi -f compose.production.yml "$@"; }
run() { dc run --rm --no-deps web python manage.py "$@"; }
dc config -q
dc build web edge
dc up -d --wait --wait-timeout 120 db cache
run check --deploy
bash deploy/backup.sh
run migrate --noinput
run configure_site
run update_index
dc up -d --no-build --wait --wait-timeout 180
bash deploy/smoke.sh
# The first installation may be staged before the public certificate exists.
# Keep current and the release log reserved for externally verified releases.
if [[ ! -e "$base/current" && -f "$base/stage-first-sha" ]] &&
   [[ "$(cat "$base/stage-first-sha")" == "$RELEASE_SHA" ]]; then
    echo "Staged $RELEASE_SHA locally. Run the normal release after TLS activation."
    exit 0
fi
curl -fsS --max-time 15 --retry 3 "https://$SITE_DOMAIN/healthz/" | python3 -c \
  'import json,sys,os; value=json.load(sys.stdin); assert value["revision"]==os.environ["RELEASE_SHA"] and value["status"]=="ok"'
ln -sfn "$PWD" "$base/next"
mv -Tf "$base/next" "$base/current"
printf '%s %s\n' "$(date -u +%FT%TZ)" "$RELEASE_SHA" >> "$base/releases.log"
if [[ -s "$base/releases.log" && $(awk '!seen[$2]++ {n++} END {print n}' "$base/releases.log") -ge 2 ]]; then
    bash deploy/cleanup-releases.sh
fi
