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
import html as html_lib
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

import extract_voice  # noqa: E402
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


def extract_latex_ast(raw_text: str, is_latex: bool) -> dict[str, list[str]]:
    """Extract protected LaTeX AST constructs that must remain intact across rewrites."""
    if not is_latex:
        return {
            "citations": [],
            "refs_and_labels": [],
            "math_environments": [],
            "inline_math": [],
            "section_commands": [],
        }
    text = re.sub(r"(?<!\\)%[^\n]*", "", raw_text)
    doc_match = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", text, flags=re.DOTALL)
    body = doc_match.group(1) if doc_match else text

    cites: list[str] = []
    for m in re.finditer(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]+)\}", body):
        keys = ",".join(k.strip() for k in m.group(1).split(","))
        cites.append(keys)

    refs = [
        f"{m.group(1)}{{{m.group(2).strip()}}}"
        for m in re.finditer(
            r"\\(label|ref|eqref|autoref|cref|Cref|pageref)\{([^}]+)\}", body
        )
    ]

    math_env_names = "equation|align|gather|multline|eqnarray|flalign"
    math_envs = [
        re.sub(r"\s+", " ", m.group(0).strip())
        for m in re.finditer(
            rf"\\begin\{{(?:{math_env_names})\*?\}}.*?\\end\{{(?:{math_env_names})\*?\}}",
            body,
            flags=re.DOTALL,
        )
    ]
    without_math_envs = re.sub(
        rf"\\begin\{{(?:{math_env_names})\*?\}}.*?\\end\{{(?:{math_env_names})\*?\}}",
        "",
        body,
        flags=re.DOTALL,
    )
    for pat in (r"\$\$.*?\$\$", r"\\\[.*?\\\]"):
        for m in re.finditer(pat, without_math_envs, flags=re.DOTALL):
            math_envs.append(re.sub(r"\s+", " ", m.group(0).strip()))
        without_math_envs = re.sub(pat, "", without_math_envs, flags=re.DOTALL)

    inline_math = [
        m.group(1).strip()
        for m in re.finditer(r"(?<!\\)\$([^$\n]+)(?<!\\)\$", without_math_envs)
    ]
    inline_math.extend(
        m.group(1).strip()
        for m in re.finditer(r"\\\((.*?)\\\)", without_math_envs, flags=re.DOTALL)
    )

    sections = [
        re.sub(r"\s+", " ", m.group(0).strip())
        for m in re.finditer(
            r"\\(?:part|chapter|section|subsection|subsubsection)\*?\{[^{}]*\}",
            without_math_envs,
        )
    ]

    return {
        "citations": sorted(cites),
        "refs_and_labels": sorted(refs),
        "math_environments": sorted(math_envs),
        "inline_math": sorted(inline_math),
        "section_commands": sorted(sections),
    }


