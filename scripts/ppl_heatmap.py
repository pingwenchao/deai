#!/usr/bin/env python3
"""
ppl_heatmap.py — Per-Sentence Perplexity & Predictability Hotspot Heatmap Plugin.

Zero top-level third-party dependencies (Python 3.9+ standard library only).
Supports 4 backends:
  - hf     : Local HuggingFace causal LM (lazy-imports torch & transformers).
             Exact token cross-entropy PPL + GLTR Top-10 token fraction.
  - openai : Any OpenAI-compatible /v1/completions server supporting echo+logprobs
             (llama.cpp server, vLLM, LM Studio, etc.) via stdlib urllib.
  - ollama : Local Ollama endpoint (/v1/completions). Exits gracefully with clear
             fallback guidance if the server does not return token_logprobs.
  - stats  : Zero-dependency conditional zlib compression-gain + 3-gram novelty +
             local AI-tell proxy predictability score (0-100, clearly labeled as
             proxy_predictability — NEVER misrepresented as neural PPL).
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import scan_ai  # noqa: E402


# ─── Core Math & Classification Helpers ─────────────────────────────────────

def compute_ppl_from_logprobs(logprobs: list[float]) -> float:
    """Compute perplexity exp(-mean(logprobs)), clamped to avoid float overflow."""
    if not logprobs:
        return 0.0
    mean_nll = -sum(logprobs) / len(logprobs)
    mean_nll = max(0.0, min(mean_nll, 20.0))
    return round(math.exp(mean_nll), 2)


def classify_ppl_tier(score: float, lang: str, is_proxy: bool = False) -> str:
    """Classify a sentence as 'hot' (most predictable/AI-like), 'warm', or 'safe'."""
    _ = lang  # reserved for future per-language calibration
    if is_proxy:
        if score <= 28.0:
            return "hot"
        if score <= 48.0:
            return "warm"
        return "safe"
    if score <= 15.0:
        return "hot"
    if score <= 32.0:
        return "warm"
    return "safe"


def compute_fast_detect_curvature(
    log_prob_rows: list[list[float]],
    target_indices: list[int],
) -> float:
    """
    Compute Fast-DetectGPT conditional probability curvature (Bao et al., ICLR 2024):
      d(x) = sum_t (log p(x_t | x_<t) - E[log p(. | x_<t)]) / sqrt(sum_t Var[log p(. | x_<t)])
    Higher positive curvature indicates text sits sharply above the model's expected log-prob (more AI-like).
    """
    if not log_prob_rows or len(log_prob_rows) != len(target_indices):
        return 0.0
    total_delta = 0.0
    total_var = 0.0
    for row, tgt in zip(log_prob_rows, target_indices):
        if not row or tgt < 0 or tgt >= len(row):
            continue
        probs = [math.exp(max(min(lp, 0.0), -80.0)) for lp in row]
        mean_lp = sum(p * lp for p, lp in zip(probs, row))
        var_lp = sum(p * ((lp - mean_lp) ** 2) for p, lp in zip(probs, row))
        total_delta += row[tgt] - mean_lp
        total_var += var_lp
    return round(total_delta / math.sqrt(max(total_var, 1e-8)), 3)


def classify_curvature_tier(curvature: float) -> str:
    """Classify Fast-DetectGPT conditional probability curvature tier."""
    if curvature >= 2.0:
        return "hot"
    if curvature >= 1.0:
        return "warm"
    return "safe"


def ensemble_sentence_rows(
    model_runs: list[tuple[str, list[dict[str, Any]]]],
    lang: str = "en",
) -> list[dict[str, Any]]:
    """
    Aggregate per-sentence scores & Fast-DetectGPT curvature across multiple models
    to reduce single-model overfitting:
      - Neural PPL scores: geometric mean exp(mean(log(max(s, 1e-6))))
      - Proxy scores: arithmetic mean
      - Curvature & GLTR Top-10 ratio: arithmetic mean
    """
    if not model_runs:
        return []
    if len(model_runs) == 1:
        return model_runs[0][1]

    min_len = min(len(rows) for _, rows in model_runs)
    merged: list[dict[str, Any]] = []
    for idx in range(min_len):
        base = dict(model_runs[0][1][idx])
        is_proxy = base.get("metric") == "proxy_predictability"
        scores: list[float] = []
        curvs: list[float] = []
        top10s: list[float] = []
        per_model: dict[str, dict[str, Any]] = {}

        for model_name, rows in model_runs:
            row = rows[idx]
            sc = float(row["score"])
            scores.append(sc)
            entry_info: dict[str, Any] = {"score": sc}
            if row.get("curvature") is not None:
                cv_val = float(row["curvature"])
                curvs.append(cv_val)
                entry_info["curvature"] = cv_val
            if row.get("top10_ratio") is not None:
                top10s.append(float(row["top10_ratio"]))
                entry_info["top10_ratio"] = float(row["top10_ratio"])
            per_model[model_name] = entry_info

        if is_proxy:
            agg_score = round(sum(scores) / len(scores), 2)
        else:
            agg_score = round(
                math.exp(sum(math.log(max(s, 1e-6)) for s in scores) / len(scores)), 2
            )

        base["score"] = agg_score
        base["tier"] = classify_ppl_tier(agg_score, lang, is_proxy=is_proxy)
        if curvs:
            avg_curv = round(sum(curvs) / len(curvs), 3)
            base["curvature"] = avg_curv
            base["curvature_tier"] = classify_curvature_tier(avg_curv)
        if top10s:
            base["top10_ratio"] = round(sum(top10s) / len(top10s), 3)
        base["per_model"] = per_model
        merged.append(base)

    return merged


def summarize_curve(sentence_rows: list[dict[str, Any]], top_k: int = 5) -> dict[str, Any]:
    """Summarize document-level score distribution and rank the lowest-score hotspots."""
    scores = [float(r["score"]) for r in sentence_rows if r.get("score") is not None]
    if not scores:
        return {
            "sentence_count": 0,
            "mean": 0.0,
            "std": 0.0,
            "cv": 0.0,
            "min": 0.0,
            "max": 0.0,
            "hot_count": 0,
            "warm_count": 0,
            "safe_count": 0,
            "mean_curvature": None,
            "top_hotspots": [],
        }

    mean_val = sum(scores) / len(scores)
    var_val = sum((x - mean_val) ** 2 for x in scores) / len(scores)
    std_val = var_val ** 0.5
    cv_val = std_val / max(mean_val, 1e-6)

    hot_cnt = sum(1 for r in sentence_rows if r.get("tier") == "hot")
    warm_cnt = sum(1 for r in sentence_rows if r.get("tier") == "warm")
    safe_cnt = sum(1 for r in sentence_rows if r.get("tier") == "safe")
    curvatures = [float(r["curvature"]) for r in sentence_rows if r.get("curvature") is not None]
    mean_curvature = round(sum(curvatures) / len(curvatures), 3) if curvatures else None

    ranked = sorted(sentence_rows, key=lambda r: float(r["score"]))
    top_hotspots = [
        {
            "rank": idx,
            "paragraph": r["paragraph"],
            "sentence_index": r["sentence_index"],
            "score": r["score"],
            "tier": r["tier"],
            "text": r["text"],
            **({"curvature": r["curvature"], "curvature_tier": r.get("curvature_tier")} if "curvature" in r else {}),
        }
        for idx, r in enumerate(ranked[:top_k], start=1)
    ]

    return {
        "sentence_count": len(scores),
        "mean": round(mean_val, 2),
        "std": round(std_val, 2),
        "cv": round(cv_val, 3),
        "min": round(min(scores), 2),
        "max": round(max(scores), 2),
        "hot_count": hot_cnt,
        "warm_count": warm_cnt,
        "safe_count": safe_cnt,
        "mean_curvature": mean_curvature,
        "top_hotspots": top_hotspots,
    }


def _locate_sentence_spans(full_text: str, sentences: list[str]) -> list[tuple[int, int]]:
    """Find sequential character (start, end) spans for each sentence in full_text."""
    spans: list[tuple[int, int]] = []
    cursor = 0
    for sent in sentences:
        pos = full_text.find(sent, cursor)
        if pos == -1:
            pos = full_text.find(sent)
        if pos == -1:
            spans.append((cursor, cursor))
            continue
        end = pos + len(sent)
        spans.append((pos, end))
        cursor = end
    return spans


def _extract_sentences_with_meta(prose: str, lang: str) -> list[dict[str, Any]]:
    """Split prose into paragraph-indexed sentence entries."""
    entries: list[dict[str, Any]] = []
    paragraphs = scan_ai.split_paragraphs(prose)
    global_idx = 0
    for p_idx, para in enumerate(paragraphs, start=1):
        sents = scan_ai.split_sentences(para, lang)
        for s_idx, sent in enumerate(sents, start=1):
            global_idx += 1
            entries.append(
                {
                    "global_index": global_idx,
                    "paragraph": p_idx,
                    "sentence_index": s_idx,
                    "text": sent,
                    "_para_text": para,
                }
            )
    return entries


# ─── OpenAI-Compatible Logprobs Parser (Pure, Unit-Testable) ────────────────

def parse_openai_completion_logprobs(
    payload: dict[str, Any],
    sentences: list[str],
    full_text: str,
    lang: str = "en",
) -> list[dict[str, Any]]:
    """Map an OpenAI-compatible /v1/completions logprobs payload to per-sentence PPL rows."""
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("Completion response contained no choices.")
    lp_obj = choices[0].get("logprobs") or {}
    token_logprobs = lp_obj.get("token_logprobs")
    text_offsets = lp_obj.get("text_offset")
    tokens = lp_obj.get("tokens") or []

    if not token_logprobs or not text_offsets:
        raise ValueError(
            "Completion response did not include 'token_logprobs' and 'text_offset'."
        )

    spans = _locate_sentence_spans(full_text, sentences)
    rows: list[dict[str, Any]] = []
    for idx, (sent, (s_start, s_end)) in enumerate(zip(sentences, spans), start=1):
        sent_lps: list[float] = []
        tok_count = 0
        for tok_idx, (lp, offset) in enumerate(zip(token_logprobs, text_offsets)):
            if lp is None:
                continue  # skip BOS token
            tok_text = tokens[tok_idx] if tok_idx < len(tokens) else ""
            tok_end = offset + max(len(tok_text), 1)
            if offset < s_end and tok_end > s_start:
                sent_lps.append(float(lp))
                tok_count += 1
        ppl = compute_ppl_from_logprobs(sent_lps) if sent_lps else 0.0
        tier = classify_ppl_tier(ppl, lang, is_proxy=False) if sent_lps else "safe"
        rows.append(
            {
                "global_index": idx,
                "paragraph": 1,
                "sentence_index": idx,
                "text": sent,
                "score": ppl,
                "metric": "ppl",
                "tier": tier,
                "token_count": tok_count,
            }
        )
    return rows


# ─── Backends ───────────────────────────────────────────────────────────────

def _run_stats_proxy_backend(
    entries: list[dict[str, Any]],
    prose: str,
    lang: str,
    mode: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Zero-dependency predictability proxy combining:
      1. Conditional zlib compression gain (marginal bytes vs standalone bytes)
      2. 3-gram novelty vs earlier document context
      3. Penalty for local AI tell hits from scan_ai.analyze_text()
    """
    scan_res = scan_ai.analyze_text(prose, prose_text=prose, mode=mode, lang=lang)
    para_tell_penalty: dict[int, float] = {}
    for issue in scan_res.get("ai_tell_issues", []):
        p_idx = issue.get("paragraph")
        if p_idx is None:
            continue
        penalty = 14.0 if issue.get("severity") == "high" else 7.0
        para_tell_penalty[p_idx] = para_tell_penalty.get(p_idx, 0.0) + penalty

    seen_ngrams: set[tuple[str, ...]] = set()
    para_context: dict[int, str] = {}
    rows: list[dict[str, Any]] = []

    for entry in entries:
        sent = entry["text"]
        p_idx = entry["paragraph"]
        prev_ctx = para_context.get(p_idx, "")

        # 1. Conditional zlib compression gain (0..1, higher = more surprising)
        sent_bytes = sent.encode("utf-8")
        standalone_len = max(len(zlib.compress(sent_bytes, level=6)) - 8, 1)
        if prev_ctx:
            ctx_bytes = prev_ctx.encode("utf-8")
            base_len = len(zlib.compress(ctx_bytes, level=6))
            joint_len = len(zlib.compress(ctx_bytes + b" " + sent_bytes, level=6))
            marginal = max(joint_len - base_len, 0)
            comp_ratio = min(max(marginal / standalone_len, 0.0), 1.0)
        else:
            # First sentence of paragraph: use raw compressibility (entropy density)
            comp_ratio = min(max(len(zlib.compress(sent_bytes, level=6)) / max(len(sent_bytes), 1), 0.0), 1.0)

        # 2. 3-gram novelty vs earlier sentences (0..1)
        if lang == "zh":
            seq = list(re.sub(r"\s+", "", sent))
        else:
            seq = re.findall(r"[a-z0-9']+", sent.lower())
        if len(seq) >= 3:
            sent_ngrams = {tuple(seq[i : i + 3]) for i in range(len(seq) - 2)}
            new_ngrams = sent_ngrams - seen_ngrams
            novelty = len(new_ngrams) / max(len(sent_ngrams), 1)
            seen_ngrams.update(sent_ngrams)
        else:
            novelty = 0.6

        # 3. Local AI tell penalty (capped at 35 pts per sentence)
        tell_pen = min(para_tell_penalty.get(p_idx, 0.0), 35.0)
        # Also penalize exact cliché match inside this sentence
        sent_scan = scan_ai.analyze_text(sent, prose_text=sent, mode=mode, lang=lang)
        sent_hi = sum(1 for x in sent_scan["ai_tell_issues"] if x["severity"] == "high")
        tell_pen = min(tell_pen * 0.4 + sent_hi * 18.0, 42.0)

        # Combine into 0-100 surprise index (lower = more predictable / AI-like)
        raw_surprise = (comp_ratio * 42.0 + novelty * 58.0) - tell_pen
        score = round(max(1.0, min(raw_surprise, 99.0)), 2)
        tier = classify_ppl_tier(score, lang, is_proxy=True)

        rows.append(
            {
                "global_index": entry["global_index"],
                "paragraph": p_idx,
                "sentence_index": entry["sentence_index"],
                "text": sent,
                "score": score,
                "metric": "proxy_predictability",
                "tier": tier,
                "compression_gain": round(comp_ratio, 3),
                "ngram_novelty": round(novelty, 3),
                "tell_penalty": round(tell_pen, 1),
            }
        )
        para_context[p_idx] = (prev_ctx + " " + sent).strip()

    meta = {
        "backend": "stats",
        "model": "zlib-ngram-scan-proxy",
        "metric_type": "proxy_predictability",
        "is_proxy": True,
        "note": (
            "Zero-dependency structural & compression-gain predictability proxy (0-100; lower = more predictable). "
            "NOT neural perplexity. Use --backend hf or --backend openai for true token-level PPL."
        ),
    }
    return rows, meta


