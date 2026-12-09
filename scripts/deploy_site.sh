#!/usr/bin/env bash
# Build the website and upload it to Cloudflare Pages from this computer.
# The current branch decides where it goes. main is the live site, and any
# other branch gets its own preview. Wrangler uses the login that
# `wrangler login` keeps on this computer, so no token is needed.
#
# Only a clean checkout is deployed, so every deployment matches a commit.
set -euo pipefail

PROJECT="chicago-lamp"
WRANGLER_VERSION="4.172.1"
repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

if ! branch="$(git symbolic-ref --quiet --short HEAD)"; then
    echo "deploy_site.sh: check out a branch first, since the branch decides where the site goes" >&2
    exit 1
fi
if [[ -n "$(git status --porcelain)" ]]; then
    echo "deploy_site.sh: commit or stash your changes first, so the deployment matches a commit" >&2
    exit 1
fi

(cd site && pnpm install --frozen-lockfile)
bash scripts/build_site.sh
pnpm dlx "wrangler@$WRANGLER_VERSION" pages deploy site/build \
    --project-name "$PROJECT" --branch "$branch" \
    --commit-hash "$(git rev-parse HEAD)" --commit-message "$(git log -1 --format=%s)"
