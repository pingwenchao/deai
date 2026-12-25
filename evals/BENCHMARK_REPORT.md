# DeAI Public Reproducible Benchmark Report (`v2.1.0`)

> **Transparency Principle**: Every local metric below is deterministically reproducible with zero external dependencies and zero fabricated third-party scores. External detector results are reported **only** where actually measured; unmeasured cells are explicitly marked `Pending`.

---

## 1. Automated Local Reproducible Benchmark (10 Bilingual Cases)

Reproduce locally in one command:

```bash
python scripts/run_benchmark.py --check --markdown
```

Corpus: [evals/cases/corpus.json](./cases/corpus.json) (6 Chinese + 4 English; 8 `SF` Should-Fix pairs + 2 `SNF` Should-Not-Fix human baselines covering `academic`, `technical`, and `general` modes; zero personal data).

### Aggregate Summary

| Metric | Value |
| :--- | :---: |
| Corpus Version / Cases | `v2.1.0` / 10/10 Passed (8 SF + 2 SNF) |
| SF High-Tell Elimination Rate | **100.0%** |
| Protected-Span Fidelity Rate | **100.0%** |
| Zero-Hallucination Rate | **100.0%** |
| Over-Reduction Violation Rate | **0.0%** (0/8) |
| SNF False-Positive Rate | **0.0%** (0/2) |
| Mean SF Sequence Edit Ratio | 66.3% |
| Mean SF 3-gram Novelty | 86.5% |
| Mean SF EN Function-Word Ratio | `0.271` |

### Per-Case Results

| Case ID | Kind | Lang / Mode | Risk (B→A) | High (B→A) | Edit / 3g | Len Δ | EN FWR | Proxy (B→A) | Spans | Gate |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `zh_acad_cv` | SF | ZH / `academic` | HIGH→MEDIUM | 3→0 | 56.1% / 76.8% | -17.6% | — | 71.83→94.19 | OK | **PASS** |
| `zh_acad_materials` | SF | ZH / `academic` | HIGH→LOW | 1→0 | 56.2% / 84.8% | -9.9% | — | 65.69→94.08 | OK | **PASS** |
| `zh_acad_lit_review` | SF | ZH / `academic` | HIGH→LOW | 1→0 | 67.3% / 84.8% | +21.3% | — | 79.47→93.64 | OK | **PASS** |
| `zh_tech_arch` | SF | ZH / `technical` | HIGH→LOW | 2→0 | 73.2% / 88.9% | -43.0% | — | 87.42→93.31 | OK | **PASS** |
| `zh_gen_essay` | SF | ZH / `general` | HIGH→LOW | 1→0 | 73.3% / 92.6% | -31.0% | — | 80.8→98.83 | OK | **PASS** |
| `en_acad_embedded_rtos` | SF | EN / `academic` | MEDIUM→LOW | 0→0 | 48.1% / 67.1% | +0.0% | `0.252` | 90.16→89.57 | OK | **PASS** |
| `en_acad_nlp_abstract` | SF | EN / `academic` | HIGH→LOW | 2→0 | 87.6% / 100.0% | +1.8% | `0.293` | 53.12→89.79 | OK | **PASS** |
| `en_tech_storage` | SF | EN / `technical` | HIGH→LOW | 3→0 | 68.6% / 97.4% | -25.0% | `0.267` | 63.68→91.48 | OK | **PASS** |
| `zh_snf_human_methods` | SNF | ZH / `academic` | LOW→LOW | 0→0 | 0.0% / 0.0% | +0.0% | — | 97.14→97.14 | OK | **PASS** |
| `en_snf_human_empirical` | SNF | EN / `academic` | LOW→LOW | 0→0 | 0.0% / 0.0% | +0.0% | `0.247` | 89.34→89.34 | OK | **PASS** |

> **Note on `Proxy (B→A)`**: `ppl_heatmap.py --backend stats` outputs a zero-dependency conditional `zlib` compression-gain + 3-gram novelty + local AI-tell predictability index (0–100; **lower = more predictable/templated**, **higher = more varied/surprising**). It is **not** neural perplexity. For token-level neural PPL and GLTR Top-10 fractions, run `scripts/ppl_heatmap.py --backend hf` (or `--backend openai`).

