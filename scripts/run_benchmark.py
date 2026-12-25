#!/usr/bin/env python3
"""
run_benchmark.py — Reproducible 10-Case Bilingual DeAI Benchmark Runner.

Zero third-party dependencies (Python 3.9+ standard library only).
Loads evals/cases/corpus.json and evaluates every SF (Should-Fix) and SNF (Should-Not-Fix)
case using scan_ai, verify_rewrite, and ppl_heatmap (zero-dep stats proxy backend).

Usage:
  python scripts/run_benchmark.py              # human-readable table + summary
  python scripts/run_benchmark.py --markdown   # Markdown tables for BENCHMARK_REPORT.md
  python scripts/run_benchmark.py --json       # full structured JSON
  python scripts/run_benchmark.py --check      # CI gate (exit 1 on any regression)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
DEFAULT_CORPUS = ROOT / "evals" / "cases" / "corpus.json"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import ppl_heatmap  # noqa: E402
import scan_ai  # noqa: E402
import verify_rewrite  # noqa: E402


def run_all(corpus_path: Path = DEFAULT_CORPUS) -> dict[str, Any]:
    data = json.loads(corpus_path.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    results: list[dict[str, Any]] = []

    sf_total = 0
    sf_high_eliminated = 0
    sf_spans_ok = 0
    sf_zero_halluc = 0
    sf_over_red_violations = 0
    sf_edit_ratios: list[float] = []
    sf_ngram_novelties: list[float] = []
    sf_en_fwrs: list[float] = []

    snf_total = 0
    snf_false_positives = 0

    for case in cases:
        cid = case["id"]
        kind = case["kind"]
        lang = case["lang"]
        mode = case["mode"]
        is_md = bool(case.get("is_markdown", False))
        before_raw = case["before"]
        after_raw = case["after"]

        before_prose = scan_ai.strip_markdown_to_prose(before_raw) if is_md else before_raw
        after_prose = scan_ai.strip_markdown_to_prose(after_raw) if is_md else after_raw

        rep = verify_rewrite.verify_pair(
            orig_raw=before_raw,
            orig_prose=before_prose,
            rew_raw=after_raw,
            rew_prose=after_prose,
            is_markdown=is_md,
            mode=mode,
            lang=lang,
        )
        hm_before = ppl_heatmap.analyze_heatmap(before_prose, backend="stats", mode=mode, lang=lang)
        hm_after = ppl_heatmap.analyze_heatmap(after_prose, backend="stats", mode=mode, lang=lang)

        hi_before = rep["ai_risk_comparison"]["high_issues"]["before"]
        hi_after = rep["ai_risk_comparison"]["high_issues"]["after"]
        over_after = rep["ai_risk_comparison"]["over_reduction_issues_after"]
        spans_ok = rep["protected_spans"]["passed"]
        no_halluc = (
            not rep["protected_spans"]["hallucinated_numbers"]
            and not rep["protected_spans"]["hallucinated_citations"]
        )
        risk_after = rep["ai_risk_comparison"]["overall_risk"]["after"]

        fwr_after = None
        if lang == "en":
            fwr_after = rep["ai_risk_comparison"].get("function_word_ratio", {}).get("after")

        if kind == "SF":
            sf_total += 1
            case_passed = spans_ok and hi_after == 0 and over_after == 0
            if hi_after == 0:
                sf_high_eliminated += 1
            if spans_ok:
                sf_spans_ok += 1
            if no_halluc:
                sf_zero_halluc += 1
            if over_after > 0:
                sf_over_red_violations += 1
            sf_edit_ratios.append(rep["modification_metrics"]["sequence_edit_ratio_pct"])
            sf_ngram_novelties.append(rep["modification_metrics"]["ngram_novelty_ratio_pct"])
            if fwr_after is not None:
                sf_en_fwrs.append(fwr_after)
        else:
            snf_total += 1
            is_fp = risk_after != "low" or hi_after > 0 or over_after > 0
            case_passed = spans_ok and not is_fp
            if is_fp:
                snf_false_positives += 1

        results.append(
            {
                "id": cid,
                "kind": kind,
                "lang": lang,
                "mode": mode,
                "topic": case.get("topic", ""),
                "passed": case_passed,
                "risk_before": rep["ai_risk_comparison"]["overall_risk"]["before"],
                "risk_after": risk_after,
                "high_before": hi_before,
                "high_after": hi_after,
                "med_before": rep["ai_risk_comparison"]["medium_issues"]["before"],
                "med_after": rep["ai_risk_comparison"]["medium_issues"]["after"],
                "spans_ok": spans_ok,
                "no_hallucination": no_halluc,
                "over_reduction_after": over_after,
                "edit_ratio_pct": rep["modification_metrics"]["sequence_edit_ratio_pct"],
                "ngram_novelty_pct": rep["modification_metrics"]["ngram_novelty_ratio_pct"],
                "length_delta_pct": rep["modification_metrics"]["length_change_pct"],
                "cv_before": rep["ai_risk_comparison"]["burstiness_cv"]["before"],
                "cv_after": rep["ai_risk_comparison"]["burstiness_cv"]["after"],
                "en_fwr_after": fwr_after,
                "proxy_mean_before": hm_before["summary"]["mean"],
                "proxy_mean_after": hm_after["summary"]["mean"],
            }
        )

    def pct(num: int, den: int) -> float:
        return round(num / max(den, 1) * 100, 1)

    summary = {
        "corpus_version": data.get("version", "unknown"),
        "total_cases": len(cases),
        "sf_cases": sf_total,
        "snf_cases": snf_total,
        "passed_cases": sum(1 for r in results if r["passed"]),
        "sf_high_tell_elimination_pct": pct(sf_high_eliminated, sf_total),
        "protected_span_pass_rate_pct": pct(sf_spans_ok, sf_total),
        "zero_hallucination_rate_pct": pct(sf_zero_halluc, sf_total),
        "over_reduction_violations": sf_over_red_violations,
        "over_reduction_violation_rate_pct": pct(sf_over_red_violations, sf_total),
        "snf_false_positives": snf_false_positives,
        "snf_false_positive_rate_pct": pct(snf_false_positives, snf_total),
        "mean_sf_sequence_edit_pct": round(sum(sf_edit_ratios) / max(len(sf_edit_ratios), 1), 1),
        "mean_sf_ngram_novelty_pct": round(sum(sf_ngram_novelties) / max(len(sf_ngram_novelties), 1), 1),
        "mean_sf_en_function_word_ratio": (
            round(sum(sf_en_fwrs) / len(sf_en_fwrs), 3) if sf_en_fwrs else None
        ),
        "passed": all(r["passed"] for r in results),
    }

    return {"summary": summary, "cases": results}


def format_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "### Aggregate Summary",
        "",
        "| Metric | Value |",
        "| :--- | :---: |",
        f"| Corpus Version / Cases | `v{s['corpus_version']}` / {s['passed_cases']}/{s['total_cases']} Passed ({s['sf_cases']} SF + {s['snf_cases']} SNF) |",
        f"| SF High-Tell Elimination Rate | **{s['sf_high_tell_elimination_pct']}%** |",
        f"| Protected-Span Fidelity Rate | **{s['protected_span_pass_rate_pct']}%** |",
        f"| Zero-Hallucination Rate | **{s['zero_hallucination_rate_pct']}%** |",
        f"| Over-Reduction Violation Rate | **{s['over_reduction_violation_rate_pct']}%** ({s['over_reduction_violations']}/{s['sf_cases']}) |",
        f"| SNF False-Positive Rate | **{s['snf_false_positive_rate_pct']}%** ({s['snf_false_positives']}/{s['snf_cases']}) |",
        f"| Mean SF Sequence Edit Ratio | {s['mean_sf_sequence_edit_pct']}% |",
        f"| Mean SF 3-gram Novelty | {s['mean_sf_ngram_novelty_pct']}% |",
        f"| Mean SF EN Function-Word Ratio | `{s['mean_sf_en_function_word_ratio']}` |",
        "",
        "### Per-Case Results",
        "",
        "| Case ID | Kind | Lang / Mode | Risk (B→A) | High (B→A) | Edit / 3g | Len Δ | EN FWR | Proxy (B→A) | Spans | Gate |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in report["cases"]:
        fwr_str = f"`{r['en_fwr_after']}`" if r["en_fwr_after"] is not None else "—"
        gate_str = "PASS" if r["passed"] else "FAIL"
        spans_str = "OK" if r["spans_ok"] else "ERR"
        lines.append(
            f"| `{r['id']}` | {r['kind']} | {r['lang'].upper()} / `{r['mode']}` | "
            f"{r['risk_before'].upper()}→{r['risk_after'].upper()} | "
            f"{r['high_before']}→{r['high_after']} | "
            f"{r['edit_ratio_pct']}% / {r['ngram_novelty_pct']}% | "
            f"{r['length_delta_pct']:+.1f}% | {fwr_str} | "
            f"{r['proxy_mean_before']}→{r['proxy_mean_after']} | {spans_str} | **{gate_str}** |"
        )
    return "\n".join(lines)


def format_plain(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "=" * 78,
        f"  DeAI Reproducible Bilingual Benchmark  -->  [{'PASSED' if s['passed'] else 'FAILED'}]",
        "=" * 78,
        f"Cases Passed            : {s['passed_cases']}/{s['total_cases']} ({s['sf_cases']} SF, {s['snf_cases']} SNF)",
        f"SF High-Tell Eliminated : {s['sf_high_tell_elimination_pct']}%",
        f"Protected-Span Fidelity : {s['protected_span_pass_rate_pct']}%",
        f"Zero-Hallucination Rate : {s['zero_hallucination_rate_pct']}%",
        f"Over-Reduction Alerts   : {s['over_reduction_violations']} ({s['over_reduction_violation_rate_pct']}%)",
        f"SNF False Positives     : {s['snf_false_positives']} ({s['snf_false_positive_rate_pct']}%)",
        f"Mean SF Edit / 3-gram   : {s['mean_sf_sequence_edit_pct']}% / {s['mean_sf_ngram_novelty_pct']}%",
        f"Mean SF EN FWR          : {s['mean_sf_en_function_word_ratio']}",
        "-" * 78,
    ]
    for r in report["cases"]:
        mark = "PASS" if r["passed"] else "FAIL"
        fwr = f" fwr={r['en_fwr_after']}" if r["en_fwr_after"] is not None else ""
        lines.append(
            f"[{mark}] {r['id']:24s} ({r['kind']:3s} {r['lang']}/{r['mode']:9s}) "
            f"risk={r['risk_before']}->{r['risk_after']} hi={r['high_before']}->{r['high_after']} "
            f"edit={r['edit_ratio_pct']}% len={r['length_delta_pct']:+.1f}% spans={r['spans_ok']}{fwr}"
        )
    lines.append("=" * 78)
    return "\n".join(lines)


def main() -> int:
    scan_ai.configure_stdio()
    parser = argparse.ArgumentParser(description="Run DeAI reproducible 10-case bilingual benchmark.")
    parser.add_argument("--corpus", default=str(DEFAULT_CORPUS), help="Path to corpus JSON file")
    parser.add_argument("--markdown", action="store_true", help="Output Markdown report tables")
    parser.add_argument("--json", action="store_true", help="Output full JSON report")
    parser.add_argument("--check", action="store_true", help="Exit 1 if any case fails benchmark gate")
    args = parser.parse_args()

    report = run_all(Path(args.corpus))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif args.markdown:
        print(format_markdown(report))
    else:
        print(format_plain(report))

    if args.check and not report["summary"]["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