def _run_openai_compat_backend(
    entries: list[dict[str, Any]],
    prose: str,
    lang: str,
    base_url: str,
    model: str,
    api_key: str | None,
    backend_name: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Query an OpenAI-compatible /v1/completions endpoint with echo=True, logprobs=1."""
    url = base_url.rstrip("/")
    if not url.endswith("/completions"):
        if not url.endswith("/v1"):
            url = url + "/v1"
        url = url + "/completions"

    body = json.dumps(
        {
            "model": model,
            "prompt": prose,
            "max_tokens": 0,
            "echo": True,
            "logprobs": 1,
            "temperature": 0,
        }
    ).encode("utf-8")

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        if backend_name == "ollama":
            raise RuntimeError(
                f"Could not reach Ollama at {url}: {exc}. "
                "Start Ollama or use --backend hf --model Qwen/Qwen2.5-0.5B, "
                "--backend openai (llama.cpp/vLLM), or --backend stats."
            ) from exc
        raise RuntimeError(f"OpenAI-compatible endpoint failed ({url}): {exc}") from exc

    try:
        parsed_rows = parse_openai_completion_logprobs(
            payload,
            [e["text"] for e in entries],
            prose,
            lang=lang,
        )
    except ValueError as exc:
        if backend_name == "ollama":
            raise RuntimeError(
                f"Ollama did not return token_logprobs ({exc}). "
                "Ollama's /v1/completions endpoint often omits echo logprobs; "
                "use --backend hf --model Qwen/Qwen2.5-0.5B, --backend openai (llama.cpp/vLLM), "
                "or zero-dependency --backend stats."
            ) from exc
        raise

    # Restore paragraph & sentence indices from original entries
    for row, entry in zip(parsed_rows, entries):
        row["paragraph"] = entry["paragraph"]
        row["sentence_index"] = entry["sentence_index"]

    meta = {
        "backend": backend_name,
        "model": model,
        "endpoint": url,
        "metric_type": "neural_perplexity",
        "is_proxy": False,
    }
    return parsed_rows, meta


def _run_hf_backend(
    entries: list[dict[str, Any]],
    lang: str,
    model_name: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Score per-sentence PPL and GLTR Top-10 fraction using a local HuggingFace causal LM."""
    try:
        import torch  # type: ignore
        from transformers import AutoModelForCausalLM, AutoTokenizer  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Local HuggingFace backend requires optional dependencies. Install them with:\n"
            "  pip install torch transformers\n"
            "Or run with zero dependencies using: --backend stats"
        ) from exc

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForCausalLM.from_pretrained(model_name)
    model.eval()

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)

    para_history: dict[int, list[int]] = {}
    rows: list[dict[str, Any]] = []
    max_ctx = 512

    with torch.no_grad():
        for entry in entries:
            sent = entry["text"]
            p_idx = entry["paragraph"]
            sent_ids = tokenizer.encode(sent, add_special_tokens=False)
            if not sent_ids:
                continue

            prev_ids = para_history.get(p_idx, [])[-max_ctx:]
            if not prev_ids and tokenizer.bos_token_id is not None:
                prev_ids = [tokenizer.bos_token_id]

            input_ids = prev_ids + sent_ids
            if len(input_ids) < 2:
                para_history[p_idx] = (prev_ids + sent_ids)[-max_ctx:]
                continue

            tensor = torch.tensor([input_ids], dtype=torch.long, device=device)
            logits = model(tensor).logits[0]  # [seq_len, vocab]
            log_probs = torch.log_softmax(logits[:-1, :], dim=-1)
            probs = log_probs.exp()
            mean_lp = (probs * log_probs).sum(dim=-1)
            var_lp = (probs * (log_probs - mean_lp.unsqueeze(-1)) ** 2).sum(dim=-1)
            targets = tensor[0, 1:]

            # Score only the tokens belonging to the current sentence
            start_pos = max(len(prev_ids) - 1, 0)
            sent_log_probs: list[float] = []
            top10_hits = 0
            delta_sum = 0.0
            var_sum = 0.0

            for pos in range(start_pos, len(targets)):
                tgt = targets[pos]
                lp = float(log_probs[pos, tgt].item())
                sent_log_probs.append(lp)
                delta_sum += lp - float(mean_lp[pos].item())
                var_sum += float(var_lp[pos].item())
                top10 = torch.topk(log_probs[pos], k=min(10, log_probs.shape[-1])).indices
                if bool((top10 == tgt).any().item()):
                    top10_hits += 1

            ppl = compute_ppl_from_logprobs(sent_log_probs)
            top10_ratio = round(top10_hits / max(len(sent_log_probs), 1), 3)
            curvature = round(delta_sum / math.sqrt(max(var_sum, 1e-8)), 3)
            curvature_tier = classify_curvature_tier(curvature)
            tier = classify_ppl_tier(ppl, lang, is_proxy=False)

            rows.append(
                {
                    "global_index": entry["global_index"],
                    "paragraph": p_idx,
                    "sentence_index": entry["sentence_index"],
                    "text": sent,
                    "score": ppl,
                    "metric": "ppl",
                    "top10_ratio": top10_ratio,
                    "curvature": curvature,
                    "curvature_tier": curvature_tier,
                    "tier": tier,
                    "token_count": len(sent_log_probs),
                }
            )
            para_history[p_idx] = (prev_ids + sent_ids)[-max_ctx:]

    meta = {
        "backend": "hf",
        "model": model_name,
        "metric_type": "neural_perplexity",
        "is_proxy": False,
        "device": device,
    }
    return rows, meta


