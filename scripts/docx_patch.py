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


def _iter_document_paragraphs(
    doc_root: ET.Element,
    fn_root: ET.Element | None,
    include_tables: bool = True,
    include_footnotes: bool = True,
) -> list[tuple[str, str, ET.Element]]:
    """
    Collect (location, target_id, element) for body, table, and footnote paragraphs in order.
    """
    targets: list[tuple[str, str, ET.Element]] = []
    body = doc_root.find(f"{W_NS}body")
    if body is None:
        raise ValueError("Invalid word/document.xml (missing w:body).")

    body_p_idx = 0
    tbl_idx = 0
    for child in list(body):
        if child.tag == f"{W_NS}p":
            body_p_idx += 1
            targets.append(("body", f"body:p{body_p_idx}", child))
        elif include_tables and child.tag == f"{W_NS}tbl":
            tbl_idx += 1
            for r_idx, tr in enumerate(child.findall(f"{W_NS}tr"), start=1):
                for c_idx, tc in enumerate(tr.findall(f"{W_NS}tc"), start=1):
                    for p_idx, p_elem in enumerate(tc.findall(f"{W_NS}p"), start=1):
                        targets.append(
                            ("table", f"table:{tbl_idx}:r{r_idx}:c{c_idx}:p{p_idx}", p_elem)
                        )

    if include_footnotes and fn_root is not None:
        for fn_elem in fn_root.findall(f"{W_NS}footnote"):
            fn_type = fn_elem.attrib.get(f"{W_NS}type", "")
            if fn_type in {"separator", "continuationSeparator"}:
                continue
            fn_id = fn_elem.attrib.get(f"{W_NS}id", "0")
            for p_idx, p_elem in enumerate(fn_elem.findall(f"{W_NS}p"), start=1):
                targets.append(("footnote", f"footnote:{fn_id}:p{p_idx}", p_elem))

    return targets


