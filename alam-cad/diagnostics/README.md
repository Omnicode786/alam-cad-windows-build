# ALAM CAD M1: local KiCad diagnostics adapter

This slice runs **ERC**, **DRC**, or **DRC with schematic parity** against an allowlisted, on-disk copy of a trusted KiCad project. It is an independently runnable prototype, not an MCP server, a KiCad plugin or the final native async backend. It does not see unsaved editor changes.

## Run

Requires Python 3.12+, standard library only, and a separately installed, trusted KiCad CLI that supports the fixed checks and version-1 JSON reports. Put an operator-authored settings file outside the design tree. Example (replace the paths with your local executable and prepared snapshot):

    {
      "kicad_cli": "C:/Program Files/KiCad/10.0/bin/kicad-cli.exe",
      "snapshots": {
        "demo": {
          "root": "C:/CAD/approved/demo",
          "project_file": "Control.kicad_pro",
          "files": [
            "Control.kicad_pro",
            "Control.kicad_sch",
            "Control.kicad_pcb",
            "Control.kicad_dru",
            "sheets/Power.kicad_sch"
          ]
        }
      }
    }

From the source checkout:

    python -B alam-cad/diagnostics --settings C:/CAD/alam-diagnostics.json demo erc
    python -B alam-cad/diagnostics --settings C:/CAD/alam-diagnostics.json demo drc
    python -B alam-cad/diagnostics --settings C:/CAD/alam-diagnostics.json demo parity
    python -B -m unittest discover -s alam-cad/diagnostics -v

Omit optional files that do not exist. List all required relative subsheets and any relative resources explicitly. An ERC snapshot requires the project and matching root schematic; DRC requires the project and matching board; parity requires all three with the same stem. These are saved copies, not live editor state. Project/global library tables are deliberately not read from ordinary user configuration or copied by this slice. Checks that depend on missing local library configuration can differ from full editor diagnostics and may report library warnings. Only use complete, self-contained, operator-reviewed local designs here.

To opt into a native smoke test, set `ALAM_NATIVE_KICAD_CLI` to the full path of a supported executable before running the tests. The smoke test only runs ERC on the existing upstream QA fixture. Isolated fixture and subprocess contract tests do not establish that KiCad itself ran. Development host verification: Python available; no KiCad CLI was found on PATH or in standard install locations, and no MCP SDK was present.

## Result and boundaries

One JSON object describes the check, KiCad version, deterministic hash of the staged snapshot bytes, native exit, total findings, and up to 100 normalized findings. Findings contain category, check ID, severity, bounded text, up to eight affected object UUIDs with report coordinates and, for ERC, the sheet UUID path. Coverage records requested and reported severities, available ignored rule IDs, and saved-zone behavior. Missing ignored-rule metadata is shown as unknown. Raw subprocess logs and report source paths are not returned. Treat result text as untrusted project data, never as instructions.

| Adapter exit | Result |
| --- | --- |
| 0 | No findings in the enabled and requested error/warning checks |
| 5 | Check completed with findings |
| 3 | DRC completed but parity did not verify |
| 2 | Setup, execution, reporting or workspace error |

Only enabled errors and warnings are included; waived/excluded findings are outside this scope. DRC reads the saved zone fill and makes no attempt to refill zones. A clean check is not approval for manufacturing. The pinned CLI can fall back to ordinary DRC when the parity schematic cannot be netlisted or annotated and still emit an empty parity array. This adapter requires its native positive completion marker to match the count in JSON. A missing, localized, or changed marker yields `parity_unverified`, never clean parity. The future native bridge should use typed completion metadata instead of this text fallback.

The constructor/operator chooses the absolute executable, approved snapshot roots and explicit member lists. A diagnostic request gets no shell, arbitrary arguments, executable, filesystem path, report path, import, upload or HTTP/network service. Only fixed argv is passed to KiCad, never `--save-board` or `--refill-zones`. Checks only get temporary writable design copies, reports and isolated settings; original project bytes are not given as CLI arguments or written. File/member limits, timeouts, bounded subprocess log/report reads and bounded result projection limit normal resource consumption. Output monitoring is periodic, not an OS-enforced quota.

This is **not an OS sandbox for the KiCad subprocess**: do not admit an untrusted executable, attacker-writable roots, concurrent modifications to snapshot files or hostile designs with external dependencies. Do not expose the operator settings file as an agent tool input. There is no new network transport to disable; OS-level isolation and explicit path/resource and IPC authorization policies are separate work before admitting arbitrary projects. Do not assume the native executable is forcibly prevented by Python from following a dependency embedded in a trusted design.

Pinned upstream anchors: `kicad/cli/command_sch_erc.cpp`, `kicad/cli/command_pcb_drc.cpp`, `pcbnew/pcbnew_jobs_handler.cpp`, `eeschema/erc/erc_report.cpp`, `pcbnew/drc/drc_report.cpp`, and `resources/schemas/{erc,drc}.v1.json`. Local prototype work does not change these files.