---

## 2. Real External Detector Case Study (Turnitin — Anonymized Embedded Systems Report)

Measured on an anonymized 7-section English embedded systems engineering report (ESP32 FreeRTOS + MPU-6050 + MQTTS TLS 8883 + W3C WoT TD 1.1; all names, IDs, and private links removed). This empirical failure directly drove the `v2.0.0` anti-compression overhaul and `v2.1.0` perplexity hotspot plugin:

| Version | Words / Len Δ | EN Function-Word Ratio | Passives / Perfects | Local `scan_ai` / `verify_rewrite` | Turnitin AI Score | Turnitin Similarity |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Original Draft (`Before`)** | 670 (`0.0%`) | `0.236` | `2 / 0` | `MEDIUM` (low CV, voice monotony) | **75%** | **4%** |
| **DeAI v1.0 Output (Anti-Pattern)** | 498 (**`-26.1%`**) | **`0.177`** (telegraphic) | `1 / 0` | **`HIGH` / `FAILED_GUARDRAILS`** (caught by v2.0+) | *Not re-run* (superseded) | *Not re-run* |
| **DeAI v2.0/v2.1 Auto-Rewrite** | 703 (`+4.9%`) | **`0.254`** | **`13 / 2`** | **`LOW` / `PASSED`** (100% spans, 0 alerts) | *Pending* | *Pending* |
| **Human-in-the-Loop Final** | 726 (`+8.4%`) | **`0.287`** | **`7 / 3`** | **`LOW`** (0 high, 0 over-reduction) | *Pending* | **1%** |

**Key takeaway**: Removing 2023 GPT-3.5 buzzwords (`delve`, `tapestry`) alone fails on modern Turnitin dual classifiers (AI-generated + AI-revised/paraphrased) if the rewriting LLM compresses prose by 20–30%, drops function words below `0.20`, injects abstract compression verbs (`governs`, `seeds`, `evicts`, `exhausts`), and stacks `, <verb>ing` participial tails.

---

## 3. Community Multi-Detector Benchmark Submission Protocol

Help expand public empirical evidence by submitting anonymized `before`/`after` test runs across real detectors! Open a PR or Issue using the following standardized template (never include private/copyrighted papers, real names, or unpublished credentials):

| Case ID | Detector & Version | Variant Tested | AI Score (Before → After) | Similarity (B→A) | Spans Preserved (`verify_rewrite.py`) | Date / Notes |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- |
| `zh_acad_cv` | CNKI 3.0 (知网) | DeAI v2.1 Auto / HITL | `Pending` | `Pending` | PASS (100%) | Submit via PR |
| `zh_acad_materials` | CQVIP (维普) | DeAI v2.1 Auto / HITL | `Pending` | `Pending` | PASS (100%) | Submit via PR |
| `zh_acad_lit_review` | Tencent Zhuque (朱雀) | DeAI v2.1 Auto / HITL | `Pending` | — | PASS (100%) | [matrix.tencent.com](https://matrix.tencent.com/ai-detect/ai_gen_txt) |
| `en_acad_embedded_rtos` | Turnitin AI (Dual) | DeAI v2.1 Auto / HITL | `75% → Pending` | `4% → Pending` | PASS (100%) | Re-test target |
| `en_acad_nlp_abstract` | GPTZero | DeAI v2.1 Auto / HITL | `Pending` | — | PASS (100%) | Submit via PR |
| `en_tech_storage` | `blader/humanizer` vs DeAI | Side-by-Side | `Pending` | — | Compare `verify_rewrite.py` | Submit via PR |

### Submission Checklist
1. Confirm `python scripts/verify_rewrite.py before.txt after.txt --mode <mode>` prints `verdict == PASSED` (`protected_spans.passed == true`).
2. Attach a screenshot or redacted text excerpt of the detector report header showing date, detector name/version, and exact percentage.
3. State whether the tested output was `Auto` (single-pass DeAI v2.1) or `HITL` (DeAI v2.1 + brief human phrasing pass).
