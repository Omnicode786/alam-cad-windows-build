# ALAM CAD: native baseline runbook

Last checked 21 December 2026, 18:02 UTC. **Source available; no native configure, build, test suite or install was run.** These commands form the next controlled run, not a record of work already done.

## 0. Baseline and environment decision

Start from GitLab upstream source commit `1f667ac525d6b29f66e28f75daefec7ee619c571`. The initially clean tracked tree returned `11.0.0-rc1-342-g1f667ac525` from `git describe --dirty`; the archive fallback is `11.0.0-rc1`. ALAM CAD edits can make the tree dirty without changing HEAD. Record tracked changes before configure; do not reset, stash, or overwrite work other agents are doing. A locally staged fork must be labeled as such and never confused with upstream 11.0.0 RC1.

| Environment | Observed | Decision |
|---|---|---|
| Windows x64 laptop, the existing checkout | C: and TEMP share **2.43 GiB** free. Git's existing pack alone is **2.88 GiB**. No CMake/CTest, Ninja, MSVC developer commands, vcpkg or KiCad CLI resolved in the checked shell. No default VS installer locator or configured KiCad build/cache/presets found. | Do not start native configure, dependency restore, duplicate checkout, or compilation on C:. Best Windows route: a provisioned MSVC Developer PowerShell and a sufficiently roomy local NTFS volume for build, staged files, vcpkg, its downloads, and temporary data. Keep this checkout; don't touch OneDrive settings or delete existing work. |
| Dot cloud computer | Debian **13.7**, x86_64, GCC/G++ **14.2.0**, Python **3.12.16**, 19 GiB free on workspace, 4.9 GiB tmpfs. No source checked out; CMake/CTest, Ninja, wx-config and protoc not found; build dependency pkg-config probes did not resolve. Current executor profile is read-only. | Can't build the fork as configured. Do not clone or install on this executor. A suitable Linux build job needs an approved writable, provisioned workspace and read access to the intended source tree. No other Linux computer was connected. |
| Cloud's installed upstream CLI (not the fork) | Observed `/usr/bin/kicad-cli` **10.0.8**, compiled SHA `e432beac2668303194ba2040274f9e5efe773fc0`; reported wxWidgets 3.2.8, ngspice 44.2, GCC 14.2.0 and `KICAD_IPC_API=ON`. Top-level help lists `fp, jobset, pcb, sch, sym, version`; no `api-server` command. Version/help printed but initialization hit read-only errors writing settings/cache/lock paths, including `/tmp`. | Observed capability discovery only. No DRC/ERC fixture test, real IPC connection, or ALAM CAD executable was verified. |

**Storage gate:** budget separately for generated objects/PDBs, dependency downloads and builds, binary cache, and one staged install, and measure what is left after dependency restore. A planning reserve of **60 GiB** for a cold Windows build and **40 GiB** for a prepared Linux baseline is a conservative starting point, not an upstream minimum or a guarantee. Prefer a build out of the existing synced source tree, with build and cache on the extra volume. Confirm screenshots and GUI QA separately on the actual desktop after native readiness.

## 1. Before touching a build directory

From the intended repo, record:

~~~text
git rev-parse --show-toplevel
git rev-parse HEAD
git describe --dirty
git status --short
cmake --version
ctest --version
ninja --version
~~~

