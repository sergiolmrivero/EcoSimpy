#!/usr/bin/env bash
# Tag the current version of EcoSimpy and push the tag: GitHub Actions
# (.github/workflows/publish.yml) then tests, builds and publishes it to PyPI.
#
# Usage (from any folder):
#   utils/release.sh
#
# Before running: set __version__ in src/EcoSimpy/__init__.py, commit and
# push to main.

set -euo pipefail

cd "$(dirname "$0")/.."

VERSION="$(sed -n "s/^__version__ = ['\"]\([^'\"]*\)['\"]/\1/p" src/EcoSimpy/__init__.py)"
TAG="v$VERSION"

if [[ -z "$VERSION" ]]; then
    echo "Error: __version__ not found in src/EcoSimpy/__init__.py." >&2
    exit 1
fi
if [[ "$(git rev-parse --abbrev-ref HEAD)" != "main" ]]; then
    echo "Error: releases are made from main." >&2
    exit 1
fi
if [[ -n "$(git status --porcelain)" ]]; then
    echo "Error: the working tree has uncommitted changes." >&2
    exit 1
fi
git fetch --quiet origin main --tags
if [[ "$(git rev-parse HEAD)" != "$(git rev-parse origin/main)" ]]; then
    echo "Error: main is not in sync with origin/main (push or pull first)." >&2
    exit 1
fi
if git rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then
    echo "Error: tag $TAG already exists; raise __version__ first." >&2
    exit 1
fi

echo "Releasing EcoSimpy $VERSION (tag $TAG)"
git tag -a "$TAG" -m "EcoSimpy $VERSION"
git push origin "$TAG"
echo "Tag pushed. Follow the run at https://github.com/sergiolmrivero/EcoSimpy/actions"
