#!/usr/bin/env bash
set -euo pipefail
umask 077
base=/opt/gorodpozadi
cd "$(dirname "$0")/.."
RELEASE_SHA="${RELEASE_SHA:-$(git rev-parse HEAD)}"
export RELEASE_SHA
[[ "$RELEASE_SHA" =~ ^[0-9a-f]{40}$ ]] || exit 64
final="$base/backups/$(date -u +%Y%m%dT%H%M%SZ)-$RELEASE_SHA"
mkdir -p "$base/backups"
dest="$(mktemp -d "$base/backups/.partial.XXXXXXXX")"
trap 'rm -rf -- "$dest"' EXIT
dc() { docker compose --env-file "$base/production.env" -p gorodpozadi -f compose.production.yml "$@"; }
dc exec -T db pg_dump -Fc -U gorodpozadi gorodpozadi > "$dest/db.dump"
dc exec -T db pg_restore --file=/dev/null < "$dest/db.dump" >/dev/null
dc run -T --rm --no-deps web tar -czf - -C /app/media . > "$dest/media.tar.gz"
tar -tzf "$dest/media.tar.gz" >/dev/null
(cd "$dest" && sha256sum db.dump media.tar.gz > SHA256SUMS)
mv -T "$dest" "$final"
trap - EXIT
python3 deploy/rotate.py "$final"
echo "Backup verified at $final"
