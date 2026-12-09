#!/usr/bin/env bash
# Upload the current version of EcoSimpy to PyPI
#
# Usage (from any folder):
#   utils/upload_new_version.sh          # upload to PyPI
#   utils/upload_new_version.sh --test   # upload to TestPyPI
#
# Manual fallback: releases are normally published by GitHub Actions
# (.github/workflows/publish.yml) when a tag vX.Y.Z is pushed.
#
# Uploads only the files of the version in src/EcoSimpy/__init__.py
# (dist/ecosimpy-<version>-*.whl and dist/ecosimpy-<version>.tar.gz).
# Build them first with: python -m build
#
# Credentials: an API token in ~/.pypirc (username = __token__,
# password = pypi-...) or in the environment variables
# TWINE_USERNAME=__token__ and TWINE_PASSWORD=pypi-...
# PyPI rejects usernames/passwords with "403 Forbidden".

set -euo pipefail

cd "$(dirname "$0")/.."

PYTHON="${PYTHON:-python3}"
REPOSITORY="pypi"
if [[ "${1:-}" == "--test" ]]; then
    REPOSITORY="testpypi"
fi

# ----------------------------------------------------------------- version
VERSION="$(sed -n "s/^__version__ = ['\"]\([^'\"]*\)['\"]/\1/p" src/EcoSimpy/__init__.py)"
WHEEL=(dist/ecosimpy-"$VERSION"-*.whl)
SDIST="dist/ecosimpy-$VERSION.tar.gz"

if [[ ! -f "${WHEEL[0]}" || ! -f "$SDIST" ]]; then
    echo "Error: the distribution files of version $VERSION are not in dist/." >&2
    echo "Build them first with: $PYTHON -m build" >&2
    exit 1
fi
FILES=("${WHEEL[0]}" "$SDIST")

# ------------------------------------------------------------- credentials
"$PYTHON" - "$REPOSITORY" <<'EOF'
import configparser
import os
import sys

repository = sys.argv[1]
token_url = {"pypi": "https://pypi.org/manage/account/token/",
             "testpypi": "https://test.pypi.org/manage/account/token/"}[repository]

def fail(message):
    print(f"Error: {message}", file=sys.stderr)
    print(f"Create an API token at {token_url} and put it in ~/.pypirc, section "
          f"[{repository}]:\n    username = __token__\n    password = pypi-...",
          file=sys.stderr)
    sys.exit(1)

username = os.environ.get("TWINE_USERNAME")
password = os.environ.get("TWINE_PASSWORD")
if not password:
    pypirc = os.path.expanduser("~/.pypirc")
    if not os.path.isfile(pypirc):
        fail("~/.pypirc not found and TWINE_PASSWORD is not set.")
    config = configparser.ConfigParser(interpolation=None)
    config.read(pypirc)
    if not config.has_section(repository):
        fail(f"~/.pypirc has no [{repository}] section.")
    username = config.get(repository, "username", fallback=None)
    password = config.get(repository, "password", fallback=None)

if username != "__token__":
    fail(f"the username must be __token__ (found {username!r}); "
         "PyPI does not accept account usernames and passwords.")
if not password or not password.startswith("pypi-"):
    fail("the password must be an API token starting with 'pypi-'.")
if "REPLACE_WITH" in password:
    fail("the token in ~/.pypirc is still the placeholder.")
EOF

# ------------------------------------------------------------------ upload
echo "Uploading EcoSimpy $VERSION to $REPOSITORY: ${FILES[*]}"
"$PYTHON" -m twine check "${FILES[@]}"
"$PYTHON" -m twine upload --repository "$REPOSITORY" --non-interactive --verbose "${FILES[@]}"
