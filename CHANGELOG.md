# Changelog

All notable changes to **DeAI** will be documented in this file.

## [2.1.0] - 2026-12-26

### Added
- **Per-Sentence Perplexity & Predictability Hotspot Heatmap Plugin (`scripts/ppl_heatmap.py`)**:
  - Zero top-level dependencies with 4 backends: `hf` (local HuggingFace causal LM with exact cross-entropy PPL + GLTR Top-10 fraction), `openai` (any OpenAI-compatible `/v1/completions` server supporting `echo=True, logprobs=1`), `ollama` (with graceful fallback guidance), and `stats` (zero-dep conditional `zlib` compression-gain + 3-gram novelty + local tell proxy, explicitly labeled as non-neural proxy).
  - Supports terminal ASCII heatmaps, `--json`, and standalone color-coded `--html` reports with hover tooltips and prioritized hotspot tables.
- **Public Reproducible 10-Case Bilingual Benchmark Suite (`evals/cases/corpus.json`, `scripts/run_benchmark.py`, `evals/BENCHMARK_REPORT.md`)**:
  - 6 Chinese + 4 English cases (8 `SF` Should-Fix pairs + 2 `SNF` Should-Not-Fix human baselines), CI-gated via `python scripts/run_benchmark.py --check`.
  - Includes an anonymized Turnitin empirical case study (no fabricated third-party scores) and a community multi-detector benchmark submission protocol.

## [2.0.0] - 2026-12-14

### Added
- **Turnitin-Calibrated Anti-Compression & Anti-Paraphrase Engine (`SKILL.md`, `references/en-patterns.md`, `references/register-contracts.md`, `references/detector-principles.md`)**:
  - Prevents LLMs from hyper-compressing English academic/technical prose into headline-ese (`length delta < -12%`, `function_word_ratio < 0.23`), which triggers Turnitin's dual AI-generated + AI-paraphrased classifier.
  - Bans elevated LLM compression verbs (`governs`, `yields`, `traverses`, `seeds`, `evicts`, `dampens`, `exhausts`, `resides`, `conveys`) in favor of ordinary domain verbs, converts trailing `, <verb>ing` participial tails into explicit finite clauses, and restores natural voice/tense mixing (present perfect + procedural passive).
  - Documents Human-in-the-Loop final pass workflow for high-stakes Turnitin/CNKI submissions.
- **New Scanner & Verifier Detectors (`scripts/scan_ai.py`, `scripts/verify_rewrite.py`)**:
  - Added `en_telegraphic_compression`, `en_llm_compression_verbs`, `en_participial_ing_tails`, and `en_voice_monotony` diagnostics.
  - Added `en_over_compressed_rewrite` gate in `verify_rewrite.py` alongside `function_word_ratio` comparison.

### Fixed
- Fixed `_compile_word_list` boundary matching so hyphenated technical compounds (`super-loop`, `low-key-store`) never trigger colloquialism false positives.
- Removed `a lot of`, `lots of`, and `super` from the hard academic colloquialism failure list and raised English `long_limit` from 36 to 48 words to eliminate false positives on natural human engineering prose.

## [1.0.0] - 2026-12-11

### Added
- **Core Instruction Engine (`SKILL.md`)**: 4-level priority hierarchy (Fidelity > Register > Author Voice > Structural De-Templating), prompt-injection boundary, AIGC report risk triage, and 3-round closed-loop rewriting protocol.
- **Progressive-Disclosure Reference Library (`references/`)**:
  - `register-contracts.md`: Positive style targets, 3-column contrast benchmarks, and colloquialism blacklists for `academic`, `technical`, and `general` modes.
  - `protected-spans.md`: Pre-flight locking rules for citations, numbers, formulas, domain terminology, and Markdown/LaTeX AST.
  - `zh-patterns.md`: 20 Chinese AIGC patterns with repair-rotation matrices and keep-boundaries.
  - `en-patterns.md`: 20 English AIGC patterns integrating Kobak/Liang excess vocabulary and Wikipedia *Signs of AI writing*.
  - `academic-sections.md`: Chapter-specific restructuring blueprints for research papers and theses.
  - `detector-principles.md`: Technical mechanics and false-positive guardrails across CNKI 3.0, CQVIP, Turnitin, GPTZero, and token watermarks.
- **Zero-Dependency Python CLI Toolchain (`scripts/`)**:
  - `scan_ai.py`: Bilingual AST-aware scanner supporting `.txt`, `.md`, and `.docx` with paragraph risk triage and over-reduction alerts.
  - `verify_rewrite.py`: Automated before/after protected-span auditor, hallucination detector, structural edit-ratio calculator, and AI-tell diff verifier.
  - `validate_package.py`: Cross-agent manifest and link validator.
- **Evaluation & Multi-Agent Packaging**:
  - `evals/benchmark.md` (`SF` / `SNF` bidirectional test cases), `tests/test_deai.py`, `.github/workflows/ci.yml`, `.claude-plugin/`, `.cursor-plugin/`, `agents/openai.yaml`, and `package.json`.