def extract_factual_numbers(raw_text: str, is_latex: bool = False) -> Counter[str]:
    """
    Extract factual numeric tokens (decimals, percentages, integers) from prose,
    ignoring structural list markers like (1)/(2)/(3), citation brackets [12] (checked separately),
    code blocks, URLs, LaTeX comments/preamble/refs/math, and Markdown headings.
    """
    text = raw_text
    if is_latex:
        doc_match = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", text, flags=re.DOTALL)
        if doc_match:
            text = doc_match.group(1)
        text = re.sub(r"(?<!\\)%[^\n]*", "", text)
        env_pat = "|".join(scan_ai.LATEX_NON_PROSE_ENVS)
        text = re.sub(
            rf"\\begin\{{(?:{env_pat})\*?\}}.*?\\end\{{(?:{env_pat})\*?\}}",
            " ",
            text,
            flags=re.DOTALL,
        )
        text = re.sub(r"\$\$.*?\$\$", " ", text, flags=re.DOTALL)
        text = re.sub(r"\\\[.*?\\\]", " ", text, flags=re.DOTALL)
        text = re.sub(r"(?<!\\)\$[^$\n]+(?<!\\)\$", " ", text)
        text = re.sub(r"\\\(.*?\\\)", " ", text, flags=re.DOTALL)
        text = re.sub(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{[^{}]*\}", "", text)
        text = re.sub(r"\\(?:label|ref|eqref|autoref|cref|Cref|pageref)\{[^{}]*\}", "", text)
        text = re.sub(
            r"\\(?:part|chapter|section|subsection|subsubsection|paragraph|subparagraph)\*?\{[^{}]*\}",
            " ",
            text,
        )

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
    text = re.sub(r"(?:^|(?<=[\n；;：:]))\d{1,2}\)[ \t]*", " ", text, flags=re.MULTILINE)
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


# ─── Epistemic Certainty, Negation & Numeric Bound Audit ────────────────────

_EN_HEDGE_RE = re.compile(
    r"\b(?:may|might|could|suggests?|indicates?|appears?|likely|potentially|tends?\s+to|associated\s+with|preliminary)\b",
    re.IGNORECASE,
)
_EN_ABSOLUTE_RE = re.compile(
    r"\b(?:proves?|proved|proven|definitely|undeniably|certainly|always|undoubtedly|conclusively)\b",
    re.IGNORECASE,
)
_EN_STRONG_ESCALATION_RE = re.compile(
    r"\b(?:proves?|proved|proven|definitely|undeniably|conclusively|undoubtedly)\b",
    re.IGNORECASE,
)
_EN_STRAWMAN_RE = re.compile(
    r"\b(?:it(?:'s|\s+is)\s+)?not\s+(?:just|only|merely|simply)\b[^.!?\n]{1,80}\b(?:but(?:\s+also)?|it(?:'s|\s+is)|—|--|;)\s*",
    re.IGNORECASE,
)
_EN_NEGATION_RE = re.compile(
    r"\b(?:not|never|no|none|neither|nor|without|fails?\s+to|unable\s+to|cannot|can't|doesn't|don't|didn't|won't|isn't|aren't|wasn't|weren't|prevents?|prevented)\b",
    re.IGNORECASE,
)

_ZH_HEDGE_RE = re.compile(
    r"可能|或许|也许|倾向于|初步|尚不足以|一定程度上|表明|提示|显示|密切相关|在当前.{0,12}范围内"
)
_ZH_ABSOLUTE_RE = re.compile(
    r"毫无疑问|毋庸置疑|充分证明|彻底证明|完全证明|绝对|必然|证明了|决定性"
)
_ZH_STRONG_ESCALATION_RE = re.compile(
    r"毫无疑问|毋庸置疑|充分证明|彻底证明|完全证明|绝对|必然"
)
_ZH_STRAWMAN_RE = re.compile(
    r"不是[^\n。！？；]{1,35}而是|不仅(?:仅)?是?[^\n。！？；]{1,30}更是?"
)
_ZH_NEGATION_RE = re.compile(
    r"不能|无法|并未|不会|并非|不再|没有|尚未|不足以|未|不(?!仅|过|同|少|断|论|管|失|佳|足|良)|无(?![法论疑])"
)

_BOUND_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("le", re.compile(r"(?:<=|≤|不超过|至多|at\s+most|no\s+more\s+than)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)),
    ("ge", re.compile(r"(?:>=|≥|不少于|至少|at\s+least)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)),
    ("lt", re.compile(r"(?:<|小于|低于)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)),
    ("gt", re.compile(r"(?:>|大于|高于)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)),
    ("pm", re.compile(r"±\s*(\d+(?:\.\d+)?)")),
    ("approx", re.compile(r"(?:~|approx\.?|approximately|约|大约)\s*(\d+(?:\.\d+)?)", re.IGNORECASE)),
]


def _extract_bounds(text: str) -> Counter[str]:
    bounds: Counter[str] = Counter()
    for label, pat in _BOUND_PATTERNS:
        for m in pat.finditer(text):
            bounds[f"{label}:{m.group(1)}"] += 1
    return bounds


def audit_epistemic_and_polarity(
    orig_prose: str,
    rew_prose: str,
    lang: str,
) -> dict[str, Any]:
    """
    Detect semantic drift caused by aggressive humanization:
      - epistemic_escalation: hedges softened away while absolute/proof terms are introduced
      - negation_loss: polarity-flipping negations dropped (excluding strawman 'not just X, but Y')
      - bound_loss: mathematical or qualitative bounds (<=, >=, <, >, ±, ~, 不超过/至少/约) dropped
    """
    issues: list[dict[str, Any]] = []

    if lang == "zh":
        o_hedges = _ZH_HEDGE_RE.findall(orig_prose)
        r_hedges = _ZH_HEDGE_RE.findall(rew_prose)
        o_abs = _ZH_ABSOLUTE_RE.findall(orig_prose)
        r_abs = _ZH_ABSOLUTE_RE.findall(rew_prose)
        o_strong = _ZH_STRONG_ESCALATION_RE.findall(orig_prose)
        r_strong = _ZH_STRONG_ESCALATION_RE.findall(rew_prose)

        o_clean = _ZH_STRAWMAN_RE.sub(" ", orig_prose)
        r_clean = _ZH_STRAWMAN_RE.sub(" ", rew_prose)
        o_negs = _ZH_NEGATION_RE.findall(o_clean)
        r_negs = _ZH_NEGATION_RE.findall(r_clean)
    else:
        o_hedges = _EN_HEDGE_RE.findall(orig_prose)
        r_hedges = _EN_HEDGE_RE.findall(rew_prose)
        o_abs = _EN_ABSOLUTE_RE.findall(orig_prose)
        r_abs = _EN_ABSOLUTE_RE.findall(rew_prose)
        o_strong = _EN_STRONG_ESCALATION_RE.findall(orig_prose)
        r_strong = _EN_STRONG_ESCALATION_RE.findall(rew_prose)

        o_clean = _EN_STRAWMAN_RE.sub(" ", orig_prose)
        r_clean = _EN_STRAWMAN_RE.sub(" ", rew_prose)
        o_negs = _EN_NEGATION_RE.findall(o_clean)
        r_negs = _EN_NEGATION_RE.findall(r_clean)

    if len(r_strong) > len(o_strong) or (len(r_abs) > len(o_abs) and len(r_hedges) < len(o_hedges)):
        issues.append(
            {
                "rule_id": "epistemic_escalation",
                "severity": "high",
                "description": (
                    f"Certainty escalated during rewrite (hedges {len(o_hedges)}->{len(r_hedges)}, "
                    f"absolutes {len(o_abs)}->{len(r_abs)})."
                ),
                "matches": sorted(set(r_abs) - set(o_abs)) or r_strong[:5],
            }
        )

    if len(r_negs) < len(o_negs):
        missing_count = len(o_negs) - len(r_negs)
        issues.append(
            {
                "rule_id": "negation_loss",
                "severity": "high",
                "description": (
                    f"Possible negation/polarity loss ({len(o_negs)} -> {len(r_negs)}, delta=-{missing_count}; "
                    "strawman contrast frames excluded)."
                ),
                "matches": o_negs[:8],
            }
        )

    o_bounds = _extract_bounds(orig_prose)
    r_bounds = _extract_bounds(rew_prose)
    dropped_bounds = sorted((o_bounds - r_bounds).elements())
    if dropped_bounds:
        issues.append(
            {
                "rule_id": "bound_loss",
                "severity": "high",
                "description": f"Numeric bound qualifier(s) dropped during rewrite: {dropped_bounds}.",
                "matches": dropped_bounds,
            }
        )

    return {
        "passed": len(issues) == 0,
        "hedges": {"before": len(o_hedges), "after": len(r_hedges)},
        "absolutes": {"before": len(o_abs), "after": len(r_abs)},
        "negations": {"before": len(o_negs), "after": len(r_negs)},
        "dropped_bounds": dropped_bounds,
        "issues": issues,
    }


# ─── Domain Terminology & Acronym Lock ──────────────────────────────────────

_ACRONYM_STOPWORDS = {
    "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
    "US", "UK", "EU", "CN", "AI", "ML", "OK", "ID", "IN", "ON", "OF", "TO",
    "AS", "IS", "OR", "IF", "AN", "BY", "AT", "NO", "SO", "AM", "PM", "VS",
    "ET", "AL", "FIG", "EQ", "TAB", "APP", "REF", "SEC", "PDF", "CSV", "TXT",
    "HTML", "HTTP", "JSON", "YAML", "CODE", "MATH", "LOW", "HIGH", "PASS", "FAIL",
    "SF", "SNF", "CV", "HZ", "KB", "MB", "GB", "MS", "NS",
}

_PAREN_DEF_RE = re.compile(
    r"[（(](?:[^()（）]{0,40}[,，]\s*)?([A-Z][A-Za-z0-9-]{1,15})[）)]"
)
_ACRONYM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9-])[A-Z]{2,}(?:-[A-Z0-9]+)*(?![A-Za-z0-9-])")
_ALNUM_ID_RE = re.compile(r"(?<![A-Za-z0-9-])[A-Za-z]{2,}\d+[A-Za-z0-9-]*(?![A-Za-z0-9-])")
_CAMEL_TERM_RE = re.compile(r"(?<![A-Za-z0-9-])[A-Z][a-z]+[A-Z][A-Za-z0-9]*(?![A-Za-z0-9-])")


def _clean_for_terms(raw_text: str, is_markdown: bool, is_latex: bool) -> str:
    text = raw_text
    if is_latex:
        text = scan_ai.strip_latex_to_prose(text)
    elif is_markdown:
        text = scan_ai.strip_markdown_to_prose(text)
    else:
        text = re.sub(
            r"^(?:```|~~~)[^\n]*\n.*?^(?:```|~~~)[ \t]*$",
            "",
            text,
            flags=re.MULTILINE | re.DOTALL,
        )
        text = re.sub(r"(?<!`)`[^`\n]+`(?!`)", "", text)
    return text


def extract_domain_terms(
    raw_text: str,
    is_markdown: bool = False,
    is_latex: bool = False,
) -> set[str]:
    """
    Auto-lock technical acronyms, parenthetically defined abbreviations, and recurring
    alphanumeric/CamelCase identifiers so rewrites never silently swap domain terminology.
    """
    cleaned = _clean_for_terms(raw_text, is_markdown, is_latex)
    locked: set[str] = set()

    # 1. Parenthetically defined acronyms (locked even on a single occurrence)
    for m in _PAREN_DEF_RE.finditer(cleaned):
        tok = m.group(1)
        if tok.upper() not in _ACRONYM_STOPWORDS and any(ch.isupper() for ch in tok):
            if re.match(r"^[A-Z]{2,}|[A-Z][a-z]+[A-Z]|[A-Z]+-\d+", tok):
                locked.add(tok)

    # 2. Recurring acronyms, alphanumeric model/hardware IDs, and CamelCase names (>= 2 occurrences)
    counts: Counter[str] = Counter()
    for pat in (_ACRONYM_TOKEN_RE, _ALNUM_ID_RE, _CAMEL_TERM_RE):
        for m in pat.finditer(cleaned):
            tok = m.group(0)
            if tok.upper() in _ACRONYM_STOPWORDS:
                continue
            if re.match(r"^p\d+$", tok, re.IGNORECASE):
                continue
            counts[tok] += 1

    for tok, cnt in counts.items():
        if cnt >= 2:
            locked.add(tok)

    return locked


def audit_terminology(
    orig_raw: str,
    rew_raw: str,
    is_markdown: bool = False,
    is_latex: bool = False,
    locked_terms: list[str] | None = None,
) -> dict[str, Any]:
    """Check that auto-locked domain acronyms/terms and explicit white-listed terms survive rewriting."""
    auto_terms = sorted(extract_domain_terms(orig_raw, is_markdown, is_latex))
    explicit_terms = sorted({t.strip() for t in (locked_terms or []) if t and t.strip()})
    all_terms = sorted(set(auto_terms) | set(explicit_terms))

    dropped: list[str] = []
    for term in all_terms:
        if any("\u4e00" <= ch <= "\u9fff" for ch in term):
            if term not in rew_raw:
                dropped.append(term)
        else:
            pat = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(term)}(?![A-Za-z0-9_])")
            if not pat.search(rew_raw):
                dropped.append(term)

    return {
        "passed": len(dropped) == 0,
        "auto_locked_terms": auto_terms,
        "explicit_locked_terms": explicit_terms,
        "dropped_terms": dropped,
    }


# ─── Full Verification Runner ───────────────────────────────────────────────

def verify_pair(
    orig_raw: str,
    orig_prose: str,
    rew_raw: str,
    rew_prose: str,
    is_markdown: bool = False,
    is_latex: bool = False,
    mode: str = "auto",
    lang: str = "auto",
    allow_heading_edits: bool = False,
    locked_terms: list[str] | None = None,
    voice_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_lang = scan_ai.detect_language(orig_prose or orig_raw) if lang == "auto" else lang
    resolved_mode = scan_ai.infer_mode(orig_raw, mode)

    before_scan = scan_ai.analyze_text(orig_raw, prose_text=orig_prose, mode=resolved_mode, lang=resolved_lang)
    after_scan = scan_ai.analyze_text(rew_raw, prose_text=rew_prose, mode=resolved_mode, lang=resolved_lang)

    # 1. Numbers check
    orig_nums = extract_factual_numbers(orig_raw, is_latex=is_latex)
    rew_nums = extract_factual_numbers(rew_raw, is_latex=is_latex)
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

    # 4. LaTeX AST check
    orig_tex_ast = extract_latex_ast(orig_raw, is_latex)
    rew_tex_ast = extract_latex_ast(rew_raw, is_latex)
    latex_ast_checks: dict[str, bool] = {}
    for key in orig_tex_ast:
        if key == "section_commands" and allow_heading_edits:
            latex_ast_checks[key] = True
        else:
            latex_ast_checks[key] = orig_tex_ast[key] == rew_tex_ast[key]

    spans_passed = (
        not dropped_nums
        and not added_nums
        and not dropped_cites
        and not added_cites
        and all(ast_checks.values())
        and all(latex_ast_checks.values())
    )

    # 5. Epistemic certainty, negation & numeric bound audit
    epistemic_audit = audit_epistemic_and_polarity(orig_prose, rew_prose, resolved_lang)

    # 6. Domain terminology & acronym lock audit
    terminology_audit = audit_terminology(
        orig_raw,
        rew_raw,
        is_markdown=is_markdown,
        is_latex=is_latex,
        locked_terms=locked_terms,
    )

    # 7. Optional author voice profile alignment check
    voice_alignment: dict[str, Any] | None = None
    if voice_profile is not None:
        voice_alignment = extract_voice.check_voice_alignment(rew_prose, voice_profile)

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

    passed_all = (
        spans_passed
        and epistemic_audit["passed"]
        and terminology_audit["passed"]
        and (over_red_cnt == 0)
    )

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

    result_payload: dict[str, Any] = {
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
            "latex_ast_preserved": latex_ast_checks,
        },
        "epistemic_audit": epistemic_audit,
        "terminology_audit": terminology_audit,
        "modification_metrics": mod_metrics,
        "ai_risk_comparison": ai_risk_comparison,
        "remaining_high_tells": [
            x for x in after_scan["ai_tell_issues"] if x["severity"] == "high"
        ],
        "over_reduction_warnings": over_reduction_warnings,
    }
    if voice_alignment is not None:
        result_payload["voice_alignment"] = voice_alignment
    return result_payload


def _highlight_inline_diff(before_text: str, after_text: str) -> tuple[str, str]:
    """Build inline HTML diff spans for a single paragraph pair."""
    b_toks = re.findall(r"\s+|[\u4e00-\u9fff]|[A-Za-z0-9_'-]+|[^\s]", before_text)
    a_toks = re.findall(r"\s+|[\u4e00-\u9fff]|[A-Za-z0-9_'-]+|[^\s]", after_text)
    sm = difflib.SequenceMatcher(None, b_toks, a_toks)
    left_parts: list[str] = []
    right_parts: list[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        b_seg = html_lib.escape("".join(b_toks[i1:i2]))
        a_seg = html_lib.escape("".join(a_toks[j1:j2]))
        if tag == "equal":
            left_parts.append(b_seg)
            right_parts.append(a_seg)
        elif tag == "delete":
            left_parts.append(f'<del class="d">{b_seg}</del>')
        elif tag == "insert":
            right_parts.append(f'<ins class="i">{a_seg}</ins>')
        elif tag == "replace":
            left_parts.append(f'<del class="d">{b_seg}</del>')
            right_parts.append(f'<ins class="i">{a_seg}</ins>')
    return "".join(left_parts), "".join(right_parts)


def render_html_diff(orig_raw: str, rew_raw: str, report: dict[str, Any]) -> str:
    """Render a standalone zero-dependency side-by-side HTML diff report."""
    b_paras = scan_ai.split_paragraphs(orig_raw)
    a_paras = scan_ai.split_paragraphs(rew_raw)
    max_len = max(len(b_paras), len(a_paras), 1)
    rows_html: list[str] = []
    for idx in range(max_len):
        bp = b_paras[idx] if idx < len(b_paras) else ""
        ap = a_paras[idx] if idx < len(a_paras) else ""
        left_h, right_h = _highlight_inline_diff(bp, ap)
        rows_html.append(
            f'<tr><td class="pnum">P{idx + 1}</td>'
            f'<td class="col">{left_h}</td>'
            f'<td class="col">{right_h}</td></tr>'
        )

    mm = report["modification_metrics"]
    rc = report["ai_risk_comparison"]
    ep = report.get("epistemic_audit", {"passed": True, "issues": []})
    ta = report.get("terminology_audit", {"passed": True, "dropped_terms": []})
    va = report.get("voice_alignment")
    verdict_cls = "pass" if report["passed"] else "fail"
    voice_card = (
        f'<div class="card"><div class="k">Voice Alignment</div><div class="v">{va["alignment_score"]}/100</div></div>'
        if va is not None
        else ""
    )
    term_card = f'<div class="card"><div class="k">Term Lock</div><div class="v">{"PASS" if ta.get("passed") else "FAIL"}</div></div>'
    issue_items = "".join(
        f'<li><strong>{html_lib.escape(it["rule_id"])}</strong>: {html_lib.escape(it["description"])}</li>'
        for it in ep.get("issues", [])
    )
    ep_block = (
        f'<div class="alert"><strong>Epistemic / Polarity Alerts:</strong><ul>{issue_items}</ul></div>'
        if issue_items
        else ""
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>DeAI Side-by-Side Diff Report</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; max-width: 1180px; margin: 2rem auto; padding: 0 1.2rem; color: #1e293b; background: #f8fafc; line-height: 1.65; }}
  h1 {{ margin: 0 0 0.35rem 0; font-size: 1.45rem; }}
  .badge {{ display: inline-block; padding: 0.2rem 0.65rem; border-radius: 999px; font-weight: 700; font-size: 0.8rem; margin-left: 0.5rem; }}
  .badge.pass {{ background: #dcfce7; color: #166534; }}
  .badge.fail {{ background: #fee2e2; color: #991b1b; }}
  .cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); gap: 0.75rem; margin: 1.1rem 0 1.3rem; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 0.7rem 0.9rem; }}
  .card .k {{ font-size: 0.72rem; color: #64748b; text-transform: uppercase; }}
  .card .v {{ font-size: 1.2rem; font-weight: 700; margin-top: 0.15rem; }}
  .alert {{ background: #fef2f2; border-left: 4px solid #dc2626; padding: 0.75rem 1rem; border-radius: 6px; margin-bottom: 1rem; font-size: 0.9rem; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; overflow: hidden; table-layout: fixed; }}
  th, td {{ padding: 0.75rem 0.9rem; border-bottom: 1px solid #e2e8f0; vertical-align: top; word-wrap: break-word; }}
  th {{ background: #f1f5f9; font-size: 0.8rem; text-transform: uppercase; color: #475569; text-align: left; }}
  td.pnum {{ width: 52px; font-weight: 700; color: #64748b; font-size: 0.8rem; background: #f8fafc; }}
  td.col {{ white-space: pre-wrap; font-size: 0.93rem; }}
  del.d {{ background: #fee2e2; color: #991b1b; text-decoration: line-through; border-radius: 3px; padding: 0 2px; }}
  ins.i {{ background: #dcfce7; color: #166534; text-decoration: none; border-radius: 3px; padding: 0 2px; }}
</style>
</head>
<body>
  <h1>DeAI Verification &amp; Side-by-Side Diff <span class="badge {verdict_cls}">{html_lib.escape(report['verdict'])}</span></h1>
  <div class="cards">
    <div class="card"><div class="k">Edit Ratio</div><div class="v">{mm['sequence_edit_ratio_pct']}%</div></div>
    <div class="card"><div class="k">3-gram Novelty</div><div class="v">{mm['ngram_novelty_ratio_pct']}%</div></div>
    <div class="card"><div class="k">Length Delta</div><div class="v">{mm['length_change_pct']:+.1f}%</div></div>
    <div class="card"><div class="k">Risk</div><div class="v">{rc['overall_risk']['before'].upper()} &rarr; {rc['overall_risk']['after'].upper()}</div></div>
    <div class="card"><div class="k">Epistemic Gate</div><div class="v">{'PASS' if ep.get('passed') else 'FAIL'}</div></div>
    {term_card}
    {voice_card}
  </div>
  {ep_block}
  <table>
    <thead><tr><th>#</th><th>Original</th><th>Rewritten</th></tr></thead>
    <tbody>{''.join(rows_html)}</tbody>
  </table>
</body>
</html>
"""


def format_verification(report: dict[str, Any]) -> str:
    ps = report["protected_spans"]
    ep = report.get("epistemic_audit", {"passed": True, "hedges": {"before": 0, "after": 0}, "absolutes": {"before": 0, "after": 0}, "negations": {"before": 0, "after": 0}, "issues": []})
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
    failed_tex = [k for k, ok in ps.get("latex_ast_preserved", {}).items() if not ok]
    if failed_tex:
        lines.append(f"    Broken LaTeX AST       : {failed_tex}")

    lines.extend(
        [
            "",
            "[1b] Epistemic Certainty & Polarity Audit:",
            f"    Status                 : {'PASS' if ep['passed'] else 'FAIL'}",
            f"    Hedges / Absolutes     : {ep['hedges']['before']}->{ep['hedges']['after']} / {ep['absolutes']['before']}->{ep['absolutes']['after']}",
            f"    Negations (non-straw)  : {ep['negations']['before']}->{ep['negations']['after']}",
        ]
    )
    for e_issue in ep.get("issues", []):
        lines.append(f"    ! {e_issue['rule_id']}: {e_issue['description']}")

    ta = report.get("terminology_audit")
    if ta is not None:
        lines.extend(
            [
                "",
                "[1c] Domain Terminology & Acronym Lock:",
                f"    Status                 : {'PASS' if ta['passed'] else 'FAIL'}",
                f"    Locked Terms Count     : {len(set(ta['auto_locked_terms']) | set(ta['explicit_locked_terms']))}",
                f"    Dropped Terms          : {ta['dropped_terms'] or 'None'}",
            ]
        )

    va = report.get("voice_alignment")
    if va is not None:
        lines.extend(
            [
                "",
                "[1d] Author Voice Alignment:",
                f"    Alignment Score        : {va['alignment_score']}/100 ({'ALIGNED' if va['aligned'] else 'DRIFTED'})",
                f"    Deviations             : {va['deviations'] or 'None'}",
            ]
        )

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
        description="Verify rewritten text/files for protected-span fidelity, epistemic safety, modification depth, and AI tell reduction."
    )
    parser.add_argument("original", help="Path to original file (.txt, .md, .tex, .docx)")
    parser.add_argument("rewritten", help="Path to rewritten file (.txt, .md, .tex, .docx)")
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
        help="Allow Markdown/LaTeX headings to differ when user explicitly asked to rename headings",
    )
    parser.add_argument("--terms", help="Comma-separated explicit domain terms to lock (e.g., 'FreeRTOS,多尺度融合')")
    parser.add_argument("--terms-file", help="Path to newline-separated domain terminology whitelist file")
    parser.add_argument("--voice-profile", help="Path to voice_profile.json from extract_voice.py")
    parser.add_argument("--html", dest="html_out", help="Write standalone side-by-side HTML diff report to path")
    parser.add_argument("--json", action="store_true", help="Output JSON verification report")
    args = parser.parse_args()

    try:
        orig_raw, orig_prose, orig_ext = scan_ai.load_document(args.original)
        rew_raw, rew_prose, rew_ext = scan_ai.load_document(args.rewritten)
    except Exception as exc:
        print(f"Error reading files: {exc}", file=sys.stderr)
        return 2

    locked_terms: list[str] = []
    if args.terms:
        locked_terms.extend(t.strip() for t in args.terms.split(",") if t.strip())
    if args.terms_file:
        tf = Path(args.terms_file)
        if tf.exists():
            locked_terms.extend(ln.strip() for ln in tf.read_text(encoding="utf-8").splitlines() if ln.strip())

    voice_profile = None
    if args.voice_profile:
        voice_profile = json.loads(Path(args.voice_profile).read_text(encoding="utf-8"))

    is_md = orig_ext in {".md", ".markdown", ".mdx"} or rew_ext in {".md", ".markdown", ".mdx"}
    is_tex = orig_ext == ".tex" or rew_ext == ".tex"
    report = verify_pair(
        orig_raw=orig_raw,
        orig_prose=orig_prose,
        rew_raw=rew_raw,
        rew_prose=rew_prose,
        is_markdown=is_md,
        is_latex=is_tex,
        mode=args.mode,
        lang=args.lang,
        allow_heading_edits=args.allow_heading_edits,
        locked_terms=locked_terms or None,
        voice_profile=voice_profile,
    )

    if args.html_out:
        out_path = Path(args.html_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(render_html_diff(orig_raw, rew_raw, report), encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_verification(report))
        if args.html_out:
            print(f"HTML diff report written to: {args.html_out}")

    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
