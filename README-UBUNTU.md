# ALAM CAD: clone and build on Ubuntu

This is the **complete native source**, not a Windows executable or an MCP-only overlay. The standard upstream symbol, footprint and 3D model libraries are separate KiCad projects, not part of the application source. Existing user designs, private data, build caches and produced executables were not added. Begin with [the feature and architecture handoff](Astra-Handoff/README.md).

## Get the private source

Use the GitHub account with access to this private repository and its normal HTTPS credential manager or SSH login. Do not embed a token in the URL.

```bash
git clone --branch alam-cad-source --single-branch https://github.com/Omnicode786/alam-cad-windows-build.git alam-cad
cd alam-cad
git status --short --branch
git rev-parse HEAD
python3 Astra-Handoff/validate_capabilities.py
```

The repository's default branch is the independent Windows build job. This source branch contains a full snapshot of KiCad `1f667ac525d6b29f66e28f75daefec7ee619c571` plus ALAM CAD checkpoint `e32e91311edddf724db754602f2acd6a40c5ce9d` and subsequent packaging documentation/recipes. The pinned upstream root tree is `4c62ae0cd6f7fdc1a3422ab86cceaa6bd8f6d11a`; it is the parent snapshot's exact tree so the registry can validate source paths offline. Use the normal clone above, **not** `--depth 1`, to retain the parent tree. Upstream history and release tags are not included in this compact source branch. For the original, see [KiCad source](https://gitlab.com/kicad/code/kicad). A release build without upstream annotated tags falls back to `11.0.0-rc1` in `cmake/KiCadVersion.cmake`; the CLI still reports the actual private branch build commit. It is not an official KiCad release.

## Dependencies

Use a recent supported Ubuntu x86-64 build host (Ubuntu 24.04 LTS or newer is a candidate; this exact Ubuntu build has not been executed here). **Ubuntu 22.04 stock packages are not sufficient:** for example, [Jammy's libgit2 is 1.1](https://packages.ubuntu.com/jammy/amd64/libgit2-dev), but this source requires at least 1.5. Prefer an isolated newer build machine/container over swapping system libraries on 22.04; use the matching newer userspace to run the resulting ELF unless compatibility was tested. Configure is the authority; do not switch off core features to make it green.

Inspect the checked-in `install-deps.sh` and [upstream build guide](https://dev-docs.kicad.org/en/build/linux/) first. On a **dedicated newer Ubuntu environment**, the following assembles the package list without executing the install script. First simulate the transaction and review missing packages, removals and disk usage. Only then install the reviewed dependencies. The package names must exist in the configured Ubuntu release/repositories; stop rather than silently dropping one.

```bash
# Run these commands in Bash from the source root.
mapfile -t deps < <(awk '/^  [a-z0-9]/ {print $1}' install-deps.sh)
printf '%s\n' "${deps[@]}"
extras=(git ninja-build gettext glslang-tools spirv-tools libvulkan-dev libpixman-1-dev
        libharfbuzz-dev libfontconfig1-dev libfreetype-dev python3-venv xvfb xauth
        libwayland-dev wayland-protocols libxkbcommon-dev libegl-dev libx11-xcb-dev)
sudo apt-get update
apt-get -s install --no-install-recommends "${deps[@]}" "${extras[@]}"
# After you review the simulated transaction:
sudo apt-get install --no-install-recommends "${deps[@]}" "${extras[@]}"
cmake --version; c++ --version; ninja --version; wx-config --version; protoc --version
pkg-config --atleast-version=1.5 libgit2
command -v glslangValidator spirv-opt spirv-val
df -h "$PWD" "$HOME"
```

The checkout is approximately 1.3 GiB of source before Git metadata. A full build additionally needs dependency packages, C++ objects, tests and staging space; do not size the build by the checkout alone. Do not install into `/usr` or overwrite your current KiCad.

## Build, check, and launch

```bash
set -euo pipefail
SRC="$PWD"
ROOT="$HOME/alam-work/$(git rev-parse --short=12 HEAD)"
BUILD="$ROOT/build"; STAGE="$ROOT/stage"
mkdir -p "$ROOT"
python3 -m venv "$ROOT/venv"
"$ROOT/venv/bin/python" -m pip install -r "$SRC/qa/tests/requirements.txt" -r "$SRC/alam-cad/mcp_stdio/requirements.txt"
cmake -S "$SRC" -B "$BUILD" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$STAGE" -DKICAD_BUILD_I18N=ON -DKICAD_BUILD_QA_TESTS=ON \
  -DALAM_CAD_ENABLE_EDIT_REHEARSAL_QA=ON -DPYTHON_EXECUTABLE="$ROOT/venv/bin/python"
cmake --build "$BUILD" --parallel 2
cmake --build "$BUILD" --parallel 2 --target qa_pcbnew
cmake --install "$BUILD"
export KICAD_CONFIG_HOME="$ROOT/test-config"
mkdir -p "$KICAD_CONFIG_HOME"
export LD_LIBRARY_PATH="$STAGE/lib:$STAGE/lib/kicad${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
"$STAGE/bin/kicad-cli" version --format commit
ctest --test-dir "$BUILD" -N
# Automated tests may need their own executables. Inspect discovery and build those targets.
# On a headless host xvfb supplies a test display; this is not a real desktop/GPU test.
cmake --build "$BUILD" --parallel 2 --target qa_all_tests
xvfb-run -a ctest --test-dir "$BUILD" --output-on-failure --no-tests=error
export ALAM_NATIVE_KICAD_CLI="$STAGE/bin/kicad-cli"
"$ROOT/venv/bin/python" -I -B "$SRC/alam-cad/mcp_stdio/test_native_stdio.py"
# On a desktop with a graphical session:
"$STAGE/bin/kicad"
```

The native manager's executable is still named `kicad`; its manager and first-run display branding is ALAM CAD. The local MCP remains read-only. For its SDK smoke and optional journal configuration, see [MCP docs](alam-cad/mcp_stdio/README.md). Previous Linux proof was **three native translation units**, not a linked Ubuntu GUI; real ERC/DRC/parity was previously exercised with stock KiCad. Treat each freshly built fork executable and its tests as separate evidence. Keep the full logs and note skips distinctly. No fabrication or live-edit capability is implied.

Windows CI source and the precise overlay manifest are under [Astra-Handoff/Windows-Cloud](Astra-Handoff/Windows-Cloud/). To reproduce the small Windows overlay on demand, run `python3 Astra-Handoff/Windows-Cloud/reproduce_release_overlay.py NEW_OUTPUT_DIRECTORY`; the helper reads Git blobs, validates all 31 source hashes, and will only write the expected ZIP/base64 into a new directory. The separate private CI branch already has its own inputs. None of these commands publish or start a CI run.
