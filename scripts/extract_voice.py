#!/usr/bin/env python3
"""
extract_voice.py — Quantitative Author Voice Fingerprint Extractor & Alignment Checker.

Zero third-party dependencies (Python 3.9+ standard library only).
Extracts a quantitative style profile from 1+ genuine author writing samples into
voice_profile.json so DeAI can calibrate both rewrite prompts and verify_rewrite.py
alignment checks to match the real author's cadence, scaffolding, and punctuation.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import scan_ai  # noqa: E402

_ZH_CONNECTORS = [
    "不过", "然而", "但", "但是", "因此", "所以", "从而", "进而",
    "同时", "此外", "另一方面", "换言之", "相比之下", "总体来看", "据此", "为此",
]


def extract_voice_profile(
    texts: list[str],
    lang: str = "auto",
) -> dict[str, Any]:
    """Build a quantitative author voice profile from one or more genuine prose samples."""
    cleaned_samples = [t.strip() for t in texts if t and t.strip()]
    if not cleaned_samples:
        raise ValueError("Provide at least one non-empty author writing sample.")

    combined = "\n\n".join(cleaned_samples)
    detected_lang = scan_ai.detect_language(combined) if lang == "auto" else lang
    paragraphs = scan_ai.split_paragraphs(combined)
    para_count = max(len(paragraphs), 1)

    burst = scan_ai.analyze_burstiness_and_fragments(paragraphs, detected_lang)
    dashes = scan_ai.analyze_dashes(paragraphs, detected_lang)
    em_per_para = round(dashes["total_em_dashes"] / para_count, 3)
    max_em_per_para = max(1, math.ceil(em_per_para))

    cv = float(burst["cv"])
    target_cv_low = round(max(0.28, cv - 0.12), 3)
    target_cv_high = round(min(0.75, cv + 0.12), 3)

    profile: dict[str, Any] = {
        "schema_version": "1.0",
        "language": detected_lang,
        "sample_count": len(cleaned_samples),
        "paragraph_count": len(paragraphs),
        "sentence_length": {
            "count": burst["sentence_count"],
            "unit": burst["unit"],
            "avg": burst["avg_len"],
            "std": burst["std_len"],
            "cv": cv,
            "target_cv_range": [target_cv_low, target_cv_high],
        },
        "punctuation": {
            "total_em_dashes": dashes["total_em_dashes"],
            "em_dash_per_paragraph": em_per_para,
            "max_em_dash_per_paragraph": max_em_per_para,
        },
    }

    if detected_lang == "zh":
        zh_sig = scan_ai.analyze_zh_style_signals(combined, paragraphs)
        conn_counts = Counter()
        for conn in _ZH_CONNECTORS:
            hits = combined.count(conn)
            if hits > 0:
                conn_counts[conn] = hits
        profile["zh_metrics"] = {
            "clause_pacing_cv": zh_sig["clause_pacing_cv"],
            "skeleton_per_100_cjk": zh_sig["skeleton_per_100_cjk"],
            "top_connectors": dict(conn_counts.most_common(6)),
        }
        conn_preview = ", ".join(k for k, _ in conn_counts.most_common(4)) or "minimal explicit connectors"
        profile["prompt_guidance"] = (
            f"Match author voice (ZH): aim for avg sentence length ~{burst['avg_len']} chars "
            f"with Burstiness CV in [{target_cv_low}, {target_cv_high}], comma clause-pacing CV "
            f"around {zh_sig['clause_pacing_cv']}, skeleton density <= {max(zh_sig['skeleton_per_100_cjk'], 3.5):.1f}/100 CJK chars, "
            f"at most {max_em_per_para} em-dash per paragraph, and natural connector habits ({conn_preview})."
        )
    else:
        en_sig = scan_ai.analyze_en_style_signals(combined)
        wc = max(en_sig["word_count"], 1)
        fwr = float(en_sig["function_word_ratio"])
        fwr_low = round(max(0.21, fwr - 0.05), 3)
        fwr_high = round(min(0.38, fwr + 0.05), 3)
        passive_rate = round(en_sig["passive_count"] / wc * 250, 2)
        perfect_rate = round(en_sig["present_perfect_count"] / wc * 250, 2)
        profile["en_metrics"] = {
            "word_count": en_sig["word_count"],
            "function_word_ratio": fwr,
            "target_fwr_range": [fwr_low, fwr_high],
            "passive_per_250w": passive_rate,
            "present_perfect_per_250w": perfect_rate,
        }
        profile["prompt_guidance"] = (
            f"Match author voice (EN): aim for avg sentence length ~{burst['avg_len']} words "
            f"with Burstiness CV in [{target_cv_low}, {target_cv_high}], function-word ratio in "
            f"[{fwr_low}, {fwr_high}], ~{passive_rate} passive and ~{perfect_rate} present-perfect "
            f"clauses per 250 words, and at most {max_em_per_para} em-dash per paragraph."
        )

    return profile


def check_voice_alignment(
    prose: str,
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Score how closely candidate prose aligns with an extracted voice profile (0-100)."""
    lang = profile.get("language") or scan_ai.detect_language(prose)
    paragraphs = scan_ai.split_paragraphs(prose)
    burst = scan_ai.analyze_burstiness_and_fragments(paragraphs, lang)
    dashes = scan_ai.analyze_dashes(paragraphs, lang)

    score = 100.0
    deviations: list[str] = []

    sl = profile.get("sentence_length", {})
    cv_range = sl.get("target_cv_range", [0.28, 0.75])
    if burst["sentence_count"] >= 4:
        cv = float(burst["cv"])
        if cv < cv_range[0]:
            gap = cv_range[0] - cv
            score -= min(35.0, gap * 120.0)
            deviations.append(f"Sentence CV {cv} below target range {cv_range}")
        elif cv > cv_range[1]:
            gap = cv - cv_range[1]
            score -= min(25.0, gap * 80.0)
            deviations.append(f"Sentence CV {cv} above target range {cv_range}")

    max_em = int(profile.get("punctuation", {}).get("max_em_dash_per_paragraph", 1))
    para_count = max(len(paragraphs), 1)
    if dashes["total_em_dashes"] > max_em * para_count:
        score -= 15.0
        deviations.append(
            f"Em-dashes ({dashes['total_em_dashes']}) exceed author ceiling ({max_em}/paragraph)"
        )

    observed: dict[str, Any] = {
        "sentence_cv": burst["cv"],
        "avg_sentence_len": burst["avg_len"],
        "em_dashes": dashes["total_em_dashes"],
    }

    if lang == "en":
        en_sig = scan_ai.analyze_en_style_signals(prose)
        en_prof = profile.get("en_metrics", {})
        fwr_range = en_prof.get("target_fwr_range", [0.21, 0.38])
        fwr = float(en_sig["function_word_ratio"])
        observed["function_word_ratio"] = fwr
        if en_sig["word_count"] >= 40:
            if fwr < fwr_range[0]:
                gap = fwr_range[0] - fwr
                score -= min(35.0, gap * 350.0)
                deviations.append(f"EN function-word ratio {fwr} below target {fwr_range}")
            elif fwr > fwr_range[1]:
                gap = fwr - fwr_range[1]
                score -= min(20.0, gap * 200.0)
                deviations.append(f"EN function-word ratio {fwr} above target {fwr_range}")
    else:
        zh_sig = scan_ai.analyze_zh_style_signals(prose, paragraphs)
        zh_prof = profile.get("zh_metrics", {})
        target_clause_cv = float(zh_prof.get("clause_pacing_cv", 0.0))
        observed["clause_pacing_cv"] = zh_sig["clause_pacing_cv"]
        observed["skeleton_per_100_cjk"] = zh_sig["skeleton_per_100_cjk"]
        if zh_sig["clause_count"] >= 6 and target_clause_cv > 0:
            diff = abs(zh_sig["clause_pacing_cv"] - target_clause_cv)
            if diff > 0.18:
                score -= min(25.0, (diff - 0.18) * 100.0)
                deviations.append(
                    f"ZH clause-pacing CV {zh_sig['clause_pacing_cv']} diverges from author {target_clause_cv}"
                )

    final_score = round(max(0.0, min(100.0, score)), 1)
    return {
        "alignment_score": final_score,
        "aligned": len(deviations) == 0 or final_score >= 70.0,
        "observed": observed,
        "deviations": deviations,
    }


