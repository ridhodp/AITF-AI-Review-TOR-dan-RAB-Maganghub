#!/usr/bin/env python3
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_manifest(root: Path, excluded_roots: set[str]) -> dict:
    root = root.resolve()
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if relative.parts and relative.parts[0] in excluded_roots:
            continue
        size = path.stat().st_size
        files.append({"path": relative.as_posix(), "size": size, "sha256": _sha256(path)})
    return {"root": str(root), "file_count": len(files), "total_bytes": sum(x["size"] for x in files), "files": files}


def compare_manifests(before: dict, after: dict) -> dict:
    def content(manifest):
        return Counter((x["sha256"], x["size"]) for x in manifest["files"])
    left, right = content(before), content(after)
    missing = [{"sha256": h, "size": size, "count": count} for (h, size), count in sorted((left - right).items())]
    added = [{"sha256": h, "size": size, "count": count} for (h, size), count in sorted((right - left).items())]
    return {"content_preserved": not missing and not added, "missing": missing, "added": added}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--exclude-root", action="append", default=[])
    args = parser.parse_args()
    manifest = build_manifest(args.root, set(args.exclude_root))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("file_count", "total_bytes")}))


if __name__ == "__main__":
    main()
