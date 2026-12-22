#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Fresh user-owned venv only. No sudo, global pip writes, account or secret handling.
set -euo pipefail
if [[ $# != 1 || $1 != /* || -e $1 ]]; then echo 'Usage: prepare-venv.sh NEW_ABSOLUTE_VENV_DIRECTORY' >&2; exit 2; fi
HERE=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
P=${PYTHON_BIN:-python3}
"$P" -I -c 'import os, platform, sys; assert sys.platform.startswith("linux") and platform.machine()=="x86_64" and sys.implementation.name=="cpython" and sys.version_info[:2]==(3,12), "requires Linux x86-64 CPython 3.12"; ver=os.confstr("CS_GNU_LIBC_VERSION").split()[1]; assert tuple(map(int,ver.split(".")[:2])) >= (2,39), "requires glibc >=2.39 for this lock"'
"$P" -m venv "$1"
PY="$1/bin/python"
"$PY" -m pip --isolated install --index-url https://pypi.org/simple --only-binary=:all: --require-hashes -r "$HERE/python-tools-py312-x86_64.lock"
# diffimg 0.3.0 has no wheel. Its sole pinned source distribution builds via the pinned tools above.
"$PY" -m pip --isolated install --index-url https://pypi.org/simple --require-hashes --no-build-isolation \
  --only-binary=:all: --no-binary=diffimg -r "$HERE/python-qa-mcp-py312-x86_64.lock"
"$PY" -m pip check
