#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source deploy/ci-env.sh
docker compose version
dc() { docker compose -p gpverify -f compose.production.yml "$@"; }
if [[ -n "$(dc ps -aq)" ]] || docker volume inspect gpverify_db >/dev/null 2>&1 || docker volume inspect gpverify_media >/dev/null 2>&1; then
  echo "Temporary stack gpverify already exists, refusing to reuse it." >&2; exit 1
fi
cleanup() { dc down -v --remove-orphans; }
trap cleanup EXIT
dc config -q
dc build web edge
dc up -d --wait db cache
dc run --rm --no-deps web python manage.py check --deploy
dc run --rm --no-deps web python manage.py makemigrations --check --dry-run
dc run --rm --no-deps web python manage.py migrate --noinput
dc run --rm --no-deps web python manage.py configure_site
dc run --rm --no-deps web python manage.py configure_site
dc run --rm --no-deps web python manage.py update_index
echo "Checking PostgreSQL archive"
if dc exec -T db pg_dump -Fc -U gorodpozadi gorodpozadi | dc exec -T db pg_restore --list >/dev/null; then
  echo "PostgreSQL archive verified"
else
  statuses=("${PIPESTATUS[@]}")
  printf 'PostgreSQL archive check failed (pg_dump=%s, pg_restore=%s)\n' "${statuses[@]}" >&2
  exit "$((statuses[1] != 0 ? statuses[1] : statuses[0]))"
fi
echo "Checking media archive"
dc run -T --rm --no-deps web tar -czf - -C /app/media . | tar -tzf - >/dev/null
dc run --rm --no-deps web python manage.py test --settings=config.settings.dev --noinput
dc up -d --no-build --wait --wait-timeout 160
dc exec -T edge nginx -t
bash deploy/smoke.sh
