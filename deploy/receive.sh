#!/usr/bin/env bash
# The public key on the server is restricted to this entry point.
set -euo pipefail
umask 077
base=/opt/gorodpozadi
cd "$base"
export GIT_TERMINAL_PROMPT=0
exec 9>"$base/release.lock"
flock -w 60 9
[[ ${SSH_ORIGINAL_COMMAND:-} =~ ^deploy[[:space:]]([a-f0-9]{40})$ ]] || exit 64
sha="${BASH_REMATCH[1]}"
git -C repo fetch --no-tags origin refs/heads/main:refs/remotes/origin/main
[[ "$(git -C repo rev-parse refs/remotes/origin/main)" == "$sha" ]] || {
    echo 'Refusing a stale or non-main revision' >&2
    exit 65
}
release="$base/releases/$sha"
mkdir -p "$base/releases"
if [[ ! -d "$release" ]]; then
    git -C repo worktree add --detach "$release" "$sha"
fi
cd "$release"
[[ "$(git rev-parse HEAD)" == "$sha" && -z "$(git status --porcelain --ignored)" ]] || exit 66
exec bash deploy/release.sh "$sha"
