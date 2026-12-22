# Files, CLI and IPC

Paths refer to the audit pin in the [README](README.md). For saved checks and outputs start with CLI; for supported live-design edits use IPC. Internal C++ classes are not a public SDK.

| Surface | Verified entry and responsibility |
| --- | --- |
| Projects | `common/project/project_file.cpp::PROJECT_FILE` registers numbered migrations; `common/settings/json_settings.cpp` implements the settings framework. `common/project/project_local_settings.cpp` is separate. |
| Schematic native I/O | `eeschema/sch_io/sch_io_mgr.cpp::SCH_IO_MGR::FindPlugin` → `eeschema/sch_io/kicad_sexpr/sch_io_kicad_sexpr.cpp::LoadSchematicFile/SaveSchematicFile` and sibling parser `sch_io_kicad_sexpr_parser.cpp::ParseSchematic`. Native symbol library cache is in `sch_io_kicad_sexpr_lib_cache.cpp`. |
| PCB native I/O | `pcbnew/pcb_io/pcb_io_mgr.cpp` → `pcbnew/pcb_io/kicad_sexpr/pcb_io_kicad_sexpr.cpp::loadBoard/SaveBoard`; sibling `pcb_io_kicad_sexpr_parser.cpp` has `PCB_IO_KICAD_SEXPR_PARSER::Parse`. |
| Libraries | `common/libraries/library_manager.cpp`, `library_table.cpp`, `library_table_parser.cpp` resolve tables separately from format plugins. |
| Foreign formats and legacy | `kicad/cli/command_pcb_import.cpp` → format adapters under `pcbnew/pcb_io/`; schematic adapters under `eeschema/sch_io/`. `kicad/project_downgrade.cpp` and `include/downgrade_target.h` implement explicit older-version export in this development tree; changing a version header alone does not downgrade a file. Export may approximate, omit, or reject features. |
| CLI | `kicad/kicad_cli.cpp` → `kicad/cli/` command → job data → KIWAY face / jobs handler. See ERC/DRC examples in [the feature map](01-FEATURE-MAP.md). |
| IPC | `common/api/api_server.cpp`, `common/api/api_plugin.cpp`, `common/api/api_plugin_manager.cpp`; `api/proto/common/commands/editor_commands.proto` (BeginCommit/EndCommit), `api/proto/board/board_commands.proto` → `pcbnew/api/api_handler_pcb.cpp`. Pinned master also has `api/proto/schematic/schematic_commands.proto`, `eeschema/api/api_handler_sch.cpp`, and `kicad/cli/command_api_server.cpp`. A protobuf declaration is not proof a handler is implemented. |
| Regression | `qa/tests/eeschema/test_save_load_schematic.cpp` covers simple, hierarchical and legacy cases; `qa/tests/pcbnew/test_io_mgr.cpp` probes footprint library conversion/plugin behavior. |

## Model/persistence checklist

- `.kicad_pro` holds shared settings, `.kicad_prl` and `fp-info-cache` local state/cache. Include the right `.kicad_dru`, project library tables, relative child sheets and model resources.
- `.kicad_sch` includes used symbol definitions, placed instances, graph items and hierarchical links. Two instances of the same child sheet may have different UUID instance paths. References alone are not stable object identities.
- `.kicad_pcb` includes embedded footprint instances, pads, net/layer data, tracks, vias, zones and board setup. Updating a library definition does not silently update all placed instances.
- `.pretty` directories contain `.kicad_mod` footprints. `.kicad_sym` can hold multiple symbols or one file in an unpacked library folder (usually `.kicad_symdir`); `sym-lib-table` and `fp-lib-table` locate libraries. Legacy `.sch` needs its matching `*-cache.lib` for faithful loading.

## Suggested read-only MVP and later edit boundary

Detect `kicad-cli version` and subcommand `--help`, run on a copy preserving relative layout, and write outputs outside the source input. CLI examples: `sch erc --format json --exit-code-violations -o erc.json Board.kicad_sch` and `pcb drc --format json --schematic-parity --exit-code-violations -o drc.json Board.kicad_pcb`. Exit 5 with that flag represents violations, not a tool crash. Avoid `--save-board` for read-only checks. PCB import supports a JSON report (`--report-format json --report-file …`); confirm actual layer/pad/connectivity conversion. For later supported IPC edits, identify the intended document, preview the transaction, inspect every per-item result before commit/drop, read back and save; CLI checks saved files, not unsaved GUI state.

KiCad 9/10 IPC requires a running GUI and is PCB-editor based; use CLI for export. Documented 11/development adds headless and schematic capabilities. Probe the installed version; the old SWIG pcbnew interface is deprecated. Do not treat anything here as a test of a running build.

Primary references: [native format overview](https://dev-docs.kicad.org/en/file-formats/sexpr-intro/), [project/file inventory](https://docs.kicad.org/10.0/en/kicad/kicad.html), [downgrade design](https://dev-docs.kicad.org/en/components/older-version-export/index.html), [stable CLI](https://docs.kicad.org/10.0/en/cli/cli.html), [IPC add-on compatibility](https://dev-docs.kicad.org/en/apis-and-binding/ipc-api/for-addon-developers/).
