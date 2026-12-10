# Changelog

All notable changes to **DeAI** will be documented in this file.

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
