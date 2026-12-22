# Retry the failed Windows GUI smoke without rebuilding

This recipe checks **the exact original candidate** on a standard public `windows-2022` hosted runner. It does not build, repackage, sign, release, modify or upload the application. Only the repository owner can dispatch it from `main`; no PR/push/scheduled triggers, write token, secrets, paid/larger runner selection or artifact generation.

## Why retry

Release run [50994183715](https://github.com/Omnicode786/alam-cad-windows-build/actions/runs/50994183715), job [157574242154](https://github.com/Omnicode786/alam-cad-windows-build/actions/runs/50994183715/job/157574242154), passed native CLI/MCP/journal checks, library tables, first-run wizard and seeded manager, then timed out with only the title **Information** recorded for the PCB editor. The PCB and schematic clean-runner GUI gates were not verified. Do not call the old release workflow successful.

The original `ci/Native.ps1` used the default OpenGL backend and inspected only the started process's main title. The pinned source selects OpenGL by default (`common/settings/common_settings.cpp`); `common/draw_panel_gal.cpp::SwitchBackend` reports a failed OpenGL capability check through `showMessageLater` and `DisplayInfoMessage` (`common/confirm.cpp`), whose window title is “Information”. This is a plausible explanation, **not a recovered dialog message**. The public fixture has one rectangular Edge.Cuts outline, so the separate “mixed legacy edge widths” warning does not explain this case. The retry enables `KICAD_SOFTWARE_RENDERING=1` only for the hosted UI phase. A pass verifies native software-rendered GUI startup, not accelerated graphics or all real desktops.

## Install layout

These files are staged here as a single reviewable change; to enable them on the default branch of the build repo use:

| Staged file | Path on release repo `main` |
| --- | --- |
| `windows-smoke-retry.yml` | `.github/workflows/windows-smoke-retry.yml` |
| `get_candidate.py` | `ci/smoke-retry/get_candidate.py` |
| `Smoke.ps1` | `ci/smoke-retry/Smoke.ps1` |
| `UiSummary.ps1` | `ci/smoke-retry/UiSummary.ps1` |

The repo must be public and the standard runner freely available; repository and owner numeric IDs, repository name, actor, triggering actor, default `main`, and an affirmative manual input are checked. The only action is the same immutable `actions/checkout` revision as the original release; credentials do not persist. Download uses only the Actions REST read scope, validates source run/repository metadata and archive hashes, and never forwards the API credential to storage hosts. A token is passed only to the download step, not test code.

## Pinned artifact, not a moving “latest”

- Repo ID `1506679932`; original workflow `463500584`; run `50994183715` attempt 1; original build workflow commit `995ec815467f79f7c53d71de4dc8dbeabcb753cc`.
- Artifact `17533597968` / `ALAM-CAD-Windows-x64-candidate`, 343,614,206 bytes; outer SHA-256 `2690cba617fd4dbb699cfcfca6f78f3c145c4c8289eb6f0820a0274f3e7120a2`.
- Inner ZIP `ALAM-CAD-Windows-x64.zip`, SHA-256 `e43ee347992c2247615a2a18b928a4f3a22068f719f66fe8526b317de5283aac`; compare both inner content and packaged `SHA256.txt` to this pinned value, not just to each other. CLI SHA-256 `6b90567c8fff38cb478b3d25da12799e18c2afbf5ff2d57a6b0a6b9b861ec3ed`.
- The original artifact has short retention. If it expires the online retry **fails**; do not silently select a different build or upload a substitute.

## Gates

A separate clean profile and a minimal Windows runtime PATH are used. The actual unpacked candidate must report the pinned native source commit, pass the same four packaged suites as the original job (7 MCP stdio, 1 native ERC/DRC/parity stdio, 16 journal, 3 journal-over-MCP), and resolve every one of 223 symbol and 155 footprint library URIs.

GUI gates are four distinct native processes: pristine wizard, separately seeded real manager, actual fixture PCB editor, actual fixture schematic editor. Exact expected title pattern, responsive and enabled visible window, no active visible blocking popup, and three consecutive successful observations are required. Both editor gates run even if one fails. No clicking through modal dialogs, simulated screenshots, bare process starts, or treating a wizard as a manager. On timeout a separate bounded UI Automation helper reports visible control names from that process only (redacted, limited count and length). No screenshot or arbitrary user-profile capture. The package is never re-uploaded. If a different modal blocks either editor, it remains a failure with diagnostics.

To verify saved archive bytes offline (no network or credentials, destination must be new):

```powershell
python -I -B get_candidate.py --verify-local-outer <existing-candidate-outer.zip> --delivery <new-empty-directory-path>
```

All four packaged suites also reran locally from isolated copies under the same minimal PATH using the installed candidate: 7 + 1 + 16 + 3 = **27 passing**, no skips. The archive verification, PowerShell parse, Python parse, YAML trigger/permissions/runner checks, installed URI counts, and helper invocation with an absent PID were exercised locally. Hosted GUI success requires a new owner-dispatched job, not just these checks. This rerun cannot validate native code changes made **after** this published candidate.
