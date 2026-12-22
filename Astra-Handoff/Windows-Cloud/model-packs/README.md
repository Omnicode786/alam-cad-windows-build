# Selective official 3D model packs

These packs preserve KiCad's original model geometry, orientation, notice bytes and relative library filenames. No guessed substitutions, system setup or complete library clone. The installer accepts only catalogued names, downloads from fixed commits in the [official model repository](https://gitlab.com/kicad/libraries/kicad-packages3D), checks exact sizes, Git blob IDs and SHA-256, and refuses an existing output directory. File headers verify format, not mechanical accuracy. Original upstream LICENSE.md accompanies the data; the KiCad library design exception does not remove the license/attribution obligations on redistributed model collections. Retain original notices inside the model bytes. There is no automatic internet access through MCP.

| Pack | Use | Download (including official 2,101-byte license) |
| --- | --- | ---: |
| four-layer + reference | Five exact modern STEP geometries plus the reference fixture's 3 declared VRML models and exact-basename, explicitly labelled STEP companions for native `--subst-models` | 1,740,406 bytes |
| cm5 (separate directory) | 27 files selected for the pinned CM5 Minima board; not the entire Library and not all CM5 parts | 1,542,482 bytes |

**User workflow.** From this folder, use Python 3.12 (the Windows package includes `mcp-python/python.exe`). List first; choose a NEW directory inside an existing normal directory:

```powershell
python -I -B provision.py list --pack four-layer
python -I -B provision.py install --pack reference --pack four-layer --root D:/ALAM-models
python -I -B provision.py verify --pack reference --pack four-layer --root D:/ALAM-models
# CM5 uses different library revisions. Do not merge or overwrite the two roots.
python -I -B provision.py install --pack cm5 --root D:/ALAM-CM5-models
$env:KICAD11_3DMODEL_DIR = 'D:/ALAM-CM5-models'
# Start a NEW PCB Editor/CLI process from this shell; existing windows retain their previous environment.
& '<release>/bin/kicad-cli.exe' pcb export glb --subst-models -o 'CM5-review.glb' '<copied-board>.kicad_pcb'
```

You may also use the `four-layer` or `reference` selection independently. `verify` is offline. For Linux substitute `export KICAD11_3DMODEL_DIR=/path/to/root` and `kicad-cli`. CI for v2 stages both common packs into its own `share/kicad/3dmodels`; CM5 is optional. No persistent environment setting, registry or original board is changed. Portable Windows File Explorer thumbnails may prompt independently: they are not the in-app board 3D viewer or these model files.

**Provenance.** See [official-models.json](official-models.json) for the pinned models, exact-byte digests and pin/pad inventory of the installed footprint library snapshot. The four-layer board agent specified DIP-16, 2x8/2x5 vertical 2.54 mm headers and two 0805 passives. The five installed footprint files match the named upstream blobs and declare the corresponding STEP files. DIP and headers expose respectively 16, 16 and 10 numbered pads; passives have 2. This **does not** prove symbol-to-pad mapping, pin 1 orientation of a physical part or vendor dimensions. Verify those against the manufacturer documentation separately.

**CM5 coverage.** [official-cm5.json](official-cm5.json) records exact paths, pinned public revisions, and one unresolved legacy JST WRL. Where the later commit removed a WRL, we use the original file at its original path from the pinned older official release, not guessed substitute geometry. A separate same-basename official STEP companion is explicitly marked for native STEP/GLB substitution. The unchanged board has 112 footprints: 40 have no model declaration (including graphics/testpoints); the other 72 account for 77 declarations (2 hidden). Of 53 official declaration instances, 52 exact model files resolve (14/15 unique original filenames); 10 project-local declarations point to six existing assets. Nine third-party-variable declarations and five foreign-absolute-path declarations are unresolved; we neither access those outside paths nor substitute vendor models. One designator can have multiple model declarations.

**Native acceptance.** On the installed v1 Windows fork, a fresh, isolated reference export using the selected data contained U1, C1 and R1â€“R3 as named parts in both STEP and GLB, without missing warnings. An independent five-distinct-geometry loader fixture (not the finished board) passed with the real DIP, both headers and both passives. The exact CM5 native GLB held meshes on 58 of 72 distinct component designators, 62 meshes, 125 total nodes, 4,539,028 bytes; one successful designator can have several declarations. This is visual/MCAD evidence, not a completeness or fabrication certificate. [verify_cm5.py](verify_cm5.py) accepts only the pinned stock board, copies its declared local dependencies into new scratch and checks reachable GLB mesh nodes. It does not alter the original.
```
python -I -B test_provision.py
python -I -B verify_cm5.py --source <checkout>/demos/cm5_minima --cli <release>/bin/kicad-cli.exe --root <CM5-model-root> --out <NEW-scratch-dir>
```
