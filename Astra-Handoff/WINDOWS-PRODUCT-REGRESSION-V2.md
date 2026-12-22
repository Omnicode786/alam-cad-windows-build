# Windows packaged-product export regressions

**Release tested:** Windows x64 portable candidate, Actions run `50994183715`. Its `BUILD-IDENTITY.json` records checkpoint `e32e91311edddf724db754602f2acd6a40c5ce9d`, source commit `e2f767c7c01ece07be7eb33cb61f22aa1042bf2a`, upstream `1f667ac525d6b29f66e28f75daefec7ee619c571`. Package CLI SHA-256: `6b90567c8fff38cb478b3d25da12799e18c2afbf5ff2d57a6b0a6b9b861ec3ed`.

**Result: 16 passed; 4 failed (two distinct native Gerber defects).** This is a test of the shipping Windows binary, not an inference from source, mock transport, or merely file existence. The four failures are intentional red regression cases. Rebuild the fork and run them on the next packaged binary before marking either bug fixed for users.

## Tests worth keeping

| Check | Measured result |
| --- | --- |
| Normal and Unicode-named export directories | All three requested Gerbers generated. The job manifest lists exactly their real basenames; X2 functions match front/back copper and profile. Millimetres, non-empty plotted geometry and M02 termination checked. Outline centerline closes, spans 35 × 22 mm. |
| Excellon default metric, inches, Y mirror | Four real drill hits in each file. Compared the entire nonvolatile command stream including units, tool diameter, coordinate commands and terminator with the pinned native golden for each mode. |
| Netlist, BOM and library references | Actual Eeschema XML matched pinned component references, values, assigned footprints, six named nets and seventeen pin memberships across nine components. All nine ungrouped BOM rows matched the independent XML golden; assigned native footprint files and symbol-library files exist in the package. |
| Three assembly variants | Decoded CSV contents including DNP exclusion, order and assembly-specific values matched the three native reference files: 56 default, 55 Variant 1, 55 Variant2 assembled references. |
| Repeated hierarchical sheet | Root and two instances of one child schematic made a three-page PDF (magic, page objects, xref offset, EOF checked) and three separately named parseable SVGs with actual vector paths. Poppler also independently read the manual PDF control as 3 A4 pages. |
| Error controls | Nonexistent schematic page → exit 2 with no PDF; missing schematic → exit 3 with no netlist; regular file occupying the entire drill export directory → exit 4, original bytes intact. |
| Project preservation | All 45 original fixture files stayed byte-identical. Native loading created a local settings sidecar (`.kicad_prl`) for each of three copied projects. This is **not** a filesystem-read-only operation; use disposable copies even for pure exports. No files in the source fixture trees changed. |

## Defect 1: missing job manifest declared successful

1. Copy `qa/data/cli/basic_test` to a disposable directory. Create subdirectory `out/basic_test-job.gbrjob/`. This prevents a *file* with that name from being created, without changing permissions or filling a disk.
2. Run `kicad-cli pcb export gerbers --no-protel-ext --layers F.Cu,B.Cu,Edge.Cuts -o out basic_test.kicad_pcb`.
3. Actual: exit **0**, three layers but no regular manifest file. Control with a fresh output directory produces a parseable manifest identifying all three files. The comparable block of an individual copper output was correctly reported nonzero (4).

At the tested revision, `pcbnew/exporters/gerber_jobfile_writer.cpp::WriteJSONJobFile` writes to a stream and returns true without checking its state. `pcbnew/pcbnew_jobs_handler.cpp::JobExportGerbers` also discards the result of `CreateJobFile` and adds the non-file to the list of outputs. Check stream open/write/close, propagate failure through the job, report the failed file, and add output only on success. If some layers were already written, a nonzero return must prevent automation accepting them as a complete job.

## Defect 2: invalid layers silently produce a partial bundle

Run the same command in a fresh directory per case, changing the layer flags:

| Explicit request | Actual on this build |
| --- | --- |
| `--layers F.Cu,NotALayer` | Exit 0, front copper only and a manifest |
| `--layers NotALayer` | Exit 0, no plots; only manifest with empty `FilesAttributes` |
| `--layers F.Cu,B.Cu --common-layers Edge.Cuts,NoSuchLayer` | Exit 0, two plots and a manifest |

The CLI printed “Invalid layer name” but never rejected the job. At the tested revision `PCBNEW_JOBS_HANDLER::convertLayerArg` reports unknown tokens, then returns the valid subset without a failure indicator. Explicit invalid tokens must abort before files are written; continue accepting documented wildcard groups and board-defined names. Reading a process exit alone would incorrectly treat all four negative cases in this report as safe to ship.

## Reproduction

From the fork's source checkout, where the vendored neutral QA files are present:

```powershell
& "<portable-package>\mcp-python\python.exe" Astra-Handoff/verify_windows_product_exports_v2.py --package "<portable-package>"
```

The standalone Python test needs only the standard library. It copies `qa/data/cli/basic_test`, `qa/data/cli/variants`, and `demos/complex_hierarchy` to a fresh temporary root, sets a separate native settings folder, invokes the specified package by absolute executable location, and returns nonzero if any acceptance check fails. `--results <new-file.json>` additionally saves the JSON without overwriting an existing file. [Measured output](WINDOWS-PRODUCT-EXPORTS-V2.json) · [Runnable harness](verify_windows_product_exports_v2.py).

Scope: native CLI manufacture/document exports and the packaged symbol/footprint files referenced by these fixtures. This does not test physical manufacturability, electrical behavior, arbitrary third-party libraries, GUI Undo, 3D model fit, or every possible export. It does not change the installed build, launch or interact with the editor, touch personal designs, or submit files to a manufacturer.