# ─── Main Orchestrator ──────────────────────────────────────────────────────

def analyze_heatmap(
    prose: str,
    backend: str = "auto",
    model: str | None = None,
    models: list[str] | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    mode: str = "auto",
    lang: str = "auto",
    top_k: int = 5,
) -> dict[str, Any]:
    detected_lang = scan_ai.detect_language(prose) if lang == "auto" else lang
    resolved_mode = scan_ai.infer_mode(prose, mode)
    entries = _extract_sentences_with_meta(prose, detected_lang)

    model_list: list[str] = []
    if models:
        model_list = [m.strip() for m in models if m.strip()]
    elif model and "," in model:
        model_list = [m.strip() for m in model.split(",") if m.strip()]
    elif model:
        model_list = [model.strip()]

    chosen = backend
    if chosen == "auto":
        # Prefer local HF only if torch+transformers are already installed; else zero-dep stats proxy
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
            chosen = "hf"
        except ImportError:
            chosen = "stats"

    if chosen == "stats":
        rows, meta = _run_stats_proxy_backend(entries, prose, detected_lang, resolved_mode)
    elif chosen == "hf":
        default_model = "Qwen/Qwen2.5-0.5B" if detected_lang == "zh" else "gpt2"
        targets = model_list or [default_model]
        if len(targets) > 1:
            runs = []
            last_meta: dict[str, Any] = {}
            for m_name in targets:
                m_rows, last_meta = _run_hf_backend(entries, detected_lang, m_name)
                runs.append((m_name, m_rows))
            rows = ensemble_sentence_rows(runs, lang=detected_lang)
            meta = {
                **last_meta,
                "backend": "hf-ensemble",
                "model": ", ".join(targets),
                "ensemble_models": targets,
            }
        else:
            rows, meta = _run_hf_backend(entries, detected_lang, targets[0])
    elif chosen == "openai":
        endpoint = base_url or "http://localhost:8080/v1"
        resolved_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY")
        targets = model_list or ["default"]
        if len(targets) > 1:
            runs = []
            last_meta = {}
            for m_name in targets:
                m_rows, last_meta = _run_openai_compat_backend(
                    entries, prose, detected_lang, endpoint, m_name, resolved_key, "openai"
                )
                runs.append((m_name, m_rows))
            rows = ensemble_sentence_rows(runs, lang=detected_lang)
            meta = {
                **last_meta,
                "backend": "openai-ensemble",
                "model": ", ".join(targets),
                "ensemble_models": targets,
            }
        else:
            rows, meta = _run_openai_compat_backend(
                entries, prose, detected_lang, endpoint, targets[0], resolved_key, "openai"
            )
    elif chosen == "ollama":
        endpoint = base_url or "http://localhost:11434"
        target_model = model_list[0] if model_list else "qwen2.5:0.5b"
        rows, meta = _run_openai_compat_backend(
            entries, prose, detected_lang, endpoint, target_model, api_key, "ollama"
        )
    else:
        raise ValueError(f"Unsupported backend: {backend}")

    summary = summarize_curve(rows, top_k=top_k)
    return {
        "meta": meta,
        "language": detected_lang,
        "mode": resolved_mode,
        "summary": summary,
        "sentences": rows,
    }


