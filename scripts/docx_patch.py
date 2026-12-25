#!/usr/bin/env python3
"""
docx_patch.py — Zero-Dependency Lossless .docx Word Track Changes Patcher.

Uses Python 3.9+ standard library only (zipfile + xml.etree.ElementTree).
Copies every ZIP member outside word/document.xml untouched, preserves paragraph
properties (<w:pPr>) and first-run formatting (<w:rPr>), protects complex math/
drawing paragraphs by default, and emits native Word Track Changes revisions
(<w:del>/<w:delText> and <w:ins>/<w:t xml:space="preserve">).

Subcommands:
  extract <input.docx> [-o out.json]
  apply   <input.docx> <patches.json> -o <output.docx>
          [--track-changes | --no-track-changes]
          [--author DeAI] [--force-complex] [--verify --mode academic]
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import scan_ai  # noqa: E402
import verify_rewrite  # noqa: E402

NAMESPACES = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
}

for _prefix, _uri in NAMESPACES.items():
    ET.register_namespace(_prefix, _uri)

W_NS = f"{{{NAMESPACES['w']}}}"
M_NS = f"{{{NAMESPACES['m']}}}"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _paragraph_text(p_elem: ET.Element) -> str:
    return "".join(t.text for t in p_elem.findall(f".//{W_NS}t") if t.text)


def _paragraph_style(p_elem: ET.Element) -> str | None:
    p_style = p_elem.find(f"{W_NS}pPr/{W_NS}pStyle")
    if p_style is None:
        return None
    return p_style.attrib.get(f"{W_NS}val")


def _has_math(p_elem: ET.Element) -> bool:
    return (
        p_elem.find(f".//{M_NS}oMath") is not None
        or p_elem.find(f".//{M_NS}oMathPara") is not None
    )


def _has_drawing(p_elem: ET.Element) -> bool:
    return (
        p_elem.find(f".//{W_NS}drawing") is not None
        or p_elem.find(f".//{W_NS}pict") is not None
        or p_elem.find(f".//{W_NS}object") is not None
    )


def extract_paragraphs(docx_path: Path) -> list[dict[str, Any]]:
    """Extract 1-indexed top-level body paragraphs and editability metadata."""
    with zipfile.ZipFile(docx_path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError(f"Invalid .docx file (missing word/document.xml): {docx_path}")
        xml_bytes = zf.read("word/document.xml")

    root = ET.fromstring(xml_bytes)
    body = root.find(f"{W_NS}body")
    if body is None:
        raise ValueError(f"Invalid word/document.xml (missing w:body): {docx_path}")

    items: list[dict[str, Any]] = []
    for idx, p_elem in enumerate(body.findall(f"{W_NS}p"), start=1):
        has_math = _has_math(p_elem)
        has_drawing = _has_drawing(p_elem)
        text = _paragraph_text(p_elem)
        items.append(
            {
                "index": idx,
                "text": text,
                "style": _paragraph_style(p_elem),
                "has_math": has_math,
                "has_drawing": has_drawing,
                "editable": bool(text.strip()) and not has_math and not has_drawing,
            }
        )
    return items


def _normalize_patches(raw_patches: Any) -> dict[int, str]:
    """Accept either {index: text} JSON dict or [{'index': int, 'text': str}, ...] list."""
    mapping: dict[int, str] = {}
    if isinstance(raw_patches, dict):
        if "patches" in raw_patches and isinstance(raw_patches["patches"], list):
            return _normalize_patches(raw_patches["patches"])
        for key, val in raw_patches.items():
            mapping[int(key)] = str(val)
        return mapping
    if isinstance(raw_patches, list):
        for entry in raw_patches:
            if not isinstance(entry, dict) or "index" not in entry:
                raise ValueError(f"Invalid patch entry: {entry!r}")
            new_text = entry.get("after", entry.get("text"))
            if new_text is None:
                raise ValueError(f"Patch entry missing 'text'/'after': {entry!r}")
            mapping[int(entry["index"])] = str(new_text)
        return mapping
    raise ValueError("Patches JSON must be a list of {index, text} objects or an {index: text} map.")


def _make_run(rpr_template: ET.Element | None, text: str, deleted: bool = False) -> ET.Element:
    run = ET.Element(f"{W_NS}r")
    if rpr_template is not None:
        run.append(copy.deepcopy(rpr_template))
    tag = f"{W_NS}delText" if deleted else f"{W_NS}t"
    t_elem = ET.SubElement(run, tag)
    t_elem.set(XML_SPACE, "preserve")
    t_elem.text = text
    return run


def _replace_paragraph_content(
    p_elem: ET.Element,
    new_text: str,
    track_changes: bool,
    author: str,
    timestamp: str,
    rev_id: int,
) -> int:
    """Replace paragraph runs while keeping <w:pPr> and first run's <w:rPr> intact."""
    old_text = _paragraph_text(p_elem)
    ppr = p_elem.find(f"{W_NS}pPr")
    first_rpr = p_elem.find(f"{W_NS}r/{W_NS}rPr")

    # Preserve pPr only; rebuild remaining inline children cleanly
    for child in list(p_elem):
        if child is not ppr:
            p_elem.remove(child)

    if track_changes:
        del_el = ET.SubElement(p_elem, f"{W_NS}del")
        del_el.set(f"{W_NS}id", str(rev_id))
        del_el.set(f"{W_NS}author", author)
        del_el.set(f"{W_NS}date", timestamp)
        del_el.append(_make_run(first_rpr, old_text, deleted=True))
        rev_id += 1

        ins_el = ET.SubElement(p_elem, f"{W_NS}ins")
        ins_el.set(f"{W_NS}id", str(rev_id))
        ins_el.set(f"{W_NS}author", author)
        ins_el.set(f"{W_NS}date", timestamp)
        ins_el.append(_make_run(first_rpr, new_text, deleted=False))
        rev_id += 1
    else:
        p_elem.append(_make_run(first_rpr, new_text, deleted=False))

    return rev_id


