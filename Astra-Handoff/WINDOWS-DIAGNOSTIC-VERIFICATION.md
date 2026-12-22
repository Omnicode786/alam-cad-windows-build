# Windows release diagnostic verification

**Result:** The packaged MCP server returned the same diagnostic findings as its packaged native CLI on ten comparisons spanning six isolated fixtures. This checks delivery of KiCad's native results, not the independent correctness of the rule engine. No user design, installed application, CI recipe, personal library table or desktop profile was modified.

## What was tested

Windows x64 portable candidate from build **50994183715**. `BUILD-IDENTITY.json` identifies checkpoint `e32e91311edddf724db754602f2acd6a40c5ce9d`, source commit `e2f767c7c01ece07be7eb33cb61f22aa1042bf2a`, upstream `1f667ac525d6b29f66e28f75daefec7ee619c571`, and overlay SHA-256 `ecdf3d589a1ec085c4dfb15f244702bfe99a8215b17a324806fce08c24c26cb1`. Tested `bin/kicad-cli.exe` SHA-256: `6b90567c8fff38cb478b3d25da12799e18c2afbf5ff2d57a6b0a6b9b861ec3ed`; native reports identify version 11.0.0. Bundled Python 3.12.10, MCP SDK 2.4.0. This is not a statement about other builds.

| Fixture | DRC | ERC | DRC with schematic parity |
| --- | ---: | ---: | ---: |
| Arc/copper-to-board-edge clearance | 1 | — | — |
| Arc skew fixture | 6 | — | — |
| Creepage | 4 | 8 | 4 |
| Net-chain tuning profiles | 10 | 66 | 10 |
| Creepage with malformed outline | 5 | — | — |
| Synthetic blank, closed rectangular outline | 0 | — | — |

Counts are **all returned findings for that invocation**, not just parity discrepancies or failures of the named rule. For example, the four findings in creepage parity were regular DRC findings; the parity check ran with no parity discrepancies. The six findings on the skew fixture were missing-library warnings, not evidence of detected skew.

All ten comparisons agreed on outcome, native exit (0 clean; 5 findings), native version, complete category/rule/severity multiplicities, totals and severity coverage. Eleven distinct rule IDs were observed. Revisions matched across modes on each fixture; missing-schematic ERC and parity both returned `missing_input` rather than a clean result. All source fixture files remained byte-for-byte unchanged. See [recorded revisions, rule IDs and per-category counts](WINDOWS-DIAGNOSTIC-ORACLE.json).

| Released suite | Result |
| --- | --- |
| Default SDK stdio protocol | 7 passed |
| Opt-in read-only project-memory stdio | 3 passed |
| Native basic fixture via stdio, including ERC/DRC/parity | 1 passed |
| Local intent journal | 16 passed |
| Diagnostics adapter, **as packaged** | 16 passed, 1 missing-reference error, 1 Windows symlink-permission skip |
| Same diagnostics, with pinned missing reference copied to **scratch only** | 17 passed, 1 skipped; the simulated Windows reparse-marker test did pass |

## Reproduce

From the checkout root, with `$release` set to the directory containing the **trusted** unpacked candidate's `bin` and `mcp-python`:

```powershell
& "$release\mcp-python\python.exe" -I -B .\Astra-Handoff\verify_windows_diagnostic_oracle.py --release $release
```

The [driver](verify_windows_diagnostic_oracle.py) copies the five pinned upstream regression designs, builds a blank control, and uses a temporary operator manifest; it never enrolls a user's project. Each direct native run gets its own copy and fresh local configuration. It verifies the fixture revision before interpreting results, compares the full finding multiset (all ten cases fit below the 100-row projection cap), checks that ignored rules and saved-zone status remain visible when reported, and prints a path-free JSON summary. It requires a working Windows Python event loop; sandboxes that block even Python's internal loopback wakeup may stall before stdio initialization.

## Release gap and proposed next-package fix

The packaging selectors in `Windows-Cloud/GitHub-Upload/ci/Native.ps1` and the corresponding `Windows-Cloud/Build.ps1` stage `basic_test.kicad_*`. That copies the three design files, not the upstream captured `qa/data/cli/basic_test/basic_test.erc.json` used by `test_pinned_native_erc_report_fixture_shape`.

For a future package, copy **that one exact file** alongside the three inputs. At the pinned upstream the Git blob is `6720fc34499443e847397ffe630bf5f076b68c6b`. Validate the staged reference against the pinned Git blob (or compare raw bytes with the selected checkout, accounting for line-ending normalization) and run the adapter suite on the extracted bundle with no source checkout available. Do not generate an expected report from the candidate under test or silently skip this test. This is a packaging proposal; the installed candidate and both CI recipes were left unchanged.

## Scope limits

- These are saved-design, read-only diagnostics, with error/warning severities and the **saved** zone fills. Ignored rules and excluded severities are not passes. No all-rule DRC regression, zone refill, copper routing, live editor mutation, fabrication check or arbitrary design correctness is claimed.
- An isolated library configuration does not automatically enroll symbol or footprint libraries. In this run `Resistor_SMD` was absent from the footprint table and emitted `lib_footprint_issues`. Do not suppress these warnings or assume the physical part is wrong. A future explicit, revision-pinned, read-only library mapping should be tested both present and missing without importing a personal configuration.
- The CLI is the authority for this transport comparison, not an independent electrical oracle. Detecting a shared engine error requires upstream tests, project-specific constraints and, where relevant, engineering review.