# ─── Terminal & Standalone HTML Formatters ──────────────────────────────────

def format_terminal_heatmap(report: dict[str, Any]) -> str:
    meta = report["meta"]
    s = report["summary"]
    label = "Predictability Proxy (0-100)" if meta["is_proxy"] else "Perplexity (PPL)"
    lines = [
        "=" * 72,
        "  DeAI Sentence Heatmap Report",
        "=" * 72,
        f"Backend  : {meta['backend']} ({meta['model']}) | Metric : {meta['metric_type']}",
        f"Language : {report['language'].upper()} | Mode : {report['mode']} | Sentences : {s['sentence_count']}",
        f"{label}: mean={s['mean']}  std={s['std']}  CV={s['cv']}  min={s['min']}  max={s['max']}",
        f"Tiers    : HOT={s['hot_count']}  WARM={s['warm_count']}  SAFE={s['safe_count']}"
        + (f"  | Mean Curvature={s['mean_curvature']}" if s.get("mean_curvature") is not None else ""),
    ]
    if meta.get("is_proxy"):
        lines.append("Note     : Zero-dep proxy score (lower = more predictable). NOT neural PPL.")
    lines.append("-" * 72)

    tier_badge = {"hot": "[HOT ]", "warm": "[WARM]", "safe": "[SAFE]"}
    for row in report["sentences"]:
        badge = tier_badge.get(row["tier"], "[????]")
        extra = f" top10={row['top10_ratio']}" if "top10_ratio" in row else ""
        if "curvature" in row:
            extra += f" curv={row['curvature']:+.2f}"
        preview = row["text"]
        if len(preview) > 88:
            preview = preview[:85] + "..."
        lines.append(f"{badge} P{row['paragraph']}S{row['sentence_index']} ({row['score']:6.2f}{extra})  {preview}")

    if s["top_hotspots"]:
        lines.append("-" * 72)
        lines.append("Priority Rewrite Hotspots (Most Predictable First):")
        for hs in s["top_hotspots"]:
            lines.append(
                f"  #{hs['rank']} [P{hs['paragraph']}S{hs['sentence_index']} | {hs['tier'].upper()} | {hs['score']}] "
                f"{hs['text']}"
            )
    lines.append("=" * 72)
    return "\n".join(lines)


