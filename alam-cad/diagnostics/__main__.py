"""Operator CLI: python -B alam-cad/diagnostics --settings FILE PROJECT CHECK."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from adapter import Check, DiagnosticError, Diagnostics, Outcome, Snapshot


def _settings(path: Path) -> tuple[Path, dict[str, Snapshot]]:
    try:
        with path.open("rb") as f:
            content = f.read(65537)
        if len(content) > 65536:
            raise ValueError
        data = json.loads(content)
        if not isinstance(data, dict) or set(data) != {"kicad_cli", "snapshots"}:
            raise ValueError
        if not isinstance(data["kicad_cli"], str) or not isinstance(data["snapshots"], dict):
            raise ValueError
        snapshots = {}
        for key, item in data["snapshots"].items():
            if (
                not isinstance(item, dict) or set(item) != {"root", "project_file", "files"}
                or not all(isinstance(item[k], str) for k in ("root", "project_file"))
                or not isinstance(item["files"], list)
                or not all(isinstance(name, str) for name in item["files"])
            ):
                raise ValueError
            snapshots[key] = Snapshot(Path(item["root"]), item["project_file"], tuple(item["files"]))
        return Path(data["kicad_cli"]), snapshots
    except (OSError, ValueError, RecursionError):
        raise DiagnosticError("invalid_setup", "Provide a valid local operator settings file.") from None


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only checks on approved local KiCad snapshots.")
    parser.add_argument("--settings", required=True, type=Path,
                        help="Trusted local operator settings (not a tool input).")
    parser.add_argument("project", help="An approved snapshot ID.")
    parser.add_argument("check", choices=[check.value for check in Check])
    args = parser.parse_args()
    try:
        binary, projects = _settings(args.settings)
        result = Diagnostics(binary, projects).run(args.project, Check(args.check))
    except DiagnosticError as error:
        print(json.dumps({"error": error.code, "message": str(error),
                          "native_exit": error.native_exit}))
        return 2
    except OSError:
        print(json.dumps({"error": "workspace_failure",
                          "message": "The diagnostic scratch workspace was unavailable."}))
        return 2
    print(json.dumps(asdict(result)))
    return {
        Outcome.CLEAN: 0, Outcome.VIOLATIONS: 5, Outcome.PARITY_UNVERIFIED: 3,
    }[result.outcome]


if __name__ == "__main__":
    raise SystemExit(main())