def extract_paragraphs(
    docx_path: Path,
    include_tables: bool = True,
    include_footnotes: bool = True,
) -> list[dict[str, Any]]:
    """Extract 1-indexed body, table, and footnote paragraphs and editability metadata."""
    with zipfile.ZipFile(docx_path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError(f"Invalid .docx file (missing word/document.xml): {docx_path}")
        xml_bytes = zf.read("word/document.xml")
        fn_bytes = (
            zf.read("word/footnotes.xml")
            if include_footnotes and "word/footnotes.xml" in zf.namelist()
            else None
        )

    doc_root = ET.fromstring(xml_bytes)
    fn_root = ET.fromstring(fn_bytes) if fn_bytes is not None else None
    targets = _iter_document_paragraphs(
        doc_root,
        fn_root,
        include_tables=include_tables,
        include_footnotes=include_footnotes,
    )

    items: list[dict[str, Any]] = []
    for idx, (location, target_id, p_elem) in enumerate(targets, start=1):
        has_math = _has_math(p_elem)
        has_drawing = _has_drawing(p_elem)
        text = _paragraph_text(p_elem)
        items.append(
            {
                "index": idx,
                "location": location,
                "target_id": target_id,
                "text": text,
                "style": _paragraph_style(p_elem),
                "has_math": has_math,
                "has_drawing": has_drawing,
                "editable": bool(text.strip()) and not has_math and not has_drawing,
            }
        )
    return items


def _normalize_patches(raw_patches: Any) -> tuple[dict[int, str], dict[str, str]]:
    """
    Accept {index: text}, {target_id: text}, or [{'index'|'target_id', 'text'|'after'}, ...].
    Returns (index_map, target_id_map).
    """
    idx_map: dict[int, str] = {}
    tid_map: dict[str, str] = {}
    if isinstance(raw_patches, dict):
        if "patches" in raw_patches and isinstance(raw_patches["patches"], list):
            return _normalize_patches(raw_patches["patches"])
        for key, val in raw_patches.items():
            skey = str(key)
            if skey.isdigit():
                idx_map[int(skey)] = str(val)
            else:
                tid_map[skey] = str(val)
        return idx_map, tid_map
    if isinstance(raw_patches, list):
        for entry in raw_patches:
            if not isinstance(entry, dict):
                raise ValueError(f"Invalid patch entry: {entry!r}")
            new_text = entry.get("after", entry.get("text"))
            if new_text is None:
                raise ValueError(f"Patch entry missing 'text'/'after': {entry!r}")
            if "target_id" in entry and entry["target_id"] is not None:
                tid_map[str(entry["target_id"])] = str(new_text)
            elif "index" in entry:
                idx_map[int(entry["index"])] = str(new_text)
            else:
                raise ValueError(f"Patch entry missing 'index' or 'target_id': {entry!r}")
        return idx_map, tid_map
    raise ValueError("Patches JSON must be a list of {index|target_id, text} objects or a map.")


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
    include_tables: bool = True,
    include_footnotes: bool = True,
) -> dict[str, Any]:
    """
    Apply paragraph patches (body, tables, and footnotes) to input_docx losslessly.
    Every untouched zip entry outside modified XML parts is copied byte-for-byte.
    """
    idx_map, tid_map = _normalize_patches(patches)
    timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with zipfile.ZipFile(input_docx, "r") as zin:
        if "word/document.xml" not in zin.namelist():
            raise ValueError(f"Invalid .docx file (missing word/document.xml): {input_docx}")
        raw_doc_xml = zin.read("word/document.xml")
        raw_fn_xml = (
            zin.read("word/footnotes.xml")
            if include_footnotes and "word/footnotes.xml" in zin.namelist()
            else None
        )
        members = [(info, zin.read(info.filename)) for info in zin.infolist()]

    doc_root = ET.fromstring(raw_doc_xml)
    fn_root = ET.fromstring(raw_fn_xml) if raw_fn_xml is not None else None
    targets = _iter_document_paragraphs(
        doc_root,
        fn_root,
        include_tables=include_tables,
        include_footnotes=include_footnotes,
    )

    applied: list[int] = []
    applied_targets: list[str] = []
    skipped_complex: list[int] = []
    skipped_unchanged: list[int] = []
    orig_texts: list[str] = []
    new_texts: list[str] = []
    matched_tids: set[str] = set()
    doc_modified = False
    fn_modified = False
    rev_id = 1

    for idx, (location, target_id, p_elem) in enumerate(targets, start=1):
        old_text = _paragraph_text(p_elem)
        orig_texts.append(old_text)
        candidate: str | None = None
        if target_id in tid_map:
            candidate = tid_map[target_id]
            matched_tids.add(target_id)
        elif idx in idx_map:
            candidate = idx_map[idx]

        if candidate is None:
            new_texts.append(old_text)
            continue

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
        applied_targets.append(target_id)
        if location == "footnote":
            fn_modified = True
        else:
            doc_modified = True
        new_texts.append(candidate)

    missing_indices = [idx for idx in sorted(idx_map) if idx < 1 or idx > len(targets)]
    missing_target_ids = sorted(set(tid_map) - matched_tids)

    updated_doc_xml = (
        ET.tostring(doc_root, encoding="utf-8", xml_declaration=True)
        if doc_modified
        else raw_doc_xml
    )
    updated_fn_xml = (
        ET.tostring(fn_root, encoding="utf-8", xml_declaration=True)
        if (fn_modified and fn_root is not None)
        else raw_fn_xml
    )

    output_docx.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_docx, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for info, data in members:
            if info.filename == "word/document.xml" and doc_modified:
                zout.writestr(info, updated_doc_xml)
            elif info.filename == "word/footnotes.xml" and fn_modified and updated_fn_xml is not None:
                zout.writestr(info, updated_fn_xml)
            else:
                zout.writestr(info, data)

    result: dict[str, Any] = {
        "input": str(input_docx),
        "output": str(output_docx),
        "track_changes": track_changes,
        "author": author,
        "applied_paragraphs": applied,
        "applied_targets": applied_targets,
        "skipped_complex_paragraphs": skipped_complex,
        "skipped_unchanged_paragraphs": skipped_unchanged,
        "missing_indices": missing_indices,
        "missing_target_ids": missing_target_ids,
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

    p_ext = sub.add_parser("extract", help="Extract paragraph list (body, tables, footnotes) to JSON.")
    p_ext.add_argument("input_docx", help="Input .docx path")
    p_ext.add_argument("-o", "--output", help="Optional output JSON path (defaults to stdout)")
    p_ext.add_argument("--no-tables", action="store_true", help="Exclude <w:tbl> table cell paragraphs")
    p_ext.add_argument("--no-footnotes", action="store_true", help="Exclude word/footnotes.xml paragraphs")

    p_app = sub.add_parser("apply", help="Apply paragraph patches to a .docx file.")
    p_app.add_argument("input_docx", help="Input .docx path")
    p_app.add_argument("patches_json", help="JSON file mapping index/target_id -> rewritten text")
    p_app.add_argument("-o", "--output", required=True, help="Output .docx path")
    tc_group = p_app.add_mutually_exclusive_group()
    tc_group.add_argument("--track-changes", action="store_true", default=True, help="Emit Word Track Changes (<w:ins>/<w:del>) (default)")
    tc_group.add_argument("--no-track-changes", action="store_false", dest="track_changes", help="Overwrite paragraph text directly without revision markup")
    p_app.add_argument("--author", default="DeAI", help="Author attribute for Word Track Changes revisions")
    p_app.add_argument("--force-complex", action="store_true", help="Allow patching paragraphs containing math or drawings")
    p_app.add_argument("--no-tables", action="store_true", help="Exclude <w:tbl> table cell paragraphs")
    p_app.add_argument("--no-footnotes", action="store_true", help="Exclude word/footnotes.xml paragraphs")
    p_app.add_argument("--verify", action="store_true", help="Run verify_rewrite checks across patched document")
    p_app.add_argument("--mode", choices=["auto", "academic", "technical", "general"], default="auto")

    args = parser.parse_args()

    try:
        if args.command == "extract":
            items = extract_paragraphs(
                Path(args.input_docx),
                include_tables=not args.no_tables,
                include_footnotes=not args.no_footnotes,
            )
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
                include_tables=not args.no_tables,
                include_footnotes=not args.no_footnotes,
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
