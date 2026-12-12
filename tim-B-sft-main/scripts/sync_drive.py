#!/usr/bin/env python3
"""Unduh folder Drive publik ke folder lokal, dengan manifest dan batas ukuran total.

    python3 scripts/sync_drive.py --output 01-source-data/drive-sync --max-mb 800
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import time
import urllib.request
from pathlib import Path

FOLDERS = {
    "checklist-panduan": "1tDiBpK7xudVy0Mystqb2TKvyhldFsHYJ",
    "tor-masking-12-oktober-2026": "1UbYadOYoRg6Ed-LCHCozhY_Pan8uIEWb",
    "tor-masking-14-oktober-2026": "1Nb4V7aRDtcQEE4a9JEljTaICLZXAnVU6",
    "tor-masking-23-oktober-2026": "1yfyS9gStyGXsVRbXMsg-FPHcpPEAw_Cb",
    "pasangan-tor-rab": "1ArgJC-oOXSl3oCXRS7JNyhmbc7dFT7y1",
}
ENTRY = re.compile(r'id="entry-([\w-]+)".*?href="([^"]+)".*?flip-entry-title">(.*?)</div>', re.DOTALL)


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "aitf-drive-sync"})
    return urllib.request.urlopen(request, timeout=120)


def list_folder(folder_id, prefix):
    page = get(f"https://drive.google.com/embeddedfolderview?id={folder_id}").read().decode("utf-8", "replace")
    for entry_id, href, title in ENTRY.findall(page):
        name = html.unescape(title).strip().replace("/", "_")
        if "/folders/" in href:
            yield from list_folder(entry_id, prefix / name)
        else:
            yield entry_id, prefix / name


def download(file_id, path):
    temporary = path.with_name(path.name + ".part")
    url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
    with get(url) as response, temporary.open("wb") as sink:
        shutil.copyfileobj(response, sink)
    with temporary.open("rb") as source:
        head = source.read(64).lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")):
        temporary.unlink()
        raise ValueError("Drive mengembalikan halaman HTML, bukan file")
    temporary.replace(path)
    return path.stat().st_size


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-mb", type=int, default=800)
    args = parser.parse_args()
    root = Path(args.output)
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {"files": {}}
    total = sum(item.get("bytes", 0) for item in manifest["files"].values())
    failed = 0
    for label, folder_id in FOLDERS.items():
        for file_id, relative in list_folder(folder_id, Path(label)):
            path = root / relative
            if file_id in manifest["files"] and path.exists():
                continue
            if total > args.max_mb * 2**20:
                raise SystemExit(f"Berhenti: melewati batas {args.max_mb} MB")
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                size = download(file_id, path)
                total += size
                manifest["files"][file_id] = {"path": str(relative), "bytes": size}
            except Exception as exc:
                failed += 1
                manifest["files"].pop(file_id, None)
                print("GAGAL", relative, exc, flush=True)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
            time.sleep(0.2)
    print(f"Selesai: {len(manifest['files'])} file, {total / 2**20:.1f} MB, gagal {failed}", flush=True)


if __name__ == "__main__":
    main()
