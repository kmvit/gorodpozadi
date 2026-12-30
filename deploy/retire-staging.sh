#!/usr/bin/env bash
# One-time operator action after inspecting the dedicated, unused staging daemon.
set -euo pipefail
[[ $(id -u) == 0 && $(docker info --format '{{.DockerRootDir}}') == /var/lib/docker ]]
systemctl is-active --quiet gorodpozadi-backup.timer
systemctl is-enabled --quiet gorodpozadi-backup.timer
if systemctl is-active --quiet gorodpozadi-first-backup.timer; then
    systemctl stop gorodpozadi-first-backup.timer
fi
inventory=$(docker image ls -aq | sort)
[[ "$inventory" == $'5ad2f55295ae\n7f7d30b7fdd0\n97bd327e307a\ne7642ac3e515' ]]
containers=$(docker ps -aq)
volumes=$(docker volume ls -q)
[[ -z $containers && -z $volumes ]]
docker image rm 5ad2f55295ae 97bd327e307a e7642ac3e515 7f7d30b7fdd0
docker builder prune -af
