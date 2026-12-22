# Linux portability verification

**Checkpoint:** `e6627cdc84cb8374ac9148779dc84815ac5f48b8` (2026-12-22), ALAM CAD source branch (then private, now public). This is **component-level Linux evidence**, not an Ubuntu desktop binary or a full native build.

| Check | Result and scope |
| --- | --- |
| Host | Debian 13 x86-64, glibc 2.41, CPython 3.12.16, GCC 14.2.0. Not Ubuntu. |
| Frozen environment | Fresh `prepare-venv.sh` completed using the committed locks. 44 QA/MCP package releases; three separately pinned build-tool releases. Source-only `diffimg==0.3.0` built with those tools; `pip check` reported no broken requirements. |
| Python checks | **61 passed**: diagnostics 18, SQLite journal 16, stdio MCP 7, journal-over-stdio 3, native stdio ERC/DRC/parity 1; semantic protobuf wire contract 16 in its separate descriptor environment. Distinct checks, not all native KiCad tests. |
| Native boundary | The stock KiCad CLI was 10.0.8, commit `e432beac2668303194ba2040274f9e5efe773fc0`. Real findings were returned for the copied reference project. This is not an ALAM CAD GUI, active-document mutation, or a native fork build. |
| Edit rehearsal | GCC compiled and ran the isolated C++ edit policy. Debian stock KiCad SWIG bindings moved one permitted coordinate, saved/reopened it and restored bytes exactly; original fixture unchanged. Not live editor Undo. |
| Linux resources and loading | A real ext4 symlink with the committed Git mode 120000 and target `../resources` resolved to an actual checkout fixture. CMake 3.31.6 compiled/installed a tiny ELF shared-library fixture with the exact RUNPATH from configure.sh. After relocation and removal of inherited LD_LIBRARY_PATH, the test loaded the library from relative lib/kicad (readelf + ldd checks). This is a loader test, not a linked ALAM CAD executable. |
| Ubuntu inputs | Every one of the 62 package names in the Noble developer-toolchain list was found in Ubuntu's official amd64 main/universe package indexes. The Noble image/desktop and complete fork compilation were not run for this checkpoint. |

## Reproduce the component tests

From the source checkout, choose a new, dedicated `OUT` folder outside this repo. In the example below the stock engine is for transport compatibility; point `ALAM_NATIVE_KICAD_CLI` at the **newly staged executable** for fork evidence.

```bash
set -euo pipefail
OUT=$(mktemp -d)
./alam-cad/linux/prepare-venv.sh "$OUT/locked"
P="$OUT/locked/bin/python"
mkdir -p "$OUT/test-home/kicad" "$OUT/test-tmp"
export HOME="$OUT/test-home" TMPDIR="$OUT/test-tmp" KICAD_CONFIG_HOME="$OUT/test-home/kicad"
export ALAM_NATIVE_KICAD_CLI=/usr/bin/kicad-cli
"$P" -I -B -m unittest discover -s alam-cad/diagnostics -p test_adapter.py
"$P" -I -B alam-cad/project_memory/test_journal.py
"$P" -I -B alam-cad/mcp_stdio/test_stdio.py
"$P" -I -B alam-cad/project_memory/test_memory_stdio.py
"$P" -I -B alam-cad/mcp_stdio/test_native_stdio.py
g++ -std=c++17 -O1 -Wall -Wextra -pedantic alam-cad/editing/test_policy.cpp -o "$OUT/silk-policy"
"$OUT/silk-policy"
# Optional reference test: requires the stock distribution's pcbnew Python bindings.
/usr/bin/python3 -I -B alam-cad/editing/probe_stock_board.py qa/data/cli/basic_test/basic_test.kicad_pcb
```

The semantic test compiled temporary FileDescriptorSet data from the five pinned KiCad proto sources and standard well-known types, not generated Python source modules. The separate wire environment used `grpcio-tools==1.76.0` (libprotoc 31.1) and `protobuf==6.33.6` with binary wheels. Provide `protoc` on PATH, `PROTOBUF_INCLUDE` set to grpc_tools' `_proto` directory, and run `python -I -B -m unittest discover -s alam-cad/semantic_snapshot -p test_net_snapshot.py` from that environment. See [adapter details](../alam-cad/semantic_snapshot/README.md).

**Standard libraries:** a compact fixture passed the actual pinned upstream symbol packer and checked both official tables (223 symbols, 155 footprints) with representative local members. Reinstalling identical bytes was a no-op; a changed destination table was refused and preserved. That fixture does not claim a full real-library install.

## Full stock-library staging check

At source checkpoint `0f4fe34392f843abc56c1162551491bae059a1e5`, the committed Linux helper fetched the three pinned official source repositories (symbols, footprints and templates) and staged the actual libraries into a fresh disposable prefix on Debian. In 117 seconds it installed 15,878 new files, totaling 393,459,553 bytes. All 223 default symbol-table entries and 155 footprint-table entries resolved to staged libraries, and the three upstream notices were present. A separate `stage_libraries.py ROOT --verify-only` invocation passed on that prefix.

This verifies standard library packaging with the real datasets, not a linked ALAM CAD application or an Ubuntu desktop launch. The optional full 3D model collection was not staged. No user library tables were modified.
