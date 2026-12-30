#!/usr/bin/env bash
# Called under release.lock only on the dedicated rootless Docker daemon.
set -euo pipefail
base=/opt/gorodpozadi
[[ $(id -un) == gorodpozadi && $(docker info --format '{{.DockerRootDir}}') == "$base/.local/share/docker" ]]
mapfile -t keep < <(tac "$base/releases.log" | awk '!seen[$2]++ {print $2; if (++n == 2) exit}')
[[ ${#keep[@]} == 2 && ${keep[0]} =~ ^[a-f0-9]{40}$ && ${keep[1]} =~ ^[a-f0-9]{40}$ ]]
[[ $(readlink -f "$base/current") == "$base/releases/${keep[0]}" ]]
for sha in "${keep[@]}"; do
    docker image inspect "gorodpozadi-web:$sha" "gorodpozadi-edge:$sha" >/dev/null
done
images=$(docker image ls --format '{{.Repository}}:{{.Tag}}')
while read -r image; do
    [[ $image =~ ^gorodpozadi-(web|edge):([a-f0-9]{40})$ ]] || continue
    sha=${BASH_REMATCH[2]}
    [[ $sha == "${keep[0]}" || $sha == "${keep[1]}" ]] && continue
    docker image rm "$image"
done <<< "$images"
for path in "$base"/releases/*; do
    sha=${path##*/}
    [[ $sha =~ ^[a-f0-9]{40}$ && ! -L $path ]] || continue
    [[ $sha == "${keep[0]}" || $sha == "${keep[1]}" ]] && continue
    [[ $(git -C "$path" rev-parse HEAD) == "$sha" ]] || continue
    git -C "$base/repo" worktree remove "$path"
done
if [[ ${1:-} == --all-cache ]]; then
    docker builder prune -af
else
    docker builder prune -af --filter until=1h
fi
