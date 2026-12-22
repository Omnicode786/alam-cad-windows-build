# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in independent native file round-trip on one pinned QA board. Not GUI Undo or IPC."""
import difflib
import hashlib
import os
from pathlib import Path
import sys
import tempfile

PIN = "5db4b0bba54553591de636e83b3da3141868cd1e2e5fd327b6cbdb7eb5804b3a"
ID = "4c71c61d-87af-4aac-a9e4-107a5f2585e7"
ORIGIN = (207000000, 140000000)
DEST = (209000000, 140000000)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def probe(fixture):
    original = fixture.read_bytes()
    require(hashlib.sha256(original.replace(b"\r\n", b"\n")).hexdigest() == PIN,
            "refusing anything except the pinned public LPF fixture")
    with tempfile.TemporaryDirectory(prefix="alam-detached-board-") as directory:
        work = Path(directory)
        for key, name in (("HOME", "home"), ("XDG_CONFIG_HOME", "config"),
                          ("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data"),
                          ("KICAD_CONFIG_HOME", "kicad-config")):
            path = work / name
            path.mkdir()
            os.environ[key] = str(path)
        try:
            import pcbnew
        except ImportError:
            print("SKIP: this independent comparison requires KiCad's legacy native Python bindings")
            return 77

        def label(board):
            matches = [obj for obj in board.GetDrawings()
                       if obj.m_Uuid.AsString() == ID]
            require(len(matches) == 1, "text ID is missing or ambiguous")
            obj = matches[0]
            require(isinstance(obj, pcbnew.PCB_TEXT) and obj.GetLayer() == pcbnew.F_SilkS
                    and obj.GetText() == "AWESOME LPF" and not obj.IsLocked(),
                    "the fixture target is not the expected top-level silkscreen text")
            return obj

        def position(obj):
            p = obj.GetPosition()
            return (p.x, p.y)

        def save(board, name):
            path = work / (name + ".kicad_pcb")
            require(pcbnew.SaveBoard(str(path), board), "native save failed")
            return path

        src = work / "input.kicad_pcb"
        src.write_bytes(original)
        board = pcbnew.LoadBoard(str(src))
        obj = label(board)
        require(position(obj) == ORIGIN, "source position mismatch")
        baseline = save(board, "canonical-before").read_bytes()
        obj.SetPosition(pcbnew.VECTOR2I(*DEST))
        require(position(obj) == DEST, "in-memory readback mismatch")
        changed = save(board, "candidate")
        reloaded = pcbnew.LoadBoard(str(changed))
        require(position(label(reloaded)) == DEST, "saved candidate failed native readback")

        # Compare two native serializations of the SAME object model, not modern vs. historical format.
        diff = difflib.ndiff(baseline.decode().splitlines(), changed.read_text().splitlines())
        edits = [(line[:1], line[2:].strip()) for line in diff if line.startswith(("- ", "+ "))]
        require(edits in ([("-", "(at 207 140 0)"), ("+", "(at 209 140 0)")],
                          [("-", "(at 207 140)"), ("+", "(at 209 140)")]),
                "native save changed fields outside the approved coordinate: " + repr(edits[:5]))
        # Explicitly restore the detached model; this is not the editor's Undo stack.
        obj.SetPosition(pcbnew.VECTOR2I(*ORIGIN))
        restored = save(board, "canonical-restored")
        require(restored.read_bytes() == baseline, "restored serialized model differs from baseline")
        require(position(label(pcbnew.LoadBoard(str(restored)))) == ORIGIN, "restore readback failed")
        require(src.read_bytes() == original and fixture.read_bytes() == original,
                "source fixture changed")
        print("PASS: KiCad", pcbnew.GetBuildVersion(),
              "native load, text move, single-coordinate serialized diff, saved-copy reopen,"
              " byte-identical restore and untouched input; no editor Undo or IPC tested.")
        return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -I -B probe_stock_board.py <pinned basic_test.kicad_pcb>")
    raise SystemExit(probe(Path(sys.argv[1])))
