# Windows 3D: verified behavior and limits

**Tested artifact:** ALAM CAD Windows x64 build 50994183715, using its own `bin/kicad-cli.exe`. It reports commit `e2f767c7c01ece07be7eb33cb61f22aa1042bf2a`; executable SHA-256 `6b90567c8fff38cb478b3d25da12799e18c2afbf5ff2d57a6b0a6b9b861ec3ed`. Tests used disposable copies of upstream fixtures and isolated settings. This is a native CLI test; it does not establish interactive viewer performance, GUI Undo, electrical accuracy or completeness of every board assembly.

| Check | Result |
| --- | --- |
| Raytraced PCB | The installed CLI produced a valid, nonblank RGBA PNG (signature `89504e470d0a1a0a`). In the same view with three R1206 bodies at R1/R2/R3, STEP changed 2,426 pixels and VRML changed 2,542 versus unavailable models (largest RGB channel difference >20). |
| STEP assembly | With pads/tracks enabled: 438,461 bytes, `ISO-10303-21;` through `END-ISO-10303-21;`, 32 solid BREP definitions and three named resistor instances. Without resistor models: 393,868 bytes, 31 solids and none of those instances. Reusing one solid at multiple placements is expected. |
| Binary glTF | With those bodies: 307,460 bytes, `glTF` v2, valid declared length and JSON chunk, seven meshes, 11 nodes including R1/R2/R3. Without them: 281,852 bytes, four meshes, five nodes, no resistor nodes. |
| Missing assets | Exports returned **0** even when models were missing. The control warned for U1, R1, R2, R3 and C1; after supplying the three resistors only U1 and C1 warned. Parse the log and verify expected components in the assembly. A successful exit alone is not a complete model. |
| Raster dimensions | Asking for 640×480 gave **616×448** with either transparent or opaque background; an opaque 1024×768 request gave **1008×760**. This is not transparent-pixel autocropping. The CLI writes the ray tracer's packet-aligned buffer size, not necessarily the requested size. Inspect PNG IHDR and pad a copy if exact dimensions are required; do not stretch geometry silently. |

**What is installed:** The package includes IDF, OpenCASCADE and VRML import plugins (`bin/plugins/3d/`) and 40 model files in `share/kicad/demos/`. It does **not** include the optional full `share/kicad/3dmodels/` collection. For example, the shipped `Resistor_SMD.pretty/R_0603_1608Metric.kicad_mod` points to a versioned stock STEP path rather than embedding the model. A project-relative STEP file works without downloading that collection. In the sampled raytrace, `${KIPRJMOD}` worked with a matching sibling project; a bare board without that project did not render the same bodies. Plain relative or absolute model paths worked on the bare board. Test the actual project layout you will distribute.

## Repeat the check on an isolated fixture

Set `ALAM_SOURCE` to the root of the source checkout, and `ALAM_PACKAGE` to the extracted Windows release directory. Run the following with Python 3 on Windows; no extra Python packages are needed. It creates a new temporary folder with the outputs/logs, writes no project or application files, and checks GLB membership rather than relying on the return code.

```python
import gzip, json, os, struct, subprocess, tempfile
from pathlib import Path

src = Path(os.environ["ALAM_SOURCE"]).resolve()
cli = Path(os.environ["ALAM_PACKAGE"]).resolve() / "bin/kicad-cli.exe"
out = Path(tempfile.mkdtemp(prefix="alam-3d-verify-"))
env = os.environ.copy()
for key in ("HOME", "APPDATA", "LOCALAPPDATA", "KICAD_CONFIG_HOME", "KICAD_CACHE_HOME",
            "KICAD_DOCUMENTS_HOME", "TEMP", "TMP", "XDG_CONFIG_HOME"):
    dest = out / key.lower()
    dest.mkdir()
    env[key] = str(dest)
fixtures = src / "qa/data/cli/basic_test"
board = (fixtures / "basic_test.kicad_pcb").read_bytes()
project = (fixtures / "basic_test.kicad_pro").read_bytes()
model = src / "qa/data/pcbnew/step_embedded_alternates/R_1206_3216Metric.step.gz"
(out / "resistor.step").write_bytes(gzip.decompress(model.read_bytes()))
old = b"${KICAD6_3DMODEL_DIR}/Resistor_SMD.3dshapes/R_1206_3216Metric.wrl"
assert board.count(old) == 3

def run(tag, *args):
    r = subprocess.run([str(cli), *args], cwd=out, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    (out / (tag + ".log")).write_bytes(r.stdout)
    r.check_returncode()

for tag, ref in (("control", b"missing-test-model.step"), ("parts", b"${KIPRJMOD}/resistor.step")):
    pcb = tag + ".kicad_pcb"
    (out / pcb).write_bytes(board.replace(old, ref))
    (out / (tag + ".kicad_pro")).write_bytes(project)
    run(tag + "-png", "pcb", "render", "--width", "640", "--height", "480", "--rotate",
        "35,0,35", "--background", "transparent", "-o", tag + ".png", pcb)
    for fmt in ("step", "glb"):
        run(tag + "-" + fmt, "pcb", "export", fmt, "--include-pads", "--include-tracks",
            "-o", tag + "." + fmt, pcb)
    png = (out / (tag + ".png")).read_bytes()
    assert png[:8].hex() == "89504e470d0a1a0a"
    step = (out / (tag + ".step")).read_bytes()
    assert step.startswith(b"ISO-10303-21;") and b"END-ISO-10303-21;" in step[-128:]
    glb = (out / (tag + ".glb")).read_bytes()
    magic, ver, size, n, kind = struct.unpack_from("<4sIII4s", glb)
    assert (magic, ver, size, kind) == (b"glTF", 2, len(glb), b"JSON")
    scene = json.loads(glb[20:20+n])
    refs = {v.get("name") for v in scene["nodes"]} & {"R1", "R2", "R3"}
    assert refs == ({"R1", "R2", "R3"} if tag == "parts" else set()), refs
    print(tag, "PNG dimensions", struct.unpack(">II", png[16:24]), "GLB meshes", len(scene["meshes"]))
print("Inspect output and missing-model warnings in:", out)
```

**Code navigation** (line references at upstream `1f667ac525d6b29f66e28f75daefec7ee619c571`): [CLI render options](../kicad/cli/command_pcb_render.cpp); [CLI 3D export options](../kicad/cli/command_pcb_export_3d.cpp); [PCB render job](../pcbnew/pcbnew_jobs_handler.cpp) (`JobExportRender`, lines 1259–1527); [tile dimensions](../3d-viewer/3d_rendering/raytracing/render_3d_raytrace_base.cpp) (`initializeBlockPositions`, lines 1659–1702); [mechanical assembly](../pcbnew/exporters/step/exporter_step.cpp); [STEP model writer](../pcbnew/exporters/step/step_pcb_model.cpp); [GLB helpers](../pcbnew/exporters/step/glb_utils.cpp).