def render_html_heatmap(report: dict[str, Any]) -> str:
    meta = report["meta"]
    s = report["summary"]
    is_proxy = meta.get("is_proxy", False)
    metric_label = "Proxy Surprise (0–100, lower = more predictable)" if is_proxy else "Neural Perplexity (lower = more predictable)"
    badge_note = (
        '<div class="notice">Zero-dependency structural &amp; compression-gain proxy score '
        '(<strong>NOT</strong> neural perplexity). Run with <code>--backend hf</code> or '
        '<code>--backend openai</code> for token-level PPL.</div>'
        if is_proxy
        else ""
    )

    paras_html: dict[int, list[str]] = {}
    for row in report["sentences"]:
        tier = row["tier"]
        extra = f" | GLTR top-10: {row['top10_ratio']}" if "top10_ratio" in row else ""
        if "curvature" in row:
            extra += f" | Fast-DetectGPT curv: {row['curvature']:+.3f} ({row.get('curvature_tier', '')})"
        tooltip = html_lib.escape(
            f"P{row['paragraph']}S{row['sentence_index']} | {row['metric']}={row['score']} | {tier.upper()}{extra}"
        )
        sent_esc = html_lib.escape(row["text"])
        span = f'<span class="sent {tier}" title="{tooltip}">{sent_esc}</span>'
        paras_html.setdefault(row["paragraph"], []).append(span)

    body_blocks = []
    for p_idx in sorted(paras_html):
        body_blocks.append(f'<p><span class="pnum">P{p_idx}</span> {" ".join(paras_html[p_idx])}</p>')

    hotspot_rows = []
    for hs in s["top_hotspots"]:
        hotspot_rows.append(
            f'<tr><td>#{hs["rank"]}</td><td>P{hs["paragraph"]}S{hs["sentence_index"]}</td>'
            f'<td><span class="pill {hs["tier"]}">{hs["tier"].upper()}</span></td>'
            f'<td>{hs["score"]}</td><td>{html_lib.escape(hs["text"])}</td></tr>'
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>DeAI Sentence Heatmap Report</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; max-width: 960px; margin: 2rem auto; padding: 0 1.2rem; color: #1e293b; background: #f8fafc; line-height: 1.75; }}
  h1 {{ margin-bottom: 0.25rem; font-size: 1.5rem; }}
  .sub {{ color: #475569; font-size: 0.9rem; margin-bottom: 1rem; }}
  .notice {{ background: #fef3c7; border-left: 4px solid #d97706; padding: 0.65rem 1rem; border-radius: 6px; margin-bottom: 1.2rem; font-size: 0.88rem; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 0.75rem; margin-bottom: 1.5rem; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.75rem 1rem; }}
  .card .k {{ font-size: 0.75rem; color: #64748b; text-transform: uppercase; }}
  .card .v {{ font-size: 1.35rem; font-weight: 700; margin-top: 0.15rem; }}
  .prose {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 1.2rem 1.4rem; margin-bottom: 1.5rem; }}
  .pnum {{ font-size: 0.72rem; font-weight: 700; color: #64748b; margin-right: 0.45rem; }}
  .sent {{ padding: 0.1rem 0.25rem; border-radius: 4px; cursor: help; }}
  .sent.hot {{ background: #fecaca; border-bottom: 2px solid #dc2626; }}
  .sent.warm {{ background: #fef08a; border-bottom: 2px solid #ca8a04; }}
  .sent.safe {{ background: #dcfce7; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; font-size: 0.9rem; }}
  th, td {{ padding: 0.6rem 0.75rem; border-bottom: 1px solid #e2e8f0; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; font-size: 0.78rem; text-transform: uppercase; color: #475569; }}
  .pill {{ padding: 0.15rem 0.45rem; border-radius: 999px; font-size: 0.72rem; font-weight: 700; }}
  .pill.hot {{ background: #fee2e2; color: #991b1b; }}
  .pill.warm {{ background: #fef9c3; color: #854d0e; }}
  .pill.safe {{ background: #dcfce7; color: #166534; }}
</style>
</head>
<body>
  <h1>DeAI Sentence Predictability Heatmap</h1>
  <div class="sub">Backend: <strong>{html_lib.escape(meta['backend'])}</strong> ({html_lib.escape(meta['model'])}) &middot; Metric: {html_lib.escape(metric_label)}</div>
  {badge_note}
  <div class="cards">
    <div class="card"><div class="k">Mean</div><div class="v">{s['mean']}</div></div>
    <div class="card"><div class="k">Score CV</div><div class="v">{s['cv']}</div></div>
    <div class="card"><div class="k">Hot (Edit First)</div><div class="v" style="color:#dc2626">{s['hot_count']}</div></div>
    <div class="card"><div class="k">Warm</div><div class="v" style="color:#ca8a04">{s['warm_count']}</div></div>
    <div class="card"><div class="k">Safe</div><div class="v" style="color:#16a34a">{s['safe_count']}</div></div>
    {f'<div class="card"><div class="k">Mean Curvature</div><div class="v">{s["mean_curvature"]:+.3f}</div></div>' if s.get("mean_curvature") is not None else ""}
  </div>
  <div class="prose">
    {''.join(body_blocks)}
  </div>
  <h2>Priority Rewrite Hotspots</h2>
  <table>
    <thead><tr><th>Rank</th><th>Pos</th><th>Tier</th><th>Score</th><th>Sentence</th></tr></thead>
    <tbody>{''.join(hotspot_rows)}</tbody>
  </table>
</body>
</html>
"""


def main() -> int:
    scan_ai.configure_stdio()
    parser = argparse.ArgumentParser(
        description="Per-sentence perplexity & predictability hotspot heatmap plugin for DeAI."
    )
    parser.add_argument("positional_file", nargs="?", help="Path to .txt, .md, .tex, or .docx file")
    parser.add_argument("--file", "-f", dest="opt_file", help="Path to .txt, .md, .tex, or .docx file")
    parser.add_argument("--text", "-t", help="Inline text string to analyze")
    parser.add_argument(
        "--backend",
        choices=["auto", "hf", "openai", "ollama", "stats"],
        default="auto",
        help="Scoring backend (default: auto -> hf if installed, else zero-dep stats proxy)",
    )
    parser.add_argument("--model", help="Model name (or comma-separated ensemble) for hf/openai/ollama backend")
    parser.add_argument("--models", help="Comma-separated model list for multi-model ensemble curvature (e.g., gpt2,Qwen/Qwen2.5-0.5B)")
    parser.add_argument("--base-url", help="Endpoint URL for openai or ollama backend")
    parser.add_argument("--api-key", help="API key for openai backend (or set OPENAI_API_KEY)")
    parser.add_argument(
        "--mode",
        choices=["auto", "academic", "technical", "general"],
        default="auto",
        help="Register mode for local tell penalty inside stats backend",
    )
    parser.add_argument(
        "--lang",
        choices=["auto", "zh", "en"],
        default="auto",
        help="Language override (default: auto)",
    )
    parser.add_argument("--top-k", type=int, default=5, help="Number of priority hotspots to list")
    parser.add_argument("--html", dest="html_out", help="Write standalone visual HTML heatmap to path")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()

    target_file = args.opt_file or args.positional_file
    if target_file:
        try:
            _, prose_text, _ = scan_ai.load_document(target_file)
        except Exception as exc:
            print(f"Error loading file: {exc}", file=sys.stderr)
            return 2
    elif args.text is not None:
        prose_text = scan_ai.strip_markdown_to_prose(args.text)
    elif not sys.stdin.isatty():
        prose_text = scan_ai.strip_markdown_to_prose(sys.stdin.read())
    else:
        parser.print_help()
        return 2

    try:
        parsed_models = (
            [m.strip() for m in args.models.split(",") if m.strip()]
            if args.models
            else None
        )
        report = analyze_heatmap(
            prose=prose_text,
            backend=args.backend,
            model=args.model,
            models=parsed_models,
            base_url=args.base_url,
            api_key=args.api_key,
            mode=args.mode,
            lang=args.lang,
            top_k=args.top_k,
        )
    except Exception as exc:
        print(f"Error computing heatmap: {exc}", file=sys.stderr)
        return 2

    if args.html_out:
        out_path = Path(args.html_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_html_heatmap(report), encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_terminal_heatmap(report))
        if args.html_out:
            print(f"HTML heatmap written to: {args.html_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