def main() -> int:
    scan_ai.configure_stdio()
    parser = argparse.ArgumentParser(
        description="Extract a quantitative author voice fingerprint profile from genuine writing samples."
    )
    parser.add_argument("files", nargs="*", help="Paths to .txt, .md, .tex, or .docx author sample files")
    parser.add_argument("--text", "-t", action="append", default=[], help="Inline author writing sample (repeatable)")
    parser.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
    parser.add_argument("-o", "--output", help="Write voice_profile.json to path")
    parser.add_argument("--prompt", action="store_true", help="Print prompt_guidance text only")
    parser.add_argument("--json", action="store_true", help="Print full JSON profile to stdout")
    args = parser.parse_args()

    samples: list[str] = list(args.text)
    for fp in args.files:
        try:
            _, prose, _ = scan_ai.load_document(fp)
            samples.append(prose)
        except Exception as exc:
            print(f"Error loading sample '{fp}': {exc}", file=sys.stderr)
            return 2

    if not samples and not sys.stdin.isatty():
        samples.append(scan_ai.strip_markdown_to_prose(sys.stdin.read()))

    if not samples:
        parser.print_help()
        return 2

    profile = extract_voice_profile(samples, lang=args.lang)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.prompt:
        print(profile["prompt_guidance"])
    elif args.json or not args.output:
        print(json.dumps(profile, ensure_ascii=False, indent=2))
    else:
        print(f"Saved voice profile ({profile['language'].upper()}) to {args.output}")
        print(profile["prompt_guidance"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
