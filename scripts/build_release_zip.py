#!/usr/bin/env python3
"""
build_release_zip.py — Build a clean, upload-ready DeAI skill ZIP archive.

Zero third-party dependencies (Python 3.9+ standard library only).
Packages distributable files under root folder 'deai/' for direct import into
Claude Desktop / Claude.ai Skills, Antigravity, Codex, Cursor, etc.
"""

from __future__ import annotations

import argparse
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

INCLUDE_FILES = [
    "SKILL.md",
    "LICENSE",
    "README.md",
    "README.en.md",
    "CHANGELOG.md",
    "package.json",
]

INCLUDE_DIRS = [
    ".claude-plugin",
    ".cursor-plugin",
    "agents",
    "references",
    "scripts",
    "evals",
    "assets",
]

SKIP_PARTS = {".git", "__pycache__", "dist", "node_modules", ".venv", "venv"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def build_zip(output_path: Path | None = None, version: str | None = None) -> Path:
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    ver = version or str(pkg.get("version", "0.0.0"))
    dest = output_path or (ROOT / "dist" / f"deai-v{ver}.zip")
    dest.parent.mkdir(parents=True, exist_ok=True)

    file_count = 0
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in INCLUDE_FILES:
            fp = ROOT / rel
            if fp.is_file():
                zf.write(fp, arcname=f"deai/{rel}")
                file_count += 1

        for drel in INCLUDE_DIRS:
            dpath = ROOT / drel
            if not dpath.is_dir():
                continue
            for fp in sorted(dpath.rglob("*")):
                if not fp.is_file():
                    continue
                if any(part in SKIP_PARTS for part in fp.parts):
                    continue
                if fp.suffix.lower() in SKIP_SUFFIXES:
                    continue
                arc = "deai/" + str(fp.relative_to(ROOT)).replace("\\", "/")
                zf.write(fp, arcname=arc)
                file_count += 1

    print(f"Built {dest} ({file_count} files, {dest.stat().st_size:,} bytes)")
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(description="Build distributable DeAI skill ZIP package.")
    parser.add_argument("--output", "-o", help="Custom output ZIP path")
    parser.add_argument("--version", help="Override version string used in default filename")
    args = parser.parse_args()
    build_zip(Path(args.output) if args.output else None, args.version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
