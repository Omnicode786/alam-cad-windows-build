#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Install the same pinned symbols, footprints, and templates as the Windows candidate, into a private staged native build."""
import argparse
import filecmp
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

LIBRARIES = {
    "kicad-symbols": "63659d9742145fe38f5a04081971d3ca3944c313",
    "kicad-footprints": "eccfd9e53926f0d28096f0b80a9e49ecb21f19f5",
    "kicad-templates": "3ed4538b0f965d821df63a5fffc4441e723cfe7f",
}
TABLES = (
    ("sym-lib-table", "SYMBOL_DIR", "symbols", "Device.kicad_sym", 223),
    ("fp-lib-table", "FOOTPRINT_DIR", "footprints", "Resistor_SMD.pretty", 155),
)


def child(*args):
    subprocess.run([str(a) for a in args], check=True)


def check_tables(prefix, rebase=False):
    data = prefix / "share/kicad"
    counts = {}
    for filename, var, kind, representative, expected in TABLES:
        table = data / "template" / filename
        text = table.read_text(encoding="utf-8")
        old, new = ("${KICAD%d_%s}/" % (v, var) for v in (10, 11))
        if rebase:
            if old not in text:
                raise ValueError("Unexpected upstream table: " + filename)
            text = text.replace(old, new)
            table.write_text(text, encoding="utf-8", newline="\n")
        uris = re.findall(r'\(uri\s+"([^"]+)"\)', text)
        if len(uris) != expected or new + representative not in uris:
            raise ValueError("Incomplete pinned library table: " + filename)
        for uri in uris:
            if not uri.startswith(new):
                raise ValueError("Unresolved default URI: " + uri)
            leaf = uri[len(new):]
            if not leaf or any(s in leaf for s in ("/", "\\", ":", "..")):
                raise ValueError("Invalid library member: " + leaf)
            path = data / kind / leaf
            if path.is_symlink() or not (path.is_file() if kind == "symbols" else path.is_dir()):
                raise ValueError("Missing standard library: " + leaf)
        counts[filename] = len(uris)
    print("Validated defaults:", counts, flush=True)
    return counts


def merge_no_clobber(src, dst):
    """Pre-screen the entire merge; existing unequal files or links are a hard stop."""
    dirs, files = [], []
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src)
        dest = dst / rel
        if path.is_symlink() or dest.is_symlink():
            raise ValueError("Refusing linked source/destination: " + str(rel))
        if path.is_dir():
            if dest.exists() and not dest.is_dir():
                raise ValueError("Non-directory collision: " + str(rel))
            dirs.append(dest)
        elif path.is_file():
            if dest.exists():
                if not dest.is_file() or not filecmp.cmp(path, dest, shallow=False):
                    raise ValueError("Refusing to overwrite: " + str(dest))
            else:
                files.append((path, dest))
        else:
            raise ValueError("Unexpected filesystem member: " + str(rel))
    for d in dirs:
        d.mkdir(exist_ok=True)
    for source, dest in files:
        with source.open("rb") as f, dest.open("xb") as out:
            shutil.copyfileobj(f, out)
    return len(files)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output_root", type=Path, help="same existing absolute output root used by configure.sh")
    p.add_argument("--verify-only", action="store_true", help="validate an existing installation; no downloads or writes")
    args = p.parse_args()
    root = args.output_root
    if not sys.platform.startswith("linux") or not root.is_absolute() or root.resolve() != root or root in (Path("/"), Path.home()) or not root.is_dir():
        p.error("Use the dedicated existing Linux build output root, not HOME, /, or a symlink")
    stage = root / "stage"
    if stage.is_symlink() or not (stage / "bin/kicad").is_file() or not (stage / "bin/kicad-cli").is_file():
        p.error("Expected the full staged native build under this root")
    if args.verify_only:
        check_tables(stage)
        return
    # No installed system prefix, user library table, source checkout or personal project is altered.
    # Reserve room for temporary official Git checkouts, generated libraries and the staged data.
    if shutil.disk_usage(root).free < 4 * 1024**3:
        p.error("Need at least 4 GiB free in the private build workspace before staging library data")
    with tempfile.TemporaryDirectory(prefix="alam-stock-libraries-", dir=root) as tmp:
        work = Path(tmp)
        dist = work / "dist"
        for name, rev in LIBRARIES.items():
            repo, b = work / name, work / ("build-" + name)
            child("git", "init", "-q", repo)
            child("git", "-C", repo, "fetch", "-q", "--no-tags", "--depth=1", "https://gitlab.com/kicad/libraries/"+name+".git", rev)
            child("git", "-C", repo, "checkout", "-q", "--detach", "FETCH_HEAD")
            if subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip() != rev:
                raise ValueError("Wrong official revision: " + name)
            opts = ["-DKICAD_PACK_SYM_LIBRARIES=ON"] if name == "kicad-symbols" else []
            child("cmake", "-S", repo, "-B", b, "-G", "Ninja", "-DCMAKE_INSTALL_PREFIX="+str(dist), *opts)
            child("cmake", "--build", b, "--parallel", "2")
            child("cmake", "--install", b)
            licenses = [q for q in repo.iterdir() if q.is_file() and (q.name.startswith("LICENSE") or q.name.startswith("COPYING"))]
            if not licenses:
                raise ValueError("Missing upstream library license: " + name)
            ldir = dist / "share/doc/alam-cad/libraries" / name
            ldir.mkdir(parents=True, exist_ok=True)
            for q in licenses:
                shutil.copy2(q, ldir / q.name)
        check_tables(dist, rebase=True)
        count = merge_no_clobber(dist, stage)
        check_tables(stage)
        print("Staged new files:", count, "(identical pre-existing files preserved). Optional full 3D models not included.")


if __name__ == "__main__":
    main()
