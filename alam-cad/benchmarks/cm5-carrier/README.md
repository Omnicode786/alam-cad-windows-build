# CM5 sensor-bus engineering-change benchmark

Open **eco/CM5_MINIMA_3.kicad_pro** in ALAM CAD for the modified six-layer carrier. **baseline/** is the corresponding unmodified CAD reference (CAD files and local libraries, not a duplicate model installation). **review-exports/** contains native Gerbers, plated/unplated drills, and three GLBs that let you compare just the board, the board plus the sensor connector J502, and the board with seven selected connectors. The last is only a partial assembly model. These are regression artifacts for inspection, **not fabrication deliverables**.

This is an engineering change to the credited KiCad CM5 MINIMA example by Pierluigi Colangeli, **not** a newly designed computer or an electrically qualified product. The multi-sheet source includes the CM5 module, USB, Ethernet, HDMI, PCIe/M.2 and an accelerometer. The fork must track the sensor-bus change consistently across that existing hierarchy, board and reports. See [MODIFICATIONS.md](MODIFICATIONS.md) (in the generated project: `eco/ALAM-MODIFICATIONS.md`) for circuit details, assumptions, attribution and source. Existing hardware files retain CERN-OHL-S-2.0 with the included complete original license.

## Run against a real build

Requires Python 3.10+, Git, a complete source checkout with the unchanged pinned `demos/cm5_minima` subtree, trusted native KiCad-compatible ALAM CAD CLI 11 and matching installed public library data. No PyPI modules, network, user-specific settings or active board are required. Do **not** select an existing directory for `--out`. The Linux command is portable source guidance; the recorded product run was Windows.

```powershell
# From repository root; $release is your extracted ALAM CAD Windows bundle.
& "$release\mcp-python\python.exe" -I -B .\alam-cad\benchmarks\cm5-carrier\run.py --cli "$release\bin\kicad-cli.exe" --out "$HOME\Downloads\ALAM-CAD-Complex-Benchmark"
```

```sh
python3 alam-cad/benchmarks/cm5-carrier/run.py --cli /path/to/alam/bin/kicad-cli --share /path/to/alam/share/kicad --out ~/alam-cm5-review
```

## What constitutes a pass

- Check the input Git tree and use only dedicated destinations. Run native XML netlist export, error/warning ERC, and DRC with schematic parity on the reference, ECO, and a separate disposable fault-injection variant. Every protected input byte must remain unchanged during diagnostics. Record program version, executable SHA-256, wall times and per-category observations in `result.json`. Each run gets an isolated configuration; project-local libraries and selected matching bundled symbol/footprint libraries are registered. Missing third-party libraries are reported, never silently suppressed.
- Each exact symbol/footprint pair R501 and R502 must change from 2k2 to 1k5, with every named native net retaining precisely the same pin membership, and no other BOM value/footprint changing. SCL/SDA must have matching endpoints. Compare each placed footprint's actual pad-number multiset (including duplicated mechanical pads) with its pinned library definition. This does not verify manufacturer land-pattern dimensions or pick an orderable part number.
- The ECO must add no diagnostic delta at rule/severity/category and native affected-item UUID level. The deliberately broken variant must surface **three independent witnesses**: the specific under-width SCL segment against the added rule, an ERC finding for disconnected R501 pin 2, and a native schematic/board mismatch on R501. A nonzero findings exit is expected for a flawed fixture; it is not an infrastructure crash. No deliberate fault is saved in the user-facing ECO project.
- Export all six copper layers plus masks, silkscreens and outline, verify Gerber termination and both Excellon drill files, and parse the native GLB containers, scenes, meshes and primitives. Assert adding the specific project-local connector and the connector group increases mesh coverage compared with board-only. Does not certify toolpath, impedance, layer composition, all models, mechanical fit or manufacturability. Saved zone fills are used. Excluded/ignored checks are not passes.

## Outputs and interpretation

`result.json` at the user-selected destination is the run's actual result. A compact checked-in representative run is in `windows-result.json` next to the driver. The original reference already has genuine ERC, DRC and board/schematic discrepancies under the release engine. Regression success means **those observations did not worsen and the engineered faults were detected**, not “zero errors.” See the category counts and ignored checks before interpreting the outputs. Nothing is sent to a manufacturer, no user board is altered and no external state is written by the CLI.

## Recorded Windows outcome

ALAM CAD release 50994183715 (CLI 11.0.0): the reference and ECO each produced 6 ERC errors and 2 warnings, 3 ordinary DRC errors and 174 warnings, 20 parity warnings and zero reported unconnected items. The 6 ERC errors are bus-member conflicts. The three DRC errors are two copper-to-edge clearances and one overlapping courtyard. The isolated library mapping resolves the referenced stock libraries; one schematic symbol refers to a third-party footprint library not supplied. Seven ignored native check categories are listed verbatim in the JSON. The two configurations had identical affected-item UUID multisets, and each seeded fault was detected only in the broken variant. These are findings in the **reference design under this release**, not newly introduced application bugs. The Windows portable release includes no complete standard 3D-model library.

The six-layer reference has 112 placed footprints, 60 distinct footprint-library identifiers, 220 named PCB nets, 1,884 straight track segments, 200 routed arcs, 444 vias, 14 zones and eight schematic files. Native schematic XML netlist exported 89 components and 218 nets. These are distinct counts from different representations, not evidence that two electrical nets were lost. The assembly-subset GLB had 21 nodes and 10 meshes; the bare board had one mesh. This verifies selected model inclusion, not full assembly.

After a successful run, `python alam-cad/benchmarks/cm5-carrier/review.py --cli /path/to/alam/bin/kicad-cli --out /your/existing/benchmarks/output` adds the multi-sheet PDF and vector top-copper/silkscreen drawing. Apply the same optional `--share` as above. The Windows PDF export substituted Times New Roman Bold for unavailable Avenir Black; this is a presentation detail. With NumPy and Pillow installed, `python alam-cad/benchmarks/cm5-carrier/preview.py /your/output/review-exports/assembly-subset.glb /your/output/CM5-benchmark-preview.png` generates the two-angle illustration. It projects native GLB triangle geometry, not an editor screenshot or proof of a complete assembly.
