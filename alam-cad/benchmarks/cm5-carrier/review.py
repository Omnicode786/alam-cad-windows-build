# SPDX-License-Identifier: GPL-3.0-or-later
"""Supplementary human-readable native artwork from a previously verified ECO only."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from run import STEM, enroll_libraries, isolate, need, sha


def main(cli, out, share):
    out, cli = out.resolve(), cli.resolve()
    data = json.loads((out/"result.json").read_text("utf8"))
    need(data.get("pass") and data.get("cli_sha256") == sha(cli), "Requires verified benchmark and identical native CLI")
    target = out/"review-exports"
    schematic, pcb = [out/"eco"/(STEM+"."+s) for s in ("kicad_sch","kicad_pcb")]
    pdf, svg = target/"schematic.pdf", target/"top-copper-silkscreen.svg"
    need(not pdf.exists() and not svg.exists(), "Review artwork already exists; do not overwrite it")
    with tempfile.TemporaryDirectory(prefix="alam-cm5-plots-") as tmp:
        scratch = Path(tmp)
        env = isolate(scratch, cli)
        enroll_libraries(cli, env, data["cli_version"], share)
        for argv in [
            ["sch", "export", "pdf", "--exclude-pdf-metadata", "-o", pdf, schematic],
            ["pcb", "export", "svg", "--mode-single", "--fit-page-to-board", "--exclude-drawing-sheet",
             "--layers", "F.Cu,F.Silkscreen,Edge.Cuts", "-o", svg, pcb]]:
            subprocess.run([str(cli)]+list(map(str, argv)), check=True, cwd=scratch, env=env,
                           stdout=subprocess.DEVNULL, timeout=180)
    need(pdf.read_bytes().startswith(b"%PDF-") and b"%%EOF" in pdf.read_bytes()[-64:], "Incomplete schematic PDF")
    root = ET.parse(svg).getroot()
    need(root.tag.endswith("}svg") and sum(1 for x in root.iter() if x.tag.endswith("}path"))>100, "Insufficient PCB artwork")
    print(f"Verified native PDF ({pdf.stat().st_size} bytes) and SVG ({svg.stat().st_size} bytes).")


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cli",required=True,type=Path)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--share",type=Path)
    args = p.parse_args()
    main(args.cli,args.out,args.share)
