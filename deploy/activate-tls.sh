#!/usr/bin/env bash
set -euo pipefail
domain=gorodpozadi.ru
cert=/etc/letsencrypt/live/$domain
target=/etc/nginx/sites-available/gorodpozadi
template=/etc/gorodpozadi/https.conf
if cmp -s "$template" "$target"; then
    systemctl disable --now gorodpozadi-tls.timer
    exit 0
fi
if [[ ! -s "$cert/fullchain.pem" || ! -s "$cert/privkey.pem" ]]; then
    certbot certonly --non-interactive --agree-tos --register-unsafely-without-email \
        --webroot -w /var/www/gorodpozadi-acme --cert-name "$domain" \
        -d "$domain" -d "www.$domain" --deploy-hook 'nginx -t && systemctl reload nginx'
fi
backup=$(mktemp)
trap 'rm -f "$backup"' EXIT
cp "$target" "$backup"
install -m 644 "$template" "$target"
if ! nginx -t || ! systemctl reload nginx; then
    install -m 644 "$backup" "$target"
    exit 1
fi
systemctl disable --now gorodpozadi-tls.timer
