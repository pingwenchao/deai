#!/usr/bin/env python3
"""
verify_rewrite.py — Before/After Fidelity, Modification-Ratio & AI-Risk Diff Verifier.

Zero third-party dependencies (Python 3.9+ stdlib only).
Compares an original document/snippet against a rewritten version (.txt, .md, .docx) to enforce:
  1. 100% Protected-Span Integrity:
     - Factual numbers & percentages (flags dropped numbers AND newly hallucinated numbers!)
     - Bibliographic citations ([12], [3-5], (Zhang et al., 2024), \\cite{...})
     - Markdown/LaTeX AST blocks (YAML frontmatter, fenced code, inline code, math, link URLs, headings)
  2. Structural Modification Metrics:
     - Sequence edit ratio & 3-gram novelty ratio on prose
  3. AI-Tell & Register Gate Verification:
     - Runs scan_ai on both before & after, confirming AI risk dropped and over-reduction == 0.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

# Allow importing sibling scan_ai module regardless of current working directory
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import scan_ai  # noqa: E402


# ─── Protected-Span Extractors ──────────────────────────────────────────────

def extract_markdown_ast(raw_text: str, is_markdown: bool) -> dict[str, list[str]]:
    if not is_markdown:
        return {
            "frontmatter": [],
            "fenced_code": [],
            "inline_code": [],
            "display_math": [],
            "inline_math": [],
            "link_targets": [],
            "headings": [],
        }
    fm = re.findall(r"\A---\r?\n.*?\r?\n---\r?\n?", raw_text, flags=re.DOTALL)
    # Strip fenced code before extracting inline code/headings/links/math
    fenced = re.findall(
        r"^(?:```|~~~)[^\n]*\n.*?^(?:```|~~~)[ \t]*$",
        raw_text,
        flags=re.MULTILINE | re.DOTALL,
    )
    without_fenced = re.sub(
        r"^(?:```|~~~)[^\n]*\n.*?^(?:```|~~~)[ \t]*$",
        "",
        raw_text,
        flags=re.MULTILINE | re.DOTALL,
    )
    without_fm = re.sub(r"\A---\r?\n.*?\r?\n---\r?\n?", "", without_fenced, flags=re.DOTALL)

    display_math = re.findall(r"\$\$.*?\$\$|\\\[.*?\\\]", without_fm, flags=re.DOTALL)
    without_dmath = re.sub(r"\$\$.*?\$\$|\\\[.*?\\\]", "", without_fm, flags=re.DOTALL)

    inline_code = re.findall(r"(?<!`)`([^`\n]+)`(?!`)", without_dmath)
    without_icode = re.sub(r"(?<!`)`[^`\n]+`(?!`)", "", without_dmath)

    inline_math = re.findall(r"(?<!\\)\$([^$\n]+)(?<!\\)\$", without_icode)
    link_targets = re.findall(r"\]\(([^)\n]+)\)", without_icode)
    headings = [
        h.strip()
        for h in re.findall(r"^[ \t]*#{1,6}[ \t]+.+$", without_icode, flags=re.MULTILINE)
    ]

    return {
        "frontmatter": [x.strip() for x in fm],
        "fenced_code": [x.strip() for x in fenced],
        "inline_code": inline_code,
        "display_math": [x.strip() for x in display_math],
        "inline_math": [x.strip() for x in inline_math],
        "link_targets": link_targets,
        "headings": headings,
    }


def extract_citations(text: str) -> Counter[str]:
    """Extract normalized bibliographic citations ([12], [3-5], \\cite{...}, (Author et al., 2024))."""
    # Remove fenced code first so array indexing like arr[0] in code blocks is ignored
    cleaned = re.sub(
        r"^(?:```|~~~)[^\n]*\n.*?^(?:```|~~~)[ \t]*$",
        "",
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    cleaned = re.sub(r"(?<!`)`[^`\n]+`(?!`)", "", cleaned)

    cites: list[str] = []
    # 1. Bracketed numeric citations: [1], [12, 15], [3-5]
    for m in re.finditer(r"\[\s*(\d+(?:\s*[-–,，]\s*\d+)*)\s*\]", cleaned):
        norm = re.sub(r"\s+", "", m.group(1)).replace("，", ",").replace("–", "-")
        cites.append(f"[{norm}]")
    # 2. LaTeX citations
    for m in re.finditer(r"\\cite[a-zA-Z]*\{([^}]+)\}", cleaned):
        keys = ",".join(k.strip() for k in m.group(1).split(","))
        cites.append(f"\\cite{{{keys}}}")
    # 3. English Author-year (e.g., (Zhang et al., 2024))
    for m in re.finditer(r"\(([A-Z][A-Za-z-]+(?:\s+et\s+al\.)?[,\s]+\d{4}[a-z]?)\)", cleaned):
        norm_cite = re.sub(r"\s+", " ", m.group(1).strip())
        cites.append(f"({norm_cite})")
    # 4. Chinese Author-year (e.g., （张三等，2023）)
    for m in re.finditer(r"[（(]([\u4e00-\u9fff]{2,4}等?[，,]\s*\d{4})[）)]", cleaned):
        norm = m.group(1).replace("，", ",").replace(" ", "")
        cites.append(f"({norm})")
    return Counter(cites)


ZH_NUMERAL_WORDS = {
    "一": "1",
    "二": "2",
    "两": "2",
    "三": "3",
    "四": "4",
    "五": "5",
    "六": "6",
    "七": "7",
    "八": "8",
    "九": "9",
    "十": "10",
}


def extract_factual_numbers(raw_text: str) -> Counter[str]:
    """
    Extract factual numeric tokens (decimals, percentages, integers) from prose,
    ignoring structural list markers like (1)/(2)/(3), citation brackets [12] (checked separately),
    code blocks, URLs, and Markdown headings.
    """
    text = raw_text
    text = re.sub(r"\A---\r?\n.*?\r?\n---\r?\n?", "", text, flags=re.DOTALL)
    text = re.sub(
        r"^(?:```|~~~)[^\n]*\n.*?^(?:```|~~~)[ \t]*$",
        "",
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    text = re.sub(r"(?<!`)`[^`\n]+`(?!`)", "", text)
    text = re.sub(r"\]\([^)\n]+\)", "]()", text)
    text = re.sub(r"^[ \t]*#{1,6}[ \t]+.+$", "", text, flags=re.MULTILINE)
    # Remove citations (tracked separately) so splitting [1, 2] or moving citations doesn't double-count
    text = re.sub(r"\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]", "", text)
    # Remove inline enumeration bullets (1), （2）, 1), 1. at line start
    text = re.sub(r"[（(]\d{1,2}[）)]", " ", text)
    text = re.sub(r"(?:^|(?<=[\s；;：:]))\d{1,2}\)[ \t]*", " ", text, flags=re.MULTILINE)
    text = re.sub(r"^[ \t]*\d{1,2}\.[ \t]+", "", text, flags=re.MULTILINE)

    nums: list[str] = []
    # Match numbers with optional comma grouping, decimals, and trailing %
    for m in re.finditer(r"(?<![A-Za-z_])\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|\d+(?:\.\d+)?%?", text):
        token = m.group(0).replace(",", "")
        nums.append(token)
    return Counter(nums)


def reconcile_small_chinese_numerals(
    counter_diff: Counter[str], other_raw_text: str
) -> list[str]:
    """Allow benign orthographic shifts for small counts like '3组' <-> '三组'."""
    unresolved: list[str] = []
    reverse_map = {
        "1": ["一"],
        "2": ["二", "两"],
        "3": ["三"],
        "4": ["四"],
        "5": ["五"],
        "6": ["六"],
        "7": ["七"],
        "8": ["八"],
        "9": ["九"],
        "10": ["十"],
    }
    for tok, cnt in counter_diff.items():
        if tok in reverse_map and any(ch in other_raw_text for ch in reverse_map[tok]):
            continue
        unresolved.extend([tok] * cnt)
    return sorted(unresolved)


# ─── Modification Ratio Metrics ─────────────────────────────────────────────

def compute_modification_metrics(before_prose: str, after_prose: str, lang: str) -> dict[str, float]:
    b_clean = re.sub(r"\s+", " " if lang == "en" else "", before_prose.strip())
    a_clean = re.sub(r"\s+", " " if lang == "en" else "", after_prose.strip())
    if not b_clean and not a_clean:
        return {"sequence_edit_ratio": 0.0, "ngram_novelty_ratio": 0.0, "length_change_pct": 0.0}

    if lang == "en":
        b_seq = b_clean.lower().split()
        a_seq = a_clean.lower().split()
    else:
        b_seq = list(b_clean)
        a_seq = list(a_clean)

    matcher = difflib.SequenceMatcher(None, b_seq, a_seq)
    seq_edit_ratio = round((1.0 - matcher.ratio()) * 100, 1)

    # 3-gram novelty (percentage of 3-grams in original replaced/restructured)
    n = 3
    if len(b_seq) >= n and len(a_seq) >= n:
        b_ngrams = {tuple(b_seq[i : i + n]) for i in range(len(b_seq) - n + 1)}
        a_ngrams = {tuple(a_seq[i : i + n]) for i in range(len(a_seq) - n + 1)}
        preserved = len(b_ngrams & a_ngrams) / max(len(b_ngrams), 1)
        ngram_novelty = round((1.0 - preserved) * 100, 1)
    else:
        ngram_novelty = seq_edit_ratio

    len_change = round((len(a_seq) - len(b_seq)) / max(len(b_seq), 1) * 100, 1)
    return {
        "sequence_edit_ratio_pct": seq_edit_ratio,
        "ngram_novelty_ratio_pct": ngram_novelty,
        "length_change_pct": len_change,
    }


# ─── Full Verification Runner ───────────────────────────────────────────────

def verify_pair(
    orig_raw: str,
    orig_prose: str,
    rew_raw: str,
    rew_prose: str,
    is_markdown: bool = False,
    mode: str = "auto",
    lang: str = "auto",
    allow_heading_edits: bool = False,
) -> dict[str, Any]:
    resolved_lang = scan_ai.detect_language(orig_prose or orig_raw) if lang == "auto" else lang
    resolved_mode = scan_ai.infer_mode(orig_raw, mode)

    before_scan = scan_ai.analyze_text(orig_raw, prose_text=orig_prose, mode=resolved_mode, lang=resolved_lang)
    after_scan = scan_ai.analyze_text(rew_raw, prose_text=rew_prose, mode=resolved_mode, lang=resolved_lang)

    # 1. Numbers check
    orig_nums = extract_factual_numbers(orig_raw)
    rew_nums = extract_factual_numbers(rew_raw)
    dropped_nums = reconcile_small_chinese_numerals(orig_nums - rew_nums, rew_raw)
    added_nums = reconcile_small_chinese_numerals(rew_nums - orig_nums, orig_raw)

    # 2. Citations check
    orig_cites = extract_citations(orig_raw)
    rew_cites = extract_citations(rew_raw)
    dropped_cites = sorted((orig_cites - rew_cites).elements())
    added_cites = sorted((rew_cites - orig_cites).elements())

    # 3. Markdown / Code / Math AST check
    orig_ast = extract_markdown_ast(orig_raw, is_markdown)
    rew_ast = extract_markdown_ast(rew_raw, is_markdown)
    ast_checks: dict[str, bool] = {}
    for key in orig_ast:
        if key == "headings" and allow_heading_edits:
            ast_checks[key] = True
        else:
            ast_checks[key] = orig_ast[key] == rew_ast[key]

    spans_passed = (
        not dropped_nums
        and not added_nums
        and not dropped_cites
        and not added_cites
        and all(ast_checks.values())
    )

    mod_metrics = compute_modification_metrics(orig_prose, rew_prose, resolved_lang)
    over_reduction_warnings = list(after_scan["over_reduction_warnings"])
    over_red_cnt = after_scan["summary"]["over_reduction_issues"]

    if resolved_lang == "en" and resolved_mode in {"academic", "technical"}:
        after_en = after_scan["metrics"].get("en_style_signals", {})
        fwr_after = after_en.get("function_word_ratio", 1.0)
        if mod_metrics["length_change_pct"] < -15.0 and fwr_after < 0.22:
            over_reduction_warnings.append(
                {
                    "rule_id": "en_over_compressed_rewrite",
                    "severity": "high",
                    "paragraph": None,
                    "description": (
                        f"English rewrite shrank by {mod_metrics['length_change_pct']:+.1f}% with "
                        f"telegraphic function-word ratio ({fwr_after} < 0.22), a strong Turnitin AI-paraphrase trigger."
                    ),
                    "suggestion": "Restore natural articles, prepositions, and explicit finite clauses without shrinking prose >12%.",
                    "matches": [
                        f"length_delta={mod_metrics['length_change_pct']:+.1f}%",
                        f"function_word_ratio={fwr_after}",
                    ],
                    "count": 1,
                }
            )
            over_red_cnt += 1

    passed_all = spans_passed and (over_red_cnt == 0)

    ai_risk_comparison: dict[str, Any] = {
        "overall_risk": {
            "before": before_scan["summary"]["overall_risk"],
            "after": after_scan["summary"]["overall_risk"],
        },
        "high_issues": {
            "before": before_scan["summary"]["high_issues"],
            "after": after_scan["summary"]["high_issues"],
        },
        "medium_issues": {
            "before": before_scan["summary"]["medium_issues"],
            "after": after_scan["summary"]["medium_issues"],
        },
        "burstiness_cv": {
            "before": before_scan["metrics"]["burstiness"]["cv"],
            "after": after_scan["metrics"]["burstiness"]["cv"],
        },
        "over_reduction_issues_after": over_red_cnt,
    }
    if resolved_lang == "en":
        ai_risk_comparison["function_word_ratio"] = {
            "before": before_scan["metrics"].get("en_style_signals", {}).get("function_word_ratio"),
            "after": after_scan["metrics"].get("en_style_signals", {}).get("function_word_ratio"),
        }

    return {
        "verdict": "PASSED" if passed_all else "FAILED_GUARDRAILS",
        "passed": passed_all,
        "language": resolved_lang,
        "mode": resolved_mode,
        "protected_spans": {
            "passed": spans_passed,
            "dropped_numbers": dropped_nums,
            "hallucinated_numbers": added_nums,
            "dropped_citations": dropped_cites,
            "hallucinated_citations": added_cites,
            "markdown_ast_preserved": ast_checks,
        },
        "modification_metrics": mod_metrics,
        "ai_risk_comparison": ai_risk_comparison,
        "remaining_high_tells": [
            x for x in after_scan["ai_tell_issues"] if x["severity"] == "high"
        ],
        "over_reduction_warnings": over_reduction_warnings,
    }


def format_verification(report: dict[str, Any]) -> str:
    ps = report["protected_spans"]
    mm = report["modification_metrics"]
    rc = report["ai_risk_comparison"]
    lines = [
        "=" * 68,
        f"  DeAI Rewrite Verification Report  -->  [{report['verdict']}]",
        "=" * 68,
        f"Language : {report['language'].upper()}   |   Register Mode : {report['mode']}",
        "",
        "[1] Protected-Span & Zero-Hallucination Audit:",
        f"    Status                 : {'PASS' if ps['passed'] else 'FAIL'}",
        f"    Dropped Numbers        : {ps['dropped_numbers'] or 'None'}",
        f"    Hallucinated Numbers   : {ps['hallucinated_numbers'] or 'None'}",
        f"    Dropped Citations      : {ps['dropped_citations'] or 'None'}",
        f"    Hallucinated Citations : {ps['hallucinated_citations'] or 'None'}",
    ]
    failed_ast = [k for k, ok in ps["markdown_ast_preserved"].items() if not ok]
    if failed_ast:
        lines.append(f"    Broken Markdown AST    : {failed_ast}")

    lines.extend(
        [
            "",
            "[2] Structural Modification Depth:",
            f"    Sequence Edit Ratio    : {mm['sequence_edit_ratio_pct']}%",
            f"    3-gram Novelty Ratio   : {mm['ngram_novelty_ratio_pct']}%",
            f"    Prose Length Delta     : {mm['length_change_pct']:+.1f}%",
            "",
            "[3] Before -> After AI Fingerprint Comparison:",
            f"    Overall Risk           : {rc['overall_risk']['before'].upper()} -> {rc['overall_risk']['after'].upper()}",
            f"    High-Severity Tells    : {rc['high_issues']['before']} -> {rc['high_issues']['after']}",
            f"    Medium-Severity Tells  : {rc['medium_issues']['before']} -> {rc['medium_issues']['after']}",
            f"    Burstiness CV          : {rc['burstiness_cv']['before']} -> {rc['burstiness_cv']['after']}",
            *(
                [f"    EN Function-Word Ratio : {rc['function_word_ratio']['before']} -> {rc['function_word_ratio']['after']}"]
                if "function_word_ratio" in rc
                else []
            ),
            f"    Over-Reduction Alerts  : {rc['over_reduction_issues_after']}",
        ]
    )

    if report["over_reduction_warnings"]:
        lines.append("")
        lines.append("  ! Register / Over-Reduction Violations to Fix:")
        for w in report["over_reduction_warnings"]:
            lines.append(f"    - {w['rule_id']}: {w['matches']} ({w['suggestion']})")

    if report["remaining_high_tells"]:
        lines.append("")
        lines.append("  * Surviving High-Severity AI Tells:")
        for t in report["remaining_high_tells"]:
            lines.append(f"    - {t['rule_id']}: {t['matches']}")

    lines.append("=" * 68)
    return "\n".join(lines)


def main() -> int:
    scan_ai.configure_stdio()
    parser = argparse.ArgumentParser(
        description="Verify rewritten text/files for protected-span fidelity, modification depth, and AI tell reduction."
    )
    parser.add_argument("original", help="Path to original file (.txt, .md, .docx)")
    parser.add_argument("rewritten", help="Path to rewritten file (.txt, .md, .docx)")
    parser.add_argument(
        "--mode",
        choices=["auto", "academic", "technical", "general"],
        default="auto",
        help="Target register contract (default: auto)",
    )
    parser.add_argument(
        "--lang",
        choices=["auto", "zh", "en"],
        default="auto",
        help="Language override (default: auto)",
    )
    parser.add_argument(
        "--allow-heading-edits",
        action="store_true",
        help="Allow Markdown headings to differ when user explicitly asked to rename headings",
    )
    parser.add_argument("--json", action="store_true", help="Output JSON verification report")
    args = parser.parse_args()

    try:
        orig_raw, orig_prose, orig_ext = scan_ai.load_document(args.original)
        rew_raw, rew_prose, rew_ext = scan_ai.load_document(args.rewritten)
    except Exception as exc:
        print(f"Error reading files: {exc}", file=sys.stderr)
        return 2

    is_md = orig_ext in {".md", ".markdown", ".mdx"} or rew_ext in {".md", ".markdown", ".mdx"}
    report = verify_pair(
        orig_raw=orig_raw,
        orig_prose=orig_prose,
        rew_raw=rew_raw,
        rew_prose=rew_prose,
        is_markdown=is_md,
        mode=args.mode,
        lang=args.lang,
        allow_heading_edits=args.allow_heading_edits,
    )

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_verification(report))

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