The root declares C++20, CMake 3.22 ordinarily and 3.28.1 in its MSVC branch. **CMake 3.30+** is needed for the checked-in sample's schema 9. Start with upstream-compatible defaults; the build already sets CTest QA ON and I18N OFF. The platform's successful configure and cache are authoritative for actual libraries and paths. The local source lists are `CMakeLists.txt`, `vcpkg.json`, `vcpkg-configuration.json`, `install-deps.sh`, and `qa/tests/requirements.txt`. The Debian package-list script is not authority to install or alter the current OS; follow the [Linux build guide](https://dev-docs.kicad.org/en/build/linux/) and use exact compatible distro package versions in a provisioned environment.

### Windows x64, short paths, MSVC/Ninja

1. Use the [official Windows guide](https://dev-docs.kicad.org/en/build/windows-msvc/index.html) and an x64 Visual Studio Developer PowerShell. Verify `Get-Command cl,cmake,ctest,ninja`. Choose a dedicated volume with sufficient free space. Use the vcpkg tool commit of the matching Windows builder in addition to the checked-in vcpkg registry baseline; the two are not interchangeable.
2. Only once on a provisioned machine, copy `CMakePresets.json.sample` to the local ignored `CMakePresets.json` if there is no existing local copy. In hidden configure preset `msvc`, set the proper short `VCPKG_ROOT` (forward slashes in JSON); set `VCPKG_BINARY_SOURCES` to `default;nuget,https://gitlab.com/api/v4/projects/27426693/packages/nuget/index.json,read`. Add `VCPKG_OVERLAY_TRIPLETS` equal to `${sourceDir}/tools/custom_vcpkg_triplets` in its cache variables. Make the base test preset `test-base` hidden if it has no configure preset. Keep Windows kit and vcpkg path changes local to this task; don't alter global environment, registry, antivirus or updater policy.
3. Confirm presets. `msvc-win64-debug` is the **configure** preset, `win64-debug` is the **build** preset. Runtime-only dependencies already installed elsewhere do not satisfy configure.

~~~powershell
cmake --list-presets
cmake --build --list-presets
ctest --list-presets
# Example drive/path only: replace X: with a checked, provisioned volume.
$B = 'X:/alam-cad-native/build/win64-debug'
$Staged = 'X:/alam-cad-native/stage/win64-debug'
cmake --preset msvc-win64-debug -B $B "-DCMAKE_INSTALL_PREFIX=$Staged"
if ($LASTEXITCODE -ne 0) { throw 'Configure failed' }
cmake --build $B --parallel 2
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
ctest --test-dir $B -N
ctest --test-dir $B --no-tests=error --output-on-failure -R '^(qa_api|qa_eeschema|qa_cli|qa_pcbnew_.*)$'
if ($LASTEXITCODE -ne 0) { throw 'Test gate failed' }
~~~

When the default sample output directory is on an approved writable volume with room, the equivalent un-overridden build command is `cmake --build --preset win64-debug --parallel 2`. When overriding `-B`, keep using the explicit build path or later preset invocations can select the wrong tree. Confirm pytest prerequisites against the exact interpreter that CMake selected before running the test gate; use the targeted `qa_python_deps` only in approved isolated Python. In Debug use the same dependency DLL directories as the official build-tree launch guide. Stage with `cmake --install $B` only after the gate passes; validate app and CLI with the stage's own environment. Do not use the official Windows packaging builder for normal dev; signing/installers and publish are later gates.

### Linux x64, separate build and stage

Use GCC, CMake and Ninja with native dependencies already prepared by the environment. Use a test venv with pinned/recorded dependencies; the root consumes an explicit `PYTHON_EXECUTABLE`. Use user-owned directories, not `sudo make install`. Keep Linux and Windows caches separate.

~~~bash
set -euo pipefail
# Run from the verified source root; HOME/kicad-work must be approved and roomy.
B="$HOME/kicad-work/build-1f667ac"
STAGE="$HOME/kicad-work/stage-1f667ac"
cmake -S . -B "$B" -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DCMAKE_INSTALL_PREFIX="$STAGE" -DKICAD_BUILD_QA_TESTS=ON \
  -DPYTHON_EXECUTABLE="$(command -v python3)"
cmake --build "$B" --parallel 2
ctest --test-dir "$B" -N
ctest --test-dir "$B" --no-tests=error --output-on-failure \
  -R '^(qa_api|qa_eeschema|qa_cli|qa_pcbnew_.*)$'
cmake --install "$B"
~~~

If specifically needed, the [official Linux instructions](https://dev-docs.kicad.org/en/build/linux/) allow `-DKICAD_USE_CMAKE_FINDPROTOBUF=ON` when package discovery requires it. Do not patch out required dependencies or silently disable failing test suites just to obtain a green build.

## 2. Prove the right artifact

- Run the **absolute path** to the just-built or staged CLI with `version --format commit`, `version --format about`, and `--help`. Use build-tree runtime environment `KICAD_RUN_FROM_BUILD_DIR=1` only when using the build tree; it doesn't supply libraries or change the default symbol/footprint data search. Isolate the fork's settings and fixtures from stock KiCad and user projects.
- Record `CMakeCache.txt`, the log and CTest discovered/selected/executed/skipped counts. One valid regex match is not proof all expected suites exist. Check for `qa_api`, `qa_eeschema`, `qa_cli`, and `qa_pcbnew_*` explicitly; expect `qa_spice` if enabled. Build `qa_all_tests` separately when tests were excluded from the default target. The older `qa_python` target is not a CTest registration at this HEAD. For typical headless tests see the [testing guide](https://dev-docs.kicad.org/en/components/testing/).
- Use freshly copied disposable fixtures for real CLI DRC/ERC and JSON checks. Verify both a known violation and a known clean run; keep correct project/rule siblings and distinguish reported violations from process failure. If available on the actual candidate, probe the local `api-server` help/handshake and native read-only tools separately. Never claim the stock cloud CLI validates fork IPC or GUI.
- Do a staged GUI run on the target OS: launch manager, open a copied project, open schematic and PCB editor, check labels/theme/icons, run a native check, save/reopen to confirm compatibility. Verify branding alone does not rename internal protocol, file suffixes, project records or existing install locations. Until executed, list each gate as pending, not passed.

## Follow-up: off-PATH and alternate-host checks

Checked at 18:36–18:40 UTC on 21 December 2026. The laptop reported **2.29 GiB** available, and the drive inventory exposed only C:. Neither mapped shares nor substituted drives were present. The Default Codex Cloud configuration has no repository attached and does not demonstrate a writable/preconfigured KiCad build host. No remote job, duplicate checkout, install, or user/profile change was requested.

Unity's installed Android SDK contains callable CMake **3.22.1-g37088a8-dirty** and Ninja **1.10.2**, and its NDK has a host-executable Clang for Android. This does not make a native Windows KiCad toolchain: CMake is below the MSVC build branch and schema-9 preset requirements, and the NDK targets Android rather than Windows. Checks of both standard Visual Studio compiler roots and the 32-bit Program Files Windows SDK headers/libs paths did not resolve an installed native toolchain. Installed .NET and Microsoft VC redistributable runtime are not C++ compiler/SDK substitutes.

**Best next step:** use the existing source with a roomy, prepared Windows x64 machine/volume (for the actual Windows build) or connect a prepared Linux machine for a CLI/CTest baseline first. Require writable build, cache, and temporary directories plus a compiler, all declared dependencies and CMake 3.30+ if using the presets; then capture the candidate's own `version --format commit` and execute the runbook gates. Do not reuse Android CMake/NDK, copy native toolchain files between platforms, or delete anything to make space.