def apply_patches(
    input_docx: Path,
    patches: Any,
    output_docx: Path,
    track_changes: bool = True,
    author: str = "DeAI",
    force_complex: bool = False,
    verify: bool = False,
    mode: str = "auto",
) -> dict[str, Any]:
    """
    Apply paragraph patches to input_docx and write output_docx losslessly.
    Every zip entry other than word/document.xml is copied byte-for-byte untouched.
    """
    patch_map = _normalize_patches(patches)
    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with zipfile.ZipFile(input_docx, "r") as zin:
        if "word/document.xml" not in zin.namelist():
            raise ValueError(f"Invalid .docx file (missing word/document.xml): {input_docx}")
        raw_xml = zin.read("word/document.xml")
        members = [(info, zin.read(info.filename)) for info in zin.infolist()]

    root = ET.fromstring(raw_xml)
    body = root.find(f"{W_NS}body")
    if body is None:
        raise ValueError("Invalid word/document.xml (missing w:body).")

    paragraphs = body.findall(f"{W_NS}p")
    applied: list[int] = []
    skipped_complex: list[int] = []
    skipped_unchanged: list[int] = []
    missing_indices: list[int] = []
    orig_texts: list[str] = []
    new_texts: list[str] = []
    rev_id = 1

    for idx, p_elem in enumerate(paragraphs, start=1):
        old_text = _paragraph_text(p_elem)
        orig_texts.append(old_text)
        if idx not in patch_map:
            new_texts.append(old_text)
            continue

        candidate = patch_map[idx]
        if candidate == old_text:
            skipped_unchanged.append(idx)
            new_texts.append(old_text)
            continue

        if (_has_math(p_elem) or _has_drawing(p_elem)) and not force_complex:
            skipped_complex.append(idx)
            new_texts.append(old_text)
            continue

        rev_id = _replace_paragraph_content(
            p_elem=p_elem,
            new_text=candidate,
            track_changes=track_changes,
            author=author,
            timestamp=timestamp,
            rev_id=rev_id,
        )
        applied.append(idx)
        new_texts.append(candidate)

    for idx in sorted(patch_map):
        if idx < 1 or idx > len(paragraphs):
            missing_indices.append(idx)

    updated_xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    output_docx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_docx, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for info, data in members:
            if info.filename == "word/document.xml":
                zout.writestr(info, updated_xml)
            else:
                zout.writestr(info, data)

    result: dict[str, Any] = {
        "input": str(input_docx),
        "output": str(output_docx),
        "track_changes": track_changes,
        "author": author,
        "applied_paragraphs": applied,
        "skipped_complex_paragraphs": skipped_complex,
        "skipped_unchanged_paragraphs": skipped_unchanged,
        "missing_indices": missing_indices,
    }

    if verify:
        orig_doc = "\n\n".join(t for t in orig_texts if t.strip())
        new_doc = "\n\n".join(t for t in new_texts if t.strip())
        result["verification"] = verify_rewrite.verify_pair(
            orig_raw=orig_doc,
            orig_prose=orig_doc,
            rew_raw=new_doc,
            rew_prose=new_doc,
            is_markdown=False,
            mode=mode,
        )

    return result


def main() -> int:
    scan_ai.configure_stdio()
    parser = argparse.ArgumentParser(
        description="Zero-dependency lossless .docx Word Track Changes patcher for DeAI."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ext = sub.add_parser("extract", help="Extract paragraph list and editability metadata to JSON.")
    p_ext.add_argument("input_docx", help="Input .docx path")
    p_ext.add_argument("-o", "--output", help="Optional output JSON path (defaults to stdout)")

    p_app = sub.add_parser("apply", help="Apply paragraph patches to a .docx file.")
    p_app.add_argument("input_docx", help="Input .docx path")
    p_app.add_argument("patches_json", help="JSON file mapping paragraph index -> rewritten text")
    p_app.add_argument("-o", "--output", required=True, help="Output .docx path")
    tc_group = p_app.add_mutually_exclusive_group()
    tc_group.add_argument("--track-changes", action="store_true", default=True, help="Emit Word Track Changes (<w:ins>/<w:del>) (default)")
    tc_group.add_argument("--no-track-changes", action="store_false", dest="track_changes", help="Overwrite paragraph text directly without revision markup")
    p_app.add_argument("--author", default="DeAI", help="Author attribute for Word Track Changes revisions")
    p_app.add_argument("--force-complex", action="store_true", help="Allow patching paragraphs containing math or drawings")
    p_app.add_argument("--verify", action="store_true", help="Run verify_rewrite checks across patched document")
    p_app.add_argument("--mode", choices=["auto", "academic", "technical", "general"], default="auto")

    args = parser.parse_args()

    try:
        if args.command == "extract":
            items = extract_paragraphs(Path(args.input_docx))
            payload = json.dumps(items, ensure_ascii=False, indent=2)
            if args.output:
                out_path = Path(args.output)
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(payload, encoding="utf-8")
                print(f"Extracted {len(items)} paragraph(s) to {args.output}")
            else:
                print(payload)
            return 0

        if args.command == "apply":
            patches = json.loads(Path(args.patches_json).read_text(encoding="utf-8"))
            summary = apply_patches(
                input_docx=Path(args.input_docx),
                patches=patches,
                output_docx=Path(args.output),
                track_changes=args.track_changes,
                author=args.author,
                force_complex=args.force_complex,
                verify=args.verify,
                mode=args.mode,
            )
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            if args.verify and not summary["verification"]["passed"]:
                return 1
            return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
