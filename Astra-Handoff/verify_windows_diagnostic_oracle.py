# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare an unpacked trusted Windows ALAM CAD candidate's MCP projection to its own CLI.

Uses pinned public test designs, not a personal project. The JSON summary on stdout
contains no local paths. This is transport/projection equivalence, not an independent DRC engine.
"""
import argparse
import asyncio
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mcp import Client, StdioServerParameters

HERE = Path(__file__).resolve().parent
# (label, pinned fixture directory/stem, check modes, required triggered DRC rule if applicable)
CASES = (
    ("arc", "drc_arc_arc_edge_clearance/drc_arc_arc_edge_clearance", ("drc",), "copper_edge_clearance"),
    ("skew", "drc_skew/drc_skew", ("drc",), None),  # fixture name is not evidence of matched skew
    ("creepage", "creepage/creepage", ("drc", "erc", "parity"), "creepage"),
    ("chain", "drc_net_chain_tuning_profiles/test_drc_net_chain_tuning_profiles",
     ("drc", "erc", "parity"), "net_chain_tuning_profiles"),
    ("outline", "creepage/creepage_malformed_edge", ("drc",), "invalid_outline"),
)
ALLOWED = {".kicad_pro", ".kicad_pcb", ".kicad_sch", ".kicad_dru"}
BLANK = '''(kicad_pcb (version 20240108) (generator pcbnew) (general (thickness 1.6)) (paper "A4")
(layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
(setup (pad_to_mask_clearance 0))
(gr_rect (start 10 10) (end 30 30) (stroke (width 0.05) (type default)) (fill none) (layer "Edge.Cuts") (uuid 3ae01824-65a5-4fe2-93d8-97205344345d)))'''


def need(ok, message):
    if not ok:
        raise AssertionError(message)


def inventory(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


def prepare(corpus, source):
    projects, planned = {}, []
    for name, pair, modes, rule in (*CASES, ("clean", None, ("drc",), None)):
        dest = corpus / name
        dest.mkdir()
        if pair is None:
            stem = "blank"
            (dest / "blank.kicad_pcb").write_text(BLANK, encoding="ascii")
            (dest / "blank.kicad_pro").write_text("{}", encoding="ascii")
        else:
            ref = source / "qa/data/pcbnew" / pair
            stem = ref.name
            for p in sorted(ref.parent.glob(stem + ".*")):
                if p.stem == stem and p.suffix in ALLOWED and p.is_file():
                    shutil.copyfile(p, dest / p.name)
        files = sorted(p.name for p in dest.iterdir())
        need(stem + ".kicad_pro" in files and stem + ".kicad_pcb" in files, name + ": fixture missing")
        projects[name] = {"root": str(dest), "project_file": stem + ".kicad_pro", "files": files}
        planned.extend((name, mode, rule if mode == "drc" else None) for mode in modes)
    return projects, planned


def environment(directory, binary):
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PROGRAMFILES") if k in os.environ}
    for key, section in (("HOME", "home"), ("USERPROFILE", "home"), ("KICAD_CONFIG_HOME", "config"),
                         ("KICAD_DOCUMENTS_HOME", "docs"), ("KICAD_CACHE_HOME", "cache"),
                         ("LOCALAPPDATA", "appdata"), ("APPDATA", "appdata"),
                         ("TEMP", "temp"), ("TMP", "temp"), ("TMPDIR", "temp")):
        path = directory / section
        path.mkdir(parents=True, exist_ok=True)
        env[key] = str(path)
    env.update(PATH=str(binary.parent) + os.pathsep + os.defpath, LANG="C", LC_ALL="C", LANGUAGE="en")
    return env


def native_oracle(project, check, binary, work, env):
    target = work / "design"
    shutil.copytree(project["root"], target)
    report = work / "report.json"
    kind = "sch" if check == "erc" else "pcb"
    entry = Path(project["project_file"]).with_suffix(".kicad_" + kind)
    cmd = [str(binary), kind, "erc" if kind == "sch" else "drc", "--format", "json", "--units", "mm",
           "--severity-error", "--severity-warning", "--exit-code-violations", "--output", str(report)]
    if check == "parity":
        cmd.append("--schematic-parity")
    cmd.append(str(target / entry))
    proc = subprocess.run(cmd, cwd=work, env=env, capture_output=True, timeout=60, check=False,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    need(proc.returncode in (0, 5) and report.is_file(), f"Direct native check failed: {proc.returncode}")
    raw = json.loads(report.read_bytes())
    if check == "erc":
        rows = [("erc", v) for sheet in raw["sheets"] for v in sheet["violations"]]
    else:
        rows = [(name, v) for key, name in (("violations", "drc"), ("unconnected_items", "unconnected"),
                 ("schematic_parity", "schematic_parity")) for v in raw[key]]
    return proc.returncode, rows, raw


async def compare(release, source, work):
    binary = release / "bin/kicad-cli.exe"
    server = release / "alam-cad/mcp_stdio/server.py"
    need(binary.is_file() and server.is_file(), "Supply the unpacked Windows release root.")
    expected = json.loads((HERE / "WINDOWS-DIAGNOSTIC-ORACLE.json").read_bytes())
    revisions = {row["project"]: row["revision"] for row in expected["reports"]}
    corpus = work / "cases"
    corpus.mkdir()
    snapshots, planned = prepare(corpus, source)
    before = inventory(corpus)
    manifest = work / "enrolled.json"
    manifest.write_text(json.dumps({"kicad_cli": str(binary), "snapshots": snapshots}), encoding="utf8")
    penv = environment(work / "server-env", binary)
    params = StdioServerParameters(command=sys.executable, args=["-I", "-B", str(server), "--settings", str(manifest)],
                                   env=penv, cwd=str(work))
    results = []
    async with Client(params) as client:
        for name, mode, rule in planned:
            label = name + "/" + mode
            rd = work / (name + "-" + mode)
            rd.mkdir()
            code, rows, raw = await asyncio.to_thread(native_oracle, snapshots[name], mode, binary, rd,
                                                       environment(rd / "env", binary))
            call = await client.call_tool("alam_cad_run_check", {"project_id": name, "check": mode})
            need(not call.is_error, label + " failed via MCP.")
            msg = call.structured_content
            need(msg["ok"] and msg["source_kind"] == "saved_snapshot" and json.loads(call.content[0].text) == msg,
                 label + ": inconsistent MCP message.")
            result = msg["result"]
            need(result["check"] == mode and result["project_id"] == name and
                 result["snapshot_sha256"] == revisions[name], label + ": fixture identity changed.")
            # All ten fixtures fit the report cap. Never compare a truncated report as if it were complete.
            got = Counter((v["category"], v["rule"], v["severity"]) for v in result["findings"])
            want = Counter((category, v["type"], v["severity"]) for category, v in rows)
            need(len(rows) <= 100 and got == want, label + ": partial or different findings.")
            need(result["kicad_version"] == raw["kicad_version"] and result["total_findings"] == len(rows) and
                 result["native_exit"] == code and code == (5 if rows else 0) and
                 result["outcome"] == ("violations" if rows else "clean"), label + ": wrong completion state.")
            coverage = result["coverage"]
            need(sorted(coverage["included_severities"]) == sorted(raw["included_severities"]) and
                 coverage["coordinate_units"] == raw["coordinate_units"] == "mm" and
                 coverage["zones"] == (None if mode == "erc" else "saved_unmodified"), label + ": coverage drift.")
            if raw.get("ignored_checks") is not None:
                ignored = [v["key"] for v in raw["ignored_checks"]]
                need(coverage["ignored_rule_count"] == len(ignored) and coverage["ignored_rule_ids"] == ignored[:128],
                     label + ": ignored rules omitted.")
            need(result["parity_verified"] is (True if mode == "parity" else None), label + ": parity not confirmed.")
            names = sorted({k[1] for k in want})
            need(rule is None or rule in names, label + ": expected targeted DRC rule missing.")
            need(name != "clean" or not rows, "Blank outlined board should be clean.")
            results.append(dict(project=name, check=mode, version=result["kicad_version"],
                                revision=revisions[name], native_exit=code, outcome=result["outcome"],
                                total=len(rows), projected=len(result["findings"]), rules=names,
                                categories=dict(Counter(category for category, _ in rows))))
        for mode in ("erc", "parity"):
            call = await client.call_tool("alam_cad_run_check", {"project_id": "clean", "check": mode})
            need(call.is_error and call.structured_content["error"]["code"] == "missing_input" and
                 "result" not in call.structured_content, mode + ": should reject a missing schematic.")
    need(before == inventory(corpus), "Fixture files changed.")
    return {"reports": results, "all_rules": sorted({r for row in results for r in row["rules"]}),
            "missing_inputs_denied": 2, "fixture_bytes_unchanged": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", required=True, type=Path, help="Unpacked trusted ALAM CAD Windows candidate")
    parser.add_argument("--source", default=HERE.parent, type=Path, help="KiCad checkout with pinned upstream QA fixtures")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="alam-release-oracle-") as temp:
        result = asyncio.run(asyncio.wait_for(compare(args.release.resolve(), args.source.resolve(), Path(temp)),
                                              timeout=300))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
