# DeAI — Bilingual AIGC Rate Reducer & Prose Humanizer Skill

[简体中文](./README.md) | **English**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Version](https://img.shields.io/badge/version-3.0.0-informational.svg)](./CHANGELOG.md)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B%20(Zero%20Deps)-success.svg)](./scripts/scan_ai.py)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-Claude%20%7C%20Codex%20%7C%20Cursor%20%7C%20Antigravity-purple.svg)](./SKILL.md)

**DeAI** is an open-source Agent Skill that reduces AIGC detection rates and removes AI writing patterns across **English and Chinese** prose—built for Claude Code, OpenAI Codex, Antigravity, Cursor, Windsurf, Gemini CLI, and any agent supporting `SKILL.md`.

Unlike prompt-only humanizers that accidentally inject slang into research papers or silently drop citations and metrics, DeAI pairs **multi-register style contracts** (`academic`, `technical`, `general`) with a **zero-dependency Python diagnostic & before/after verification toolchain** supporting `.txt`, `.md` (AST-aware), and `.docx` out of the box.

---

## Visual Previews

| Sentence Predictability Heatmap (`ppl_heatmap.py --html`) | Side-by-Side Verification Diff (`verify_rewrite.py --html`) |
| :---: | :---: |
| ![Sentence Predictability Heatmap](./assets/ppl-heatmap-preview.png) | ![Side-by-Side Verification Diff](./assets/verify-diff-preview.png) |

---

## Before & After

> **Before (AI-generated academic/technical draft):**
> Let's dive in! In the rapidly evolving landscape of distributed storage, RocksDB serves as a pivotal engine. It's not just a key-value store; it's a testament to meticulous engineering, showcasing seamless compaction and underscoring a 23% latency reduction [12] across 128 threads. Let that sink in.

> **After (DeAI — `--mode technical` / `academic`):**
> RocksDB is an embedded key-value store built on log-structured merge trees. Background compaction cuts tail latency by 23% [12] across 128 concurrent threads without blocking foreground reads.

---

## Key Differentiators

1. **Multi-Register Contracts & Anti-Compression Guardrails (Turnitin-Calibrated)**
   - Enforces distinct guardrails for **`academic`** (SCI/Turnitin/CNKI/CQVIP — zero contractions, zero colloquial drift, unified terminology, mixed present-perfect/passive voice, and **anti-hyper-compression** so rewrites keep natural function-word scaffolding instead of triggering Turnitin's AI-paraphrase classifier), **`technical`** (engineering docs & PRs — decision-first, 100% code/CLI/link AST preservation), and **`general`** (essays & blogs — voice-sample calibration).
2. **Zero Hallucination & Protected-Span Locking**
   - Never invents fake dataset breakdowns, lab anomalies, or citations to "sound human." Preserves epistemic certainty (`may` never becomes `proves`; correlation never becomes causation).
3. **Zero-Dependency Full-Pipeline CLI Toolchain + Interactive `--hitl` Workflow (`scripts/`)**
   - `scan_ai.py`: AST-aware extraction for `.md`, **multi-file `.tex` projects** (`\input`/`\include`), `.docx` (**body, tables & footnotes**), and **directory batch scanning**; sliding-window hotspots, Chinese implicit statistics, English compression/voice signals, and over-reduction alarms.
   - `verify_rewrite.py`: Enforces **zero dropped/hallucinated numbers & citations**, **Markdown/LaTeX AST preservation**, **epistemic certainty / negation / numeric bound gates**, **automatic domain terminology & acronym lock** (`--terms`), optional **author voice alignment** (`--voice-profile`), and standalone **side-by-side HTML diff reports** (`--html`).
   - `ppl_heatmap.py`: Per-sentence perplexity & **Fast-DetectGPT curvature** heatmap with **multi-model ensembling** (`--models`) across `hf` / `openai` / `ollama` / zero-dep `stats`.
   - `extract_voice.py`: Extracts quantitative author style profiles (`voice_profile.json`) from genuine writing samples.
   - `refine_hotspots.py`: Curvature-guided **Best-of-N** local hotspot selector (`rank`) and OpenAI-compatible auto-refiner (`auto`).
   - `docx_patch.py`: Lossless `.docx` patcher emitting native **Word Track Changes** (`<w:del>/<w:ins>`) across body paragraphs, `<w:tbl>` table cells, and `word/footnotes.xml`.
   - `build_release_zip.py`: Packages clean upload-ready skill ZIP archives for Claude Desktop / Antigravity / Codex.

---

## Installation

Install directly for your preferred Agent platform:

### Universal (`npx skills`)
```bash
npx skills add pingwenchao/deai --global --agent '*'
```

### Claude Code
```text
/plugin marketplace add pingwenchao/deai
/plugin install deai@deai
```

### Antigravity / Codex / Cursor / pi
```bash
# Antigravity (Global)
git clone https://github.com/pingwenchao/deai.git ~/.gemini/config/skills/deai

# OpenAI Codex
git clone https://github.com/pingwenchao/deai.git ~/.agents/skills/deai

# Cursor
git clone https://github.com/pingwenchao/deai.git ~/.cursor/skills/deai

# pi
pi install git:github.com/pingwenchao/deai
```

---

## Standalone CLI Usage

```bash
# 1. Scan a single file (.txt/.md/.tex/.docx), multi-file LaTeX project, or directory
python scripts/scan_ai.py main.tex --mode academic
python scripts/scan_ai.py ./sections/ --mode academic

# 2. Extract author voice profile & verify rewrite (AST + epistemic + term lock + voice + HTML diff)
python scripts/extract_voice.py author_sample.docx -o voice_profile.json
python scripts/verify_rewrite.py original.md rewritten.md --mode academic --terms "FreeRTOS,WoT" --voice-profile voice_profile.json --html diff.html

# 3. Pinpoint hotspots with single or multi-model ensemble Fast-DetectGPT curvature
python scripts/ppl_heatmap.py manuscript.md --mode academic --html heatmap.html
python scripts/ppl_heatmap.py manuscript.md --backend hf --models gpt2,Qwen/Qwen2.5-0.5B --html heatmap.html

# 4. Best-of-N curvature-guided hotspot refinement (rank or auto via OpenAI-compatible LLM)
python scripts/refine_hotspots.py rank original.md candidates.json --mode academic --voice-profile voice_profile.json

# 5. Lossless .docx Word Track Changes round-trip (body + tables + footnotes)
python scripts/docx_patch.py extract manuscript.docx -o paras.json
python scripts/docx_patch.py apply manuscript.docx patches.json -o manuscript_deai.docx --track-changes --verify --mode academic

# 6. Build release ZIP, run reproducible benchmark gate, manifest validation & unit tests
python scripts/build_release_zip.py
python scripts/run_benchmark.py --check --markdown
python scripts/validate_package.py
python -m unittest discover -s tests -v
```

---

## Reproducible Benchmark Summary

Full per-case results, anonymized Turnitin case study, and community multi-detector submission protocol: [evals/BENCHMARK_REPORT.md](./evals/BENCHMARK_REPORT.md).

| Metric (10 cases: 8 SF + 2 SNF) | Value |
| :--- | :---: |
| SF High-Tell Elimination Rate | **100.0%** |
| Protected-Span Fidelity Rate | **100.0%** |
| Zero-Hallucination Rate | **100.0%** |
| Over-Reduction Violation Rate | **0.0%** (0/8) |
| SNF False-Positive Rate | **0.0%** (0/2) |
| Mean SF Sequence Edit / 3-gram Novelty | 66.3% / 86.5% |
| Mean SF EN Function-Word Ratio | `0.271` |

---

## Empirical & Community References

- Wikipedia WikiProject AI Cleanup, [*Signs of AI writing*](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing)
- Kobak et al. (2024), [*Delving into ChatGPT usage in academic writing through excess vocabulary*](https://arxiv.org/abs/2406.07016)
- Liang et al. (2024), [*Mapping the Increasing Use of LLMs in Scientific Papers*](https://arxiv.org/abs/2404.01268)
- El Attar et al. (2026), [*A Systematic Analysis of Linguistic Features in AI-Generated English Text Detection Across Domains and Models*](https://arxiv.org/abs/2606.04177)
- Open-source flagship references: [blader/humanizer](https://github.com/blader/humanizer), [op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh)

## License

[MIT](./LICENSE)
