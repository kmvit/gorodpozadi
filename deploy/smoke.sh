#!/usr/bin/env bash
set -euo pipefail
: "${SITE_DOMAIN:?}" "${PORTAL_PORT:?}" "${RELEASE_SHA:?}"
base="http://127.0.0.1:$PORTAL_PORT"
get() {
  if [[ "$1" != /healthz/ ]]; then
    curl --write-out '%{http_code}' --output /dev/null --noproxy '*' --silent --show-error --max-time 12 \
       -H "Host: $SITE_DOMAIN" "$base$1" | grep -qx 200 || { echo "Check failed for $1" >&2; return 1; }
    return
  fi
  curl --noproxy '*' --fail --silent --show-error --retry 4 --retry-connrefused --max-time 12 \
       -H "Host: $SITE_DOMAIN" "$base$1"
}
get /healthz/ | python3 -c 'import json,sys,os; result=json.load(sys.stdin); assert result=={"status":"ok","revision":os.environ["RELEASE_SHA"]},result'
for path in / /articles/ /tools/ /tools/house/ /forum/ /robots.txt /sitemap.xml /admin/login/; do
  get "$path" >/dev/null
done
get /static/css/config.css >/dev/null
get /favicon.ico >/dev/null
get /apple-touch-icon.png >/dev/null
echo "Portal smoke checks passed for $RELEASE_SHA"
