#!/usr/bin/env python3
"""
refine_hotspots.py — Curvature-Guided Best-of-N Local Hotspot Refiner.

Zero top-level third-party dependencies (Python 3.9+ standard library only).
Combines ppl_heatmap (Fast-DetectGPT curvature / PPL / zero-dep stats proxy),
verify_rewrite guardrails (protected spans, epistemic certainty, terminology lock),
and optional extract_voice alignment into a closed-loop Best-of-N selector.

Subcommands:
  rank <original_file> <candidates.json> [...]
      Score and rank pre-generated candidate rewrites, disqualifying any candidate
      that drops/hallucinates facts, breaks terminology, or triggers over-reduction.

  auto <input_file> -o <output_file> --llm-url <url> --llm-model <model> [...]
      Identify HOT/HIGH paragraphs, generate N semantic-equivalent variants per hotspot
      via an OpenAI-compatible /v1/chat/completions endpoint, and keep the best eligible
      rewrite while leaving safe paragraphs untouched.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import extract_voice  # noqa: E402
import ppl_heatmap  # noqa: E402
import scan_ai  # noqa: E402
import verify_rewrite  # noqa: E402


def score_candidate(
    orig_text: str,
    candidate_text: str,
    mode: str = "academic",
    lang: str = "auto",
    backend: str = "stats",
    model: str | None = None,
    models: list[str] | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    voice_profile: dict[str, Any] | None = None,
    locked_terms: list[str] | None = None,
    is_markdown: bool = False,
    is_latex: bool = False,
) -> dict[str, Any]:
    """Evaluate a single candidate rewrite against hard guardrails and curvature/PPL objectives."""
    resolved_lang = scan_ai.detect_language(orig_text) if lang == "auto" else lang
    orig_prose = (
        scan_ai.strip_latex_to_prose(orig_text)
        if is_latex
        else (scan_ai.strip_markdown_to_prose(orig_text) if is_markdown else orig_text)
    )
    cand_prose = (
        scan_ai.strip_latex_to_prose(candidate_text)
        if is_latex
        else (scan_ai.strip_markdown_to_prose(candidate_text) if is_markdown else candidate_text)
    )

    rep = verify_rewrite.verify_pair(
        orig_raw=orig_text,
        orig_prose=orig_prose,
        rew_raw=candidate_text,
        rew_prose=cand_prose,
        is_markdown=is_markdown,
        is_latex=is_latex,
        mode=mode,
        lang=resolved_lang,
        locked_terms=locked_terms,
        voice_profile=voice_profile,
    )
    hm = ppl_heatmap.analyze_heatmap(
        cand_prose,
        backend=backend,
        model=model,
        models=models,
        base_url=base_url,
        api_key=api_key,
        mode=mode,
        lang=resolved_lang,
    )

    eligible = bool(rep["passed"])
    rc = rep["ai_risk_comparison"]
    hi_after = int(rc["high_issues"]["after"])
    med_after = int(rc["medium_issues"]["after"])
    cv_after = float(rc["burstiness_cv"]["after"])
    mean_score = float(hm["summary"]["mean"])
    mean_curv = hm["summary"].get("mean_curvature")

    target_cv = 0.45
    if voice_profile is not None:
        sl = voice_profile.get("sentence_length", {})
        if sl.get("cv"):
            target_cv = float(sl["cv"])

    sel_score = 100.0
    sel_score -= 50.0 * hi_after
    sel_score -= 5.0 * med_after
    if mean_curv is not None:
        sel_score -= 15.0 * float(mean_curv)
    else:
        sel_score += 0.5 * mean_score
    sel_score -= 10.0 * abs(cv_after - target_cv)

    va_score = None
    if "voice_alignment" in rep:
        va_score = float(rep["voice_alignment"]["alignment_score"])
        sel_score += 0.2 * va_score

    if not eligible:
        sel_score -= 1000.0

    return {
        "eligible": eligible,
        "selection_score": round(sel_score, 3),
        "high_issues_after": hi_after,
        "medium_issues_after": med_after,
        "burstiness_cv_after": cv_after,
        "mean_heatmap_score": mean_score,
        "mean_curvature": mean_curv,
        "voice_alignment_score": va_score,
        "verdict": rep["verdict"],
        "verification": rep,
    }


def select_best_candidate(
    orig_text: str,
    candidates: list[dict[str, str]],
    **score_kwargs: Any,
) -> dict[str, Any]:
    """Score all candidates and return the highest-ranked eligible rewrite."""
    scored: list[dict[str, Any]] = []
    for idx, cand in enumerate(candidates, start=1):
        cid = str(cand.get("id", f"cand_{idx}"))
        text = str(cand.get("text", ""))
        metrics = score_candidate(orig_text, text, **score_kwargs)
        scored.append({"id": cid, "text": text, **metrics})

    ranked = sorted(
        scored,
        key=lambda r: (1 if r["eligible"] else 0, r["selection_score"]),
        reverse=True,
    )
    eligible_count = sum(1 for r in ranked if r["eligible"])
    return {
        "best": ranked[0] if ranked else None,
        "eligible_count": eligible_count,
        "total_candidates": len(ranked),
        "candidates": ranked,
    }


def build_refinement_prompt(
    paragraph: str,
    issues: list[dict[str, Any]],
    mode: str,
    lang: str,
    voice_profile: dict[str, Any] | None = None,
    candidate_index: int = 1,
) -> str:
    """Create a targeted, guardrail-safe prompt variant for Best-of-N hotspot refinement."""
    issue_notes = "; ".join(f"{it.get('rule_id')}: {it.get('description')}" for it in issues[:5])
    if not issue_notes:
        issue_notes = "Reduce predictable phrasing while keeping natural domain register."

    strategies = [
        "Lead with the concrete observation or constraint before the mechanism.",
        "Reorder clauses to break 1-to-1 sentence mapping with the source.",
        "Alternate one detailed clause with one concise judgment (no fragments).",
        "Use direct domain verbs and mix natural passive/perfect voice where fitting.",
        "Replace template transitions with content handoff from the preceding claim.",
    ]
    strategy = strategies[(candidate_index - 1) % len(strategies)]
    voice_note = (
        f"\nVoice Target: {voice_profile['prompt_guidance']}"
        if voice_profile and voice_profile.get("prompt_guidance")
        else ""
    )

    return (
        f"You are editing a single {lang.upper()} paragraph in '{mode}' register.\n"
        f"Detected issues: {issue_notes}\n"
        f"Rewrite strategy (variant #{candidate_index}): {strategy}\n"
        "Hard rules:\n"
        "- Preserve EVERY number, percentage, unit, citation, acronym, formula, and negation exactly.\n"
        "- Do NOT invent facts, data, or citations. Do NOT escalate epistemic certainty.\n"
        "- Do NOT inject slang, contractions (in academic mode), or hyper-compressed headline-ese.\n"
        "- Return ONLY the rewritten paragraph text with no commentary or quotes."
        f"{voice_note}\n\n"
        f"Paragraph:\n{paragraph}"
    )


def _call_chat_completion(
    base_url: str,
    model: str,
    prompt: str,
    api_key: str | None = None,
    temperature: float = 0.85,
) -> str:
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        if not url.endswith("/v1"):
            url = url + "/v1"
        url = url + "/chat/completions"

    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(f"LLM completion endpoint failed ({url}): {exc}") from exc

    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("LLM endpoint returned no choices.")
    msg = choices[0].get("message") or {}
    return str(msg.get("content", "")).strip()


def _load_optional_inputs(
    terms_arg: str | None,
    terms_file: str | None,
    voice_path: str | None,
) -> tuple[list[str] | None, dict[str, Any] | None]:
    locked: list[str] = []
    if terms_arg:
        locked.extend(t.strip() for t in terms_arg.split(",") if t.strip())
    if terms_file:
        tf = Path(terms_file)
        if tf.exists():
            locked.extend(ln.strip() for ln in tf.read_text(encoding="utf-8").splitlines() if ln.strip())
    voice_profile = None
    if voice_path:
        voice_profile = json.loads(Path(voice_path).read_text(encoding="utf-8"))
    return (locked or None), voice_profile


def main() -> int:
    scan_ai.configure_stdio()
    parser = argparse.ArgumentParser(
        description="Curvature-guided Best-of-N local hotspot refiner for DeAI."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common_score_args(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--backend", choices=["stats", "hf", "openai", "auto"], default="stats")
        sp.add_argument("--model", help="Scoring model name for hf/openai")
        sp.add_argument("--models", help="Comma-separated ensemble scoring models")
        sp.add_argument("--base-url", help="Scoring endpoint URL for openai backend")
        sp.add_argument("--api-key", help="API key for openai scoring backend")
        sp.add_argument("--mode", choices=["auto", "academic", "technical", "general"], default="academic")
        sp.add_argument("--lang", choices=["auto", "zh", "en"], default="auto")
        sp.add_argument("--voice-profile", help="Path to voice_profile.json")
        sp.add_argument("--terms", help="Comma-separated locked domain terms")
        sp.add_argument("--terms-file", help="Newline-separated locked terms file")

    p_rank = sub.add_parser("rank", help="Rank pre-generated rewrite candidates from JSON.")
    p_rank.add_argument("original", help="Original text/file path")
    p_rank.add_argument("candidates_json", help="JSON list of {'id', 'text'} or plain strings")
    p_rank.add_argument("-o", "--output", help="Write best candidate text to path")
    p_rank.add_argument("--json", action="store_true")
    add_common_score_args(p_rank)

    p_auto = sub.add_parser("auto", help="Generate N candidates per HOT/HIGH paragraph via OpenAI-compatible LLM and pick the best.")
    p_auto.add_argument("input_file", help="Input .txt/.md/.tex file")
    p_auto.add_argument("-o", "--output", required=True, help="Output refined file path")
    p_auto.add_argument("--llm-url", required=True, help="OpenAI-compatible /v1/chat/completions base URL")
    p_auto.add_argument("--llm-model", required=True, help="Model name for candidate generation")
    p_auto.add_argument("--llm-api-key", help="API key for LLM endpoint (or set OPENAI_API_KEY)")
    p_auto.add_argument("--n", type=int, default=3, help="Number of candidates per hotspot paragraph (default: 3)")
    p_auto.add_argument("--json", action="store_true")
    add_common_score_args(p_auto)

    args = parser.parse_args()
    locked_terms, voice_profile = _load_optional_inputs(
        args.terms, args.terms_file, args.voice_profile
    )
    parsed_models = (
        [m.strip() for m in args.models.split(",") if m.strip()]
        if args.models
        else None
    )

    if args.command == "rank":
        orig_raw, _, orig_ext = scan_ai.load_document(args.original)
        raw_cands = json.loads(Path(args.candidates_json).read_text(encoding="utf-8"))
        candidates = [
            c if isinstance(c, dict) else {"id": f"cand_{i}", "text": str(c)}
            for i, c in enumerate(raw_cands, start=1)
        ]
        result = select_best_candidate(
            orig_raw,
            candidates,
            mode=args.mode,
            lang=args.lang,
            backend=args.backend,
            model=args.model,
            models=parsed_models,
            base_url=args.base_url,
            api_key=args.api_key or os.environ.get("OPENAI_API_KEY"),
            voice_profile=voice_profile,
            locked_terms=locked_terms,
            is_markdown=orig_ext in {".md", ".markdown", ".mdx"},
            is_latex=orig_ext == ".tex",
        )
        if args.output and result["best"] is not None:
            out_p = Path(args.output)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(result["best"]["text"], encoding="utf-8")
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            best = result["best"]
            if best is None:
                print("No candidates provided.")
                return 2
            print(
                f"Best: {best['id']} | eligible={best['eligible']} "
                f"score={best['selection_score']} | hi={best['high_issues_after']} "
                f"cv={best['burstiness_cv_after']} | verdict={best['verdict']}"
            )
            print(f"Eligible candidates: {result['eligible_count']}/{result['total_candidates']}")
        return 0 if result["eligible_count"] > 0 else 1

    if args.command == "auto":
        orig_raw, orig_prose, orig_ext = scan_ai.load_document(args.input_file)
        detected_lang = scan_ai.detect_language(orig_prose) if args.lang == "auto" else args.lang
        resolved_mode = scan_ai.infer_mode(orig_raw, args.mode)
        scan_res = scan_ai.analyze_text(orig_raw, prose_text=orig_prose, mode=resolved_mode, lang=detected_lang)
        hm_res = ppl_heatmap.analyze_heatmap(
            orig_prose,
            backend=args.backend,
            model=args.model,
            models=parsed_models,
            base_url=args.base_url,
            api_key=args.api_key or os.environ.get("OPENAI_API_KEY"),
            mode=resolved_mode,
            lang=detected_lang,
        )
        hot_paras = {
            p["paragraph"] for p in scan_res["paragraph_triage"] if p["risk"] == "high"
        } | {
            r["paragraph"] for r in hm_res["sentences"] if r.get("tier") == "hot"
        }

        paragraphs = scan_ai.split_paragraphs(orig_raw)
        llm_key = args.llm_api_key or os.environ.get("OPENAI_API_KEY")
        refined_paras: list[str] = []
        edits_summary: list[dict[str, Any]] = []

        for idx, para in enumerate(paragraphs, start=1):
            if idx not in hot_paras:
                refined_paras.append(para)
                continue
            p_issues = [it for it in scan_res["ai_tell_issues"] if it.get("paragraph") == idx]
            cands: list[dict[str, str]] = []
            for k in range(1, max(1, args.n) + 1):
                prompt = build_refinement_prompt(
                    para, p_issues, resolved_mode, detected_lang, voice_profile, candidate_index=k
                )
                temp = min(1.05, 0.7 + 0.1 * (k - 1))
                text = _call_chat_completion(args.llm_url, args.llm_model, prompt, api_key=llm_key, temperature=temp)
                cands.append({"id": f"p{idx}_c{k}", "text": text})

            sel = select_best_candidate(
                para,
                cands,
                mode=resolved_mode,
                lang=detected_lang,
                backend=args.backend,
                model=args.model,
                models=parsed_models,
                base_url=args.base_url,
                api_key=args.api_key or os.environ.get("OPENAI_API_KEY"),
                voice_profile=voice_profile,
                locked_terms=locked_terms,
                is_markdown=orig_ext in {".md", ".markdown", ".mdx"},
                is_latex=orig_ext == ".tex",
            )
            best = sel["best"]
            if best and best["eligible"]:
                refined_paras.append(best["text"])
                edits_summary.append({"paragraph": idx, "status": "refined", "chosen": best["id"], "score": best["selection_score"]})
            else:
                refined_paras.append(para)
                edits_summary.append({"paragraph": idx, "status": "kept_original_no_eligible_candidate"})

        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n\n".join(refined_paras), encoding="utf-8")
        summary = {"input": args.input_file, "output": args.output, "hot_paragraphs": sorted(hot_paras), "edits": edits_summary}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
