# ALAM CAD: clone and build on Ubuntu

This is the **complete native source**, not a Windows executable or an MCP-only overlay. The standard upstream symbol, footprint and 3D model libraries are separate KiCad projects, not part of the application source. Existing user designs, private data, build caches and produced executables were not added. Begin with [the feature and architecture handoff](Astra-Handoff/README.md).

## Clone the public source

No GitHub account, SSH key or access token is needed to clone this public source. Select the `alam-cad-source` branch explicitly: the default branch is a Windows CI kit, not the application.

```bash
git clone --branch alam-cad-source --single-branch https://github.com/Omnicode786/alam-cad-windows-build.git alam-cad
cd alam-cad
git status --short --branch
git rev-parse HEAD
python3 Astra-Handoff/validate_capabilities.py
```

The repository's default branch is the independent Windows build job. This source branch contains a full snapshot of KiCad `1f667ac525d6b29f66e28f75daefec7ee619c571` plus ALAM CAD checkpoint `e32e91311edddf724db754602f2acd6a40c5ce9d` and subsequent packaging documentation/recipes. The pinned upstream root tree is `4c62ae0cd6f7fdc1a3422ab86cceaa6bd8f6d11a`; it is the parent snapshot's exact tree so the registry can validate source paths offline. Use the normal clone above, **not** `--depth 1`, to retain the parent tree. Upstream history and release tags are not included in this compact source branch. For the original, see [KiCad source](https://gitlab.com/kicad/code/kicad). A release build without upstream annotated tags falls back to `11.0.0-rc1` in `cmake/KiCadVersion.cmake`; the CLI still reports the actual source branch build commit. It is not an official KiCad release.

## Dependencies

Use a recent supported Ubuntu x86-64 build host (Ubuntu 24.04 LTS or newer is a candidate; this exact Ubuntu build has not been executed here). **Ubuntu 22.04 stock packages are not sufficient:** for example, [Jammy's libgit2 is 1.1](https://packages.ubuntu.com/jammy/amd64/libgit2-dev), but this source requires at least 1.5. Prefer an isolated newer build machine/container over swapping system libraries on 22.04; use the matching newer userspace to run the resulting ELF unless compatibility was tested. Configure is the authority; do not switch off core features to make it green.

### Ubuntu 24.04 developer environment

The package list is derived from KiCad's install-deps.sh, core CMake probes and shader tools. Documentation/deb-packaging-only tools are omitted. All listed packages were found in Ubuntu Noble's official amd64 main/universe indexes, including libgit2 1.7.2, wxWidgets 3.2.4, CMake 3.28.3, protobuf 3.21.12 and OpenCASCADE 7.6.3. Availability is not a compiled test. See [upstream Linux instructions](https://dev-docs.kicad.org/en/build/linux/).

```bash
# Bash, from this checkout on a dedicated Ubuntu development machine.
mapfile -t deps < alam-cad/linux/ubuntu-24.04-amd64.packages
sudo apt-get update
apt-get -s install --no-install-recommends "${deps[@]}"
# Only after reviewing the simulated changes and disk usage:
sudo apt-get install --no-install-recommends "${deps[@]}"
df -h "$PWD" "$HOME"
```

### Ubuntu 22.04 without replacing system libraries

If Docker is already installed, build the provided Ubuntu 24.04 toolchain image. The context is only the small toolchain directory, not your repository. The source stays read-only, output belongs to your normal UID, and the container gets neither the host home nor Git credentials. The initial image and Python setup need network; Ubuntu apt package versions are not frozen.

```bash
# From the checkout on the Ubuntu 22.04 host:
docker build -t alam-cad-noble-tools:local ./alam-cad/linux
mkdir -p "$HOME/alam-container-work/home"
docker run --rm -it --user "$(id -u):$(id -g)" -e HOME=/work/home \
  --mount "type=bind,src=$PWD,dst=/src,readonly" \
  --mount "type=bind,src=$HOME/alam-container-work,dst=/work" \
  --workdir /src alam-cad-noble-tools:local bash
# Inside this shell, follow the build/test block below.
# Keep the same /work and /src paths to reopen the build in this image.
```

The checkout is approximately 1.3 GiB of source before Git metadata. A full build additionally needs dependency packages, C++ objects, tests and staging space; do not size the build by the checkout alone. Do not install into `/usr` or overwrite your current KiCad.

## Build, check, and launch

```bash
set -euo pipefail
SRC="$PWD"
ROOT="$HOME/alam-work/$(git rev-parse --short=12 HEAD)"
BUILD="$ROOT/build"; STAGE="$ROOT/stage"
mkdir -p "$ROOT"
# Once per clean venv. Will not overwrite an existing environment.
./alam-cad/linux/prepare-venv.sh "$ROOT/venv"
./alam-cad/linux/configure.sh "$ROOT" "$ROOT/venv/bin/python"
cmake --build "$BUILD" --parallel 2
cmake --build "$BUILD" --parallel 2 --target qa_pcbnew
cmake --install "$BUILD"
# Needed for first use: the native source does not itself bundle standard design libraries.
"$ROOT/venv/bin/python" -I -B alam-cad/linux/stage_libraries.py "$ROOT"
"$ROOT/venv/bin/python" -I -B alam-cad/linux/stage_libraries.py "$ROOT" --verify-only
export KICAD_CONFIG_HOME="$ROOT/test-config"
mkdir -p "$KICAD_CONFIG_HOME"
unset LD_LIBRARY_PATH  # configure.sh embeds relative ELF runtime paths.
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

The checkout now uses a relative `qa/tests/resources → ../resources` symlink so real QA resources resolve wherever you clone. The Linux configuration sets an ELF runtime search path because the diagnostic worker deliberately clears inherited `LD_LIBRARY_PATH`. The Python 3.12 x86-64 requirements select a single checked PyPI hash per artifact. Only `diffimg`, an image-test dependency, lacks a wheel; its checked source archive is built with separately hash-pinned setuptools and wheel.

A Docker shell without a display is for headless builds and Xvfb tests. Run a binary built against Noble userspace inside that userspace, not directly on untested Jammy libc. On a Wayland desktop, you can opt in to share only the display socket (no global X11 access, home mount or privileged container). This display/GPU path has not been tested on your PC:

```bash
# Host, after building in the container.
: "${WAYLAND_DISPLAY:?Requires an active Wayland desktop}"
case "$WAYLAND_DISPLAY" in */*) echo 'Expected a Wayland socket name, not a path'; exit 1;; esac
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
REV=$(git rev-parse --short=12 HEAD)
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/work/home \
  -e WAYLAND_DISPLAY=/tmp/alam-wayland -e GDK_BACKEND=wayland -e XDG_RUNTIME_DIR=/tmp/alam-runtime \
  --tmpfs "/tmp/alam-runtime:rw,nosuid,nodev,mode=0700,uid=$(id -u),gid=$(id -g)" \
  --mount "type=bind,src=$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY,dst=/tmp/alam-wayland,readonly" \
  --mount "type=bind,src=$HOME/alam-container-work,dst=/work" \
  alam-cad-noble-tools:local "/work/home/alam-work/$REV/stage/bin/kicad"
```

The native manager's executable is still named `kicad`; its manager and first-run display branding is ALAM CAD. The local MCP remains read-only. For its SDK smoke and optional journal configuration, see [MCP docs](alam-cad/mcp_stdio/README.md). Previous Linux proof was **three native translation units**, not a linked Ubuntu GUI; real ERC/DRC/parity was previously exercised with stock KiCad. Treat each freshly built fork executable and its tests as separate evidence. Keep the full logs and note skips distinctly. No fabrication or live-edit capability is implied.

Windows CI source and the precise overlay manifest are under [Astra-Handoff/Windows-Cloud](Astra-Handoff/Windows-Cloud/). To reproduce the small Windows overlay on demand, run `python3 Astra-Handoff/Windows-Cloud/reproduce_release_overlay.py NEW_OUTPUT_DIRECTORY`; the helper reads Git blobs, validates all 31 source hashes, and will only write the expected ZIP/base64 into a new directory. The separate `main` branch has its own CI inputs. The [Windows release dispatch](https://github.com/Omnicode786/alam-cad-windows-build/actions/runs/50994183715) started when the repository was private. A fresh dispatch after publication is not enabled by that run: the existing workflow checks for a private-repository event. Cloning or building locally does not start CI.

[Linux validation evidence and reproducible component tests](Astra-Handoff/LINUX-PORTABILITY-VERIFICATION.md). A complete standard-library staging run on Debian finished in 117 seconds and was independently rechecked; it was not a full Ubuntu application build. The stock library helper fetches the exact symbols, footprints and templates shipped by the Windows recipe from official KiCad repositories; it stages into the private prefix, fixes versioned default table URIs, refuses to replace differing files, verifies 223 symbol-library entries and 155 footprint-library entries, and leaves optional large 3D model data out. It does not overwrite your personal library tables.
