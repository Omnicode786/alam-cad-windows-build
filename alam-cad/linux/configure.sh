#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Configure the full fork with native features retained. No downloads, installs, or sudo.
set -euo pipefail
if [[ $(uname -s) != Linux || $# != 2 ]]; then
  printf 'Usage (Linux only): %s ABSOLUTE_OUTPUT_ROOT ABSOLUTE_VENV_PYTHON\n' "$0" >&2; exit 2
fi
SRC=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
[[ $1 == /* && $2 == /* && -x $2 ]] || { echo 'Require absolute paths and an executable venv Python.' >&2; exit 2; }
OUT=$(realpath -m -- "$1")
case "$OUT/" in /|"$SRC/"*) echo 'Build outside the source tree, never at the filesystem root.' >&2; exit 2;; esac
[[ "$OUT" != / ]] || exit 2
mkdir -p -- "$OUT"
for tool in cmake ninja c++ pkg-config wx-config protoc glslangValidator spirv-opt spirv-val; do
  command -v "$tool" >/dev/null || { echo "Missing build tool: $tool" >&2; exit 2; }
done
pkg-config --atleast-version=1.5 libgit2 || { echo 'libgit2 development files >= 1.5 are required.' >&2; exit 2; }
"$2" -I -c 'import sys; assert sys.prefix != sys.base_prefix, "provide a venv Python"'
# The diagnostic worker intentionally drops LD_LIBRARY_PATH. Resolve library dependencies from
# this installed application itself, relative to the ELF location; do not inherit arbitrary paths.
cmake -S "$SRC" -B "$OUT/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$OUT/stage" -DCMAKE_INSTALL_LIBDIR=lib \
  '-DCMAKE_INSTALL_RPATH=$ORIGIN;$ORIGIN/../lib;$ORIGIN/../lib/kicad' \
  -DCMAKE_INSTALL_RPATH_USE_LINK_PATH=OFF \
  -DKICAD_BUILD_QA_TESTS=ON -DALAM_CAD_ENABLE_EDIT_REHEARSAL_QA=ON \
  -DKICAD_BUILD_I18N=ON -DPYTHON_EXECUTABLE="$2"
