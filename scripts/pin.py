"""Freeze trusted local rule files before the first request. No model input."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
ROUND8 = "b495b4dc3b59cc84c6394a14cfb2ea89b15ebbc0"
FILES = ("scripts/packet.py", "scripts/plan.py", "scripts/screen.py",
         "scripts/portrait.py", "scripts/grid.mjs", "scripts/proof.mjs",
         "scripts/series.py", "references/poses.md", "package.json", "package-lock.json")


def freeze(destination, historical=False):
    snapshot = {}
    for file in FILES + (() if historical else ("scripts/uploads.mjs", "scripts/continuity.py", "scripts/binding_view.py")):
        if historical:
            data = subprocess.check_output(["git", "show", f"{ROUND8}:{file}"], cwd=ROOT)
            # The historical series digest covered working-tree bytes before Git normalization.
            if file in ("scripts/packet.py", "scripts/plan.py", "references/poses.md"):
                data = data.rstrip(b"\r\n") + b"\r\n"
        else:
            data = (ROOT / file).read_bytes()
        snapshot[file] = data
    destination.mkdir(parents=True, exist_ok=False)
    for file, data in snapshot.items():
        path = destination / file
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
    manifest = {"revision": ROUND8 if historical else "rules-v3",
                "files": {k: hashlib.sha256(v).hexdigest() for k, v in snapshot.items()}}
    (destination / "runtime.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--round8", action="store_true", help="Only for historical order verification")
    args = parser.parse_args()
    freeze(args.destination, args.round8)
