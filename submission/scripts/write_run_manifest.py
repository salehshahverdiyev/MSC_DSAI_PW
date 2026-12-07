"""Capture the exact sources of a completed new T10 run from the repo root."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    root = parser.parse_args().run_dir
    meta = json.loads((root / "matrix/metadata.json").read_text(encoding="utf-8"))
    if (root / "matrix.exit.txt").read_text(encoding="utf-8-sig").strip() != "0":
        raise SystemExit("The benchmark did not record a successful exit")
    snapshot = root / "source-snapshot"
    if (root / "source-manifest.json").exists() or snapshot.exists():
        raise SystemExit("This run already has a source snapshot or manifest")
    paths = {Path(path): value for path, value in meta["source_sha256"].items()}
    datasets = {row["path"]: row["sha256"] for row in meta["datasets"].values()}
    if any(sha(path) != checksum for path, checksum in paths.items()):
        raise SystemExit("The benchmark source has changed since the run")
    if any(sha(Path(path)) != checksum for path, checksum in datasets.items()):
        raise SystemExit("A dataset has changed since the run")
    for path in paths:
        target = snapshot / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    manifest = {
        "head": meta["git_commit"], "status": meta["git_status"],
        "files": {path.as_posix(): value for path, value in paths.items()},
        "datasets": datasets, "free_bytes_at_snapshot": shutil.disk_usage(root).free,
    }
    with (root / "source-manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2)
    print(f"Recorded {len(paths)} measurement modules and {len(datasets)} datasets")


if __name__ == "__main__":
    main()
