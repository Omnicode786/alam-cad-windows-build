# KiCad repository map for Astra 6.3

**Fork work:** See [ALAM CAD foundation and milestone gates](ALAM-CAD.md), [capability register](CAPABILITY-REGISTER.json), [build baseline](FORK-BASELINE.json) and [task registry](FORK-TASKS.json). The upstream repository map below remains evidence, not a claim of implemented fork features.

**Audited upstream revision:** [21c0b5da2e46631cec552301ff320019c7191379](https://gitlab.com/kicad/code/kicad/-/tree/21c0b5da2e46631cec552301ff320019c7191379), official `master` at audit time. **Source location:** parent KiCad folder. These local handoff notes are under Astra-Handoff/. The upstream README and tracked files were not changed.

For each request start with [feature → code and tests](01-FEATURE-MAP.md); for panels, dialogs and menus see the [UI locator](08-UI-LOCATOR.md), not a recursive file scan. Consult [architecture](02-ARCHITECTURE.md) for layers; [geometry and routing](03-ALGORITHMS.md) for model math; [files, CLI and IPC](04-FORMATS-AND-APIS.md) for integration; [build and verification](05-BUILD-AND-QA.md) for gates; and [PCB design engineering](06-PCB-DESIGN.md) for physical requirements. [directory index](07-DIRECTORY-INDEX.md) and [SOURCE-TREE.txt](SOURCE-TREE.txt) enumerates the complete tracked file tree at the pin; it is an index, not a claim each file was individually reviewed.

## First two minutes in a new task

1. Check `git -C .. rev-parse HEAD` (from here) and `git -C .. status`. If the commit has changed, recheck relevant anchors rather than relying on stale line numbers or documentation.
2. Identify the editor, UI action, owning data model, transaction and fixture before opening files. DRC is board-side; ERC is schematic-side. “Add component” may mean add a schematic symbol, place a board footprint, assign a footprint, or add a library definition. Ask for clarification only when the distinction cannot be resolved from the task.
3. Change the smallest responsible layer. Use deterministic fixtures and stable IDs, then run a focused check and adjacent regressions. Preserve user documents, prefs and libraries. No compile/install or fabrication was requested by this audit.

## Evidence and limits

Checks in this package distinguish pinned source inspection, versioned documentation, and proposed runtime tests. A stable manual is background only when the pinned development code differs. A clean local checkout check does not mean a binary was built, an ERC/DRC fixture executed, an IPC action round-tripped, or a physical board validated. Where the source tree has separate libraries/assets/packaging repositories, the inventory covers this repository only.

**Suggested instruction for Astra 6.3:** Read this README and the matching row in the feature map before editing. Open only the implicated source and test files; independently check claims against the current commit. Link exact files or symbols in your result and spell out the verification you ran.

## Checkout verification

The full-history Windows clone finished and is clean. Its checked-out commit is [1f667ac5](https://gitlab.com/kicad/code/kicad/-/tree/1f667ac525d6b29f66e28f75daefec7ee619c571); the upstream revision used for the audit is three commits ahead. A case-sensitive UTF-8 comparison matched all **21,737** tracked file paths, and all **62** architecture-evidence source blobs match the local checkout. The four version differences are in the Git commit dialog, setup wizard, and ODB++ export form (C++ and wxFormBuilder). Use the current checkout for work in those areas and recheck line anchors after updates. The checkout was not switched. No build or test suite was run.
