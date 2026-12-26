#!/usr/bin/env python3
"""
scan_ai.py — Bilingual AST-Aware AIGC Fingerprint & Register Guardrail Scanner.

Zero third-party dependencies (Python 3.9+ standard library only).
Supports .txt, .md (strips frontmatter/code/tables/math before prose metrics), .tex (strips
LaTeX preamble/comments/math/figure/table/code environments), and .docx.

Detects:
  1. Macro statistical fingerprints (sentence-length Burstiness CV, paragraph symmetry)
  2. Chinese syntactic & template tells (动词+了 chains, X的Y与Z, stacked 的, 在…中 repeats,
     进行+动词 clusters, clichés, trailing 从而/进而 chains)
  3. English empirical LLM excess vocabulary (Kobak et al. 2024 / Liang et al. 2024)
     & structural tells (not-X-but-Y, copula avoidance, staged run-ups, shallow -ing tails)
  4. Formatting tells (decorative bold-colon lists, emoji headings, inline (1)(2)(3) chains)
  5. Over-reduction guardrails (colloquial/slang drift & contractions in academic mode,
     telegraph over-fragmentation, em-dash overuse)
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any


# ─── Bilingual Lexical & Pattern Banks ──────────────────────────────────────

ZH_HIGH_CLICHES = [
    r"近年来[，,]?\s*随着.{2,25}(?:发展|进步|演进|普及|兴起)",
    r"在.{2,20}的时代背景下",
    r"综上所述[，,]",
    r"总而言之[，,]",
    r"由此可见[，,]",
    r"值得注意的是[，,]",
    r"需要指出的是[，,]",
    r"不难发现[，,]",
    r"毋庸置疑[，,]?",
    r"毫无疑问[，,]?",
    r"显而易见[，,]?",
    r"不可否认[，,]?",
    r"具有重要(?:的)?(?:理论|实践|现实|参考|指导|学术|工程|应用)(?:意义|价值|作用)",
    r"(?:具有)?广阔的(?:应用|发展|市场)前景",
    r"奠定了坚实(?:的)?基础",
    r"标志着.{2,20}(?:新篇章|新阶段|新时代|里程碑)",
    r"接下来[，,]?让我们(?:深入)?(?:探讨|剖析|看看|了解)",
    r"以下是(?:你|您)需要(?:知道|了解|掌握)的",
    r"希望这(?:对(?:你|您)有帮助|能帮到(?:你|您))",
    r"^好问题[！!]",
    r"(?:全方位|多维度|深层次).{0,6}(?:剖析|赋能|融合|协同)",
    r"有机融合",
    r"无缝衔接",
]

ZH_MEDIUM_TEMPLATES = [
    r"(?:相关|已有|大量)研究(?:表明|指出|显示)[，,](?![^\n。！？]{0,25}\[\d+\])",
    r"据统计[，,](?![^\n。！？]{0,25}\[\d+\])",
    r"学界普遍认为[，,]",
    r"众所周知[，,]",
    r"尽管取得了.{2,20}但(?:本研究|本文|仍)存在(?:一定(?:的)?)?局限",
    r"不是[^\n。！？；]{1,35}而是[^\n。！？；]{1,35}",
    r"不仅(?:仅)?是[^\n。！？；]{1,30}更是[^\n。！？；]{1,35}",
    r"从而[^\n。！？]{2,30}(?:进而|由此)[^\n。！？]{2,30}",
    r"(?:此外|与此同时|另一方面)[，,]",
]

ZH_VERB_LE_RE = re.compile(
    r"(?:研究|分析|探讨|考察|构建|建立|设计|提出|验证|证明|证实|表明|揭示|展示|呈现|"
    r"实现|完成|开展|推动|促进|提升|优化|完善|改善|解决|突破|整合|融合|阐述|阐明)了"
)

ZH_PAIRED_DE_YU_RE = re.compile(
    r"[\u4e00-\u9fff]{2,6}的[\u4e00-\u9fff]{2,6}与[\u4e00-\u9fff]{2,6}(?:的[\u4e00-\u9fff]{2,6})?"
)

ZH_ZAI_ZHONG_RE = re.compile(r"在[\u4e00-\u9fffA-Za-z0-9]{2,16}(?:中|过程中|背景下|条件下)[，,]?")
ZH_JINXING_RE = re.compile(r"(?:对[^\n，。！？；]{1,18})?进行了?[\u4e00-\u9fff]{2,6}")

ZH_SKELETON_RE = re.compile(
    r"通过|基于|结合|实现|提升|有效|显著|从而|进而|旨在|进行|具有|表明|显示|该|其"
)

_ZH_OPENING_BUCKETS: list[tuple[str, re.Pattern[str]]] = [
    ("result_intro", re.compile(r"^(?:实验结果|结果显示|结果表明|测试结果|统计分析|分析表明|数据显示|研究表明)")),
    ("self_ref", re.compile(r"^(?:本文|本研究|本系统|本节|本方法|该方法|作者|我们)")),
    ("connector", re.compile(r"^(?:此外|另外|与此同时|同时|然而|但是|因此|从而|进而|进一步|综上|总之)")),
    ("prep_frame", re.compile(r"^(?:在|通过|基于|借助|利用|针对|围绕|对于)")),
    ("demo_subj", re.compile(r"^(?:这一|这种|这些|该|此|其)")),
]

LATEX_NON_PROSE_ENVS = (
    "equation", "align", "gather", "multline", "eqnarray", "flalign",
    "tabular", "tabularx", "longtable", "figure", "table",
    "lstlisting", "verbatim", "minted", "algorithm", "algorithmic",
    "tikzpicture", "thebibliography",
)

ZH_COLLOQUIAL_ACADEMIC = {
    "slang": [
        "yyds", "绝绝子", "破防", "拿捏", "整活", "有梗", "离谱", "逆天", "炸裂",
        "社死", "摆烂", "搞定", "踩坑", "翻车", "封神", "硬核", "谁懂啊", "手感",
        "拉满", "真的强", "真的行", "没跑偏", "气死", "笑死", "乐死",
    ],
    "conversational": [
        "说实话", "坦白讲", "老实说", "不瞒你说", "说白了", "讲真", "这事儿",
        "这事的难度", "一点一点磨出来", "撑起来", "比表面看起来大得多", "说到底",
        "归根结底就是", "我觉得", "我做的", "我想说",
    ],
    "light_colloquial": [
        "麻烦来了", "说的就是", "改就是了", "跟着改就是了", "这下好了", "搞不好",
        "搞不定", "说不准", "十有八九", "压根", "话又说回来", "问题来了",
        "这么说吧", "怎么说呢", "多多少少", "多少有点", "答案其实很简单",
    ],
}

# Kobak et al. (2024) & Liang et al. (2024) empirical LLM excess vocabulary
EN_AI_VOCAB_HIGH = [
    "delve", "delves", "delving", "delved",
    "showcase", "showcases", "showcased", "showcasing",
    "underscore", "underscores", "underscored", "underscoring",
    "realm", "realms",
    "intricate", "intricately", "intricacy", "intricacies",
    "tapestry", "pivotal",
    "meticulous", "meticulously", "meticulousness",
    "commendable", "commendably",
    "multifaceted", "nuanced",
    "seamless", "seamlessly",
    "unparalleled", "testament",
    "garner", "garnered", "garnering",
    "bolster", "bolstered", "bolstering",
    "interplay",
    "elucidate", "elucidates", "elucidating", "elucidation",
    "noteworthy", "invaluable", "vibrant",
]

EN_AI_VOCAB_MID = [
    "foster", "fostering", "fosters", "fostered",
    "harness", "harnesses", "harnessing", "harnessed",
    "leverage", "leverages", "leveraging", "leveraged",
    "crucial", "comprehensive", "poised", "myriad", "plethora", "holistic",
    "utilize", "utilizes", "utilized", "utilizing", "utilisation", "utilising",
    "transformative", "groundbreaking", "cutting-edge",
    "landscape", "navigate", "navigating", "journey",
]

EN_STRUCTURAL_PATTERNS = {
    "negative_parallelism": (
        "high",
        re.compile(
            r"\b(?:it(?:'s|\s+is)\s+)?not\s+(?:just|only|merely|simply)\b[^.!?\n]{1,80}\b(?:but|it(?:'s|\s+is)|—|--|;)\b",
            re.IGNORECASE,
        ),
        "State the positive claim directly; drop strawman 'not just X, but Y' framing.",
    ),
    "staged_opener_or_closer": (
        "high",
        re.compile(
            r"\b(?:let's\s+dive\s+in|here's\s+what\s+you\s+need\s+to\s+know|without\s+further\s+ado|"
            r"at\s+its\s+core|the\s+real\s+question\s+is|let\s+that\s+sink\s+in|read\s+that\s+again|"
            r"that\s+is\s+the\s+real\s+win|that\s+distinction\s+matters|i\s+hope\s+this\s+helps|"
            r"great\s+question!|as\s+of\s+my\s+last\s+(?:training\s+)?update)\b",
            re.IGNORECASE,
        ),
        "Remove staged run-ups, pseudo-profound aphorisms, one-line closers, and chat leftovers.",
    ),
    "copula_avoidance": (
        "medium",
        re.compile(
            r"\b(?:serves|stands|functions|operates)\s+as\s+(?:a|an|the)\b|\bboasts\s+(?:a|an|over|more\s+than)\b",
            re.IGNORECASE,
        ),
        "Prefer simple 'is', 'are', or 'has' over 'serves as' / 'stands as' / 'boasts'.",
    ),
    "shallow_ing_tail": (
        "medium",
        re.compile(
            r",\s*(?:highlighting|underscoring|showcasing|fostering|reflecting|symbolizing|ensuring|cultivating)\b[^.!?\n]{3,70}[.!?]",
            re.IGNORECASE,
        ),
        "Cut bolted-on '-ing' significance tails or convert verified mechanisms into a direct clause.",
    ),
    "inflated_significance": (
        "high",
        re.compile(
            r"\b(?:marks\s+a\s+pivotal\s+(?:moment|milestone)|stands\s+as\s+a\s+testament|"
            r"leaves\s+an\s+indelible\s+mark|the\s+future\s+looks\s+bright|exciting\s+times\s+lie\s+ahead|"
            r"despite\s+these\s+challenges,\s+[^.!?\n]{3,45}\s+continues\s+to\s+thrive)\b",
            re.IGNORECASE,
        ),
        "Drop inflated legacy/outlook applause and end on concrete facts.",
    ),
}

EN_CONTRACTIONS_RE = [
    re.compile(r"\b[A-Za-z]+n't\b", re.IGNORECASE),
    re.compile(r"\b[A-Za-z]+'(?:re|ve|ll)\b", re.IGNORECASE),
    re.compile(r"\b(?:it|that|there|here|what|let|who)'s\b", re.IGNORECASE),
    re.compile(r"\bi'm\b", re.IGNORECASE),
]

EN_COLLOQUIAL_ACADEMIC = {
    "slang": [
        "gonna", "wanna", "kinda", "gotta", "lemme", "dunno", "y'all", "outta", "lotta",
        "lol", "lmao", "omg", "tbh", "imo", "imho", "btw", "fyi", "no cap", "cringe",
        "vibes", "low-key", "lowkey", "level up", "hit the books", "all-nighter",
    ],
    "conversational": [
        "to be honest", "frankly speaking", "at the end of the day", "the thing is",
        "when it comes to", "long story short", "pretty much", "you know", "i mean",
        "think outside the box", "the bottom line is", "hands down", "no-brainer",
        "game changer", "game-changer", "comes down to", "mind you",
    ],
    "light_colloquial": [
        "kind of", "sort of", "stuff",
        "basically", "literally", "big deal", "totally", "figure out",
    ],
}

EN_LLM_COMPRESSION_VERBS = [
    "govern", "governs", "governed",
    "yield", "yields", "yielded",
    "traverse", "traverses", "traversed",
    "seed", "seeds", "seeded",
    "evict", "evicts", "evicted",
    "dampen", "dampens", "dampened",
    "exhaust", "exhausts", "exhausted",
    "reside", "resides",
    "convey", "conveys",
    "orchestrate", "orchestrates",
    "facilitate", "facilitates",
    "streamline", "streamlines",
    "spearhead", "spearheads",
]

EN_FUNCTION_WORDS = {
    "the", "a", "an", "of", "to", "in", "for", "on", "with", "at", "by", "from", "as",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "that", "which", "who", "this", "these", "those", "it", "its", "they", "their",
    "we", "our", "and", "or", "but", "if", "so", "because", "since", "while",
    "although", "though", "when", "where", "than", "into", "over", "under", "about",
}

_PARTICIPIAL_STOPWORDS = {
    "during", "including", "excluding", "regarding", "concerning", "according", "pending",
    "nothing", "something", "anything", "everything", "morning", "evening", "ceiling",
    "meaning", "feeling", "setting", "warning", "reading", "finding", "funding",
    "timing", "pricing", "scaling",
}

EN_PARTICIPIAL_TAIL_RE = re.compile(
    r",\s*(?:(?:thereby|thus|while)\s+)?([a-z]{4,}ing)\s+(?!and\b|or\b)[A-Za-z0-9(\"'|]",
    re.IGNORECASE,
)
EN_PASSIVE_RE = re.compile(
    r"\b(?:is|are|was|were|be|been)\s+(?:also\s+|still\s+|not\s+|immediately\s+|directly\s+)?"
    r"[a-z]{3,}(?:ed|en|built|sent|kept|held|made|done|set|put|run|read|written|chosen|shown|found|known)\b",
    re.IGNORECASE,
)
EN_PRESENT_PERFECT_RE = re.compile(
    r"\b(?:have|has)\s+(?:also\s+|already\s+|not\s+|now\s+)?"
    r"[a-z]{3,}(?:ed|en|built|sent|kept|made|done|set|written|chosen|shown|found)\b",
    re.IGNORECASE,
)


def _compile_word_list(words: list[str]) -> re.Pattern[str]:
    escaped = sorted({re.escape(w) for w in words}, key=len, reverse=True)
    return re.compile(r"(?<![A-Za-z0-9-])(?:" + "|".join(escaped) + r")(?![A-Za-z0-9-])", re.IGNORECASE)


EN_HIGH_VOCAB_RE = _compile_word_list(EN_AI_VOCAB_HIGH)
EN_MID_VOCAB_RE = _compile_word_list(EN_AI_VOCAB_MID)
EN_COLLOQ_RES = {cat: _compile_word_list(terms) for cat, terms in EN_COLLOQUIAL_ACADEMIC.items()}
EN_COMPRESSION_VERB_RE = _compile_word_list(EN_LLM_COMPRESSION_VERBS)


# ─── File Readers & Markdown AST Prose Extractor ────────────────────────────

def read_docx_text(
    path: Path,
    include_tables: bool = True,
    include_footnotes: bool = True,
) -> str:
    """Extract paragraph text (body, optional tables, optional footnotes) from a .docx archive."""
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                raise ValueError(f"Invalid .docx file (missing word/document.xml): {path}")
            xml_bytes = zf.read("word/document.xml")
            fn_bytes = (
                zf.read("word/footnotes.xml")
                if include_footnotes and "word/footnotes.xml" in zf.namelist()
                else None
            )
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Corrupted or invalid .docx archive: {path}") from exc

    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    w_ns = f"{{{ns['w']}}}"
    paragraphs: list[str] = []

    body = root.find(f"{w_ns}body")
    if body is not None:
        for child in list(body):
            if child.tag == f"{w_ns}p":
                joined = "".join(t.text for t in child.findall(f".//{w_ns}t") if t.text).strip()
                if joined:
                    paragraphs.append(joined)
            elif include_tables and child.tag == f"{w_ns}tbl":
                for p_elem in child.findall(f".//{w_ns}tc/{w_ns}p"):
                    joined = "".join(t.text for t in p_elem.findall(f".//{w_ns}t") if t.text).strip()
                    if joined:
                        paragraphs.append(joined)

    if fn_bytes is not None:
        fn_root = ET.fromstring(fn_bytes)
        for fn_elem in fn_root.findall(f"{w_ns}footnote"):
            fn_type = fn_elem.attrib.get(f"{w_ns}type", "")
            if fn_type in {"separator", "continuationSeparator"}:
                continue
            for p_elem in fn_elem.findall(f"{w_ns}p"):
                joined = "".join(t.text for t in p_elem.findall(f".//{w_ns}t") if t.text).strip()
                if joined:
                    paragraphs.append(joined)

    return "\n\n".join(paragraphs)


def strip_markdown_to_prose(raw_md: str) -> str:
    """Strip non-prose AST blocks from Markdown so code/URLs/math never skew prose metrics."""
    text = raw_md
    # 1. Strip YAML frontmatter
    text = re.sub(r"\A---\r?\n.*?\r?\n---\r?\n?", "", text, flags=re.DOTALL)
    # 2. Strip HTML comments
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    # 3. Strip fenced code blocks (``` or ~~~)
    text = re.sub(r"^(?:```|~~~)[^\n]*\n.*?^(?:```|~~~)[ \t]*$", "", text, flags=re.MULTILINE | re.DOTALL)
    # 4. Strip display math blocks ($$...$$ and \[...\])
    text = re.sub(r"\$\$.*?\$\$", "", text, flags=re.DOTALL)
    text = re.sub(r"\\\[.*?\\\]", "", text, flags=re.DOTALL)
    # 5. Strip Markdown table lines and horizontal rules
    text = re.sub(r"^[ \t]*\|.*\|[ \t]*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^[ \t]*(?:[-*_][ \t]*){3,}$", "", text, flags=re.MULTILINE)
    # 6. Strip heading lines (headings are structural labels, not prose sentences)
    text = re.sub(r"^[ \t]*#{1,6}[ \t]+.+$", "", text, flags=re.MULTILINE)
    # 7. Replace image embeds ![alt](url) -> "" and links [label](url) -> label
    text = re.sub(r"!\[[^\]]*\]\([^)\n]+\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)\n]+\)", r"\1", text)
    # 8. Neutralize inline code and inline math with short placeholders
    text = re.sub(r"(?<!`)`[^`\n]+`(?!`)", "CODE", text)
    text = re.sub(r"(?<!\\)\$[^$\n]+(?<!\\)\$", "MATH", text)
    # 9. Strip blockquote markers and list bullets while keeping sentence text
    text = re.sub(r"^[ \t]*>[ \t]?", "", text, flags=re.MULTILINE)
    text = re.sub(r"^[ \t]*(?:[-*+]|\d+\.)[ \t]+", "", text, flags=re.MULTILINE)
    # 10. Strip bold/italic wrappers
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    return text.strip()


def strip_latex_to_prose(raw_tex: str) -> str:
    """Strip LaTeX preamble, comments, non-prose environments, and commands before prose scanning."""
    text = raw_tex
    # Extract body between \begin{document} and \end{document} if present
    doc_match = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", text, flags=re.DOTALL)
    if doc_match:
        text = doc_match.group(1)
    # Remove unescaped % line comments
    text = re.sub(r"(?<!\\)%[^\n]*", "", text)
    # Remove non-prose environments (including starred variants like equation*, align*)
    env_pat = "|".join(LATEX_NON_PROSE_ENVS)
    text = re.sub(
        rf"\\begin\{{(?:{env_pat})\*?\}}.*?\\end\{{(?:{env_pat})\*?\}}",
        "\n\n",
        text,
        flags=re.DOTALL,
    )
    # Remove display math $$...$$ and \[...\]
    text = re.sub(r"\$\$.*?\$\$", " ", text, flags=re.DOTALL)
    text = re.sub(r"\\\[.*?\\\]", " ", text, flags=re.DOTALL)
    # Remove sectioning headings (structural labels, not prose sentences)
    text = re.sub(
        r"\\(?:part|chapter|section|subsection|subsubsection|paragraph|subparagraph)\*?\{[^{}]*\}",
        "\n\n",
        text,
    )
    # Remove citations, labels, cross-references, and bibliography commands
    text = re.sub(r"\\cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{[^{}]*\}", "", text)
    text = re.sub(r"\\(?:label|ref|eqref|autoref|cref|Cref|pageref|bibliography|bibliographystyle)\{[^{}]*\}", "", text)
    # Neutralize inline math and inline code commands
    text = re.sub(r"(?<!\\)\$[^$\n]+(?<!\\)\$", "MATH", text)
    text = re.sub(r"\\\(.*?\\\)", "MATH", text, flags=re.DOTALL)
    text = re.sub(r"\\texttt\{([^{}]*)\}", "CODE", text)
    # Unwrap common formatting commands (iterate to handle simple nesting)
    for _ in range(3):
        updated = re.sub(
            r"\\(?:textbf|emph|textit|underline|textrm|textsf|textsc)\{([^{}]*)\}",
            r"\1",
            text,
        )
        if updated == text:
            break
        text = updated
    # Remove remaining standalone LaTeX commands (keep punctuation/spacing)
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    # Collapse leftover braces and excessive horizontal spaces while preserving paragraph breaks
    text = re.sub(r"[{}]", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


_LATEX_INPUT_RE = re.compile(r"\\(?:input|include)\s*\{([^{}]+)\}")


def resolve_latex_project(
    entry_tex: Path,
    _visited: set[Path] | None = None,
    _root: Path | None = None,
) -> tuple[str, list[str]]:
    """
    Recursively expand \\input{...} and \\include{...} directives in a multi-file LaTeX project.
    Guards against cyclic includes and leaves missing targets untouched.
    """
    resolved = entry_tex.resolve()
    visited = set() if _visited is None else _visited
    root_dir = resolved.parent if _root is None else _root
    if resolved in visited:
        return "", []
    visited.add(resolved)

    raw_text = resolved.read_text(encoding="utf-8")
    included_paths: list[str] = []
    output_lines: list[str] = []

    for line in raw_text.splitlines(keepends=True):
        # Split off unescaped % comment so commented \input{...} is ignored
        comment_match = re.search(r"(?<!\\)%", line)
        code_part = line[: comment_match.start()] if comment_match else line
        comment_part = line[comment_match.start() :] if comment_match else ""

        if not _LATEX_INPUT_RE.search(code_part):
            output_lines.append(line)
            continue

        def _replace_directive(match: re.Match[str]) -> str:
            target = match.group(1).strip()
            candidate = resolved.parent / target
            if candidate.suffix.lower() != ".tex" and not candidate.exists():
                candidate = candidate.with_suffix(".tex")
            if not candidate.exists():
                # Try resolving relative to project entry directory
                alt = root_dir / target
                if alt.suffix.lower() != ".tex" and not alt.exists():
                    alt = alt.with_suffix(".tex")
                if alt.exists():
                    candidate = alt
                else:
                    return match.group(0)
            sub_resolved = candidate.resolve()
            if sub_resolved in visited:
                return ""
            try:
                rel_label = str(sub_resolved.relative_to(root_dir)).replace("\\", "/")
            except ValueError:
                rel_label = str(sub_resolved).replace("\\", "/")
            included_paths.append(rel_label)
            sub_text, nested_includes = resolve_latex_project(
                sub_resolved, _visited=visited, _root=root_dir
            )
            included_paths.extend(nested_includes)
            return sub_text

        expanded_code = _LATEX_INPUT_RE.sub(_replace_directive, code_part)
        output_lines.append(expanded_code + comment_part)

    return "".join(output_lines), included_paths


def load_document(
    filepath: str,
    follow_includes: bool = True,
) -> tuple[str, str, str]:
    """Return (raw_text, prose_text, ext)."""
    path = Path(filepath)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {filepath}")
    ext = path.suffix.lower()
    if ext == ".docx":
        raw = read_docx_text(path)
        return raw, raw, ext
    if ext == ".tex" and follow_includes:
        raw, _ = resolve_latex_project(path)
        return raw, strip_latex_to_prose(raw), ext
    raw = path.read_text(encoding="utf-8")
    if ext in {".md", ".markdown", ".mdx"}:
        return raw, strip_markdown_to_prose(raw), ext
    if ext == ".tex":
        return raw, strip_latex_to_prose(raw), ext
    return raw, raw, ext


# ─── Language, Mode & Segmentation Helpers ──────────────────────────────────

def detect_language(text: str) -> str:
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    alnum = sum(1 for ch in text if ch.isalnum())
    if alnum == 0:
        return "zh"
    return "zh" if (cjk / alnum) >= 0.12 else "en"


def infer_mode(raw_text: str, requested_mode: str) -> str:
    if requested_mode != "auto":
        return requested_mode
    academic_signals = [
        r"\[\d+(?:\s*[-,–]\s*\d+)*\]",
        r"\b(?:et\s+al\.|abstract|methodology|p\s*<\s*0\.0\d)\b",
        r"\\(?:cite[a-zA-Z]*|begin\{(?:equation|align|figure|table|document)\}|section)\b",
        r"(?:摘要|关键词|引言|文献综述|本研究|本文方法|实验结果|方差分析)",
    ]
    hits = sum(1 for pat in academic_signals if re.search(pat, raw_text, re.IGNORECASE))
    if hits >= 2:
        return "academic"
    if "```" in raw_text or re.search(r"\b(?:API|CLI|JSON|HTTP|SQL|SDK)\b", raw_text):
        return "technical"
    return "general"


def split_paragraphs(text: str) -> list[str]:
    paras = re.split(r"\n\s*\n", text.strip())
    return [p.strip() for p in paras if p.strip()]


def split_sentences(text: str, lang: str) -> list[str]:
    if lang == "zh":
        parts = re.split(r"[。！？!?；;\n]+", text)
        return [s.strip() for s in parts if len(re.sub(r"\W", "", s)) >= 2]
    # Protect common abbreviations (et al., Fig., Eq., e.g., i.e., vs., Dr.)
    protected = re.sub(
        r"\b(et\s+al|Fig|Figs|Eq|Eqs|Dr|Prof|vs|e\.g|i\.e|cf|ca|approx)\.",
        r"\1<DOT>",
        text,
        flags=re.IGNORECASE,
    )
    parts = re.split(r"(?<=[.!?])\s+|\n+", protected)
    restored = [p.replace("<DOT>", ".").strip() for p in parts]
    return [s for s in restored if len(s.split()) >= 2]


def sentence_length(sent: str, lang: str) -> int:
    if lang == "zh":
        return len(re.sub(r"[，。！？；：、“”‘’（）【】《》\s,.!?;:\"'()\[\]-]", "", sent))
    return len(sent.split())


# ─── Core Multi-Dimensional Analyzer ────────────────────────────────────────

def analyze_formatting_tells(raw_text: str) -> dict[str, Any]:
    bold_colon_bullets = re.findall(
        r"^[ \t]*(?:[-*+]|\d+\.)[ \t]+\*\*[^*\n]{1,45}[：:]\*\*[ \t]*\S",
        raw_text,
        flags=re.MULTILINE,
    )
    bold_colon_alt = re.findall(
        r"^[ \t]*(?:[-*+]|\d+\.)[ \t]+\*\*[^*\n]{1,45}\*\*[：:][ \t]*\S",
        raw_text,
        flags=re.MULTILINE,
    )
    emoji_headings = re.findall(
        r"^[ \t]*#{1,6}[ \t]+[^\w\s#`\"'(\[<]{1,3}[ \t]*.+$",
        raw_text,
        flags=re.MULTILINE,
    )
    inline_enum_runs = re.findall(
        r"[（(]1[）)][^\n]{2,80}[（(]2[）)][^\n]{2,80}[（(]3[）)]",
        raw_text,
    )
    # Heading echoed immediately in first line
    heading_echoes = 0
    for m in re.finditer(r"^#{1,6}[ \t]+(.+?)\s*\n+([^\n#>`|-]{3,90})", raw_text, flags=re.MULTILINE):
        h_clean = re.sub(r"\W+", "", m.group(1).lower())
        first_sent = re.split(r"[。！？.!?]", m.group(2))[0]
        s_clean = re.sub(r"\W+", "", first_sent.lower())
        if len(h_clean) >= 4 and len(s_clean) <= len(h_clean) * 2 + 8 and h_clean in s_clean:
            heading_echoes += 1

    total_bold_colon = len(bold_colon_bullets) + len(bold_colon_alt)
    return {
        "bold_colon_bullets": total_bold_colon,
        "emoji_headings": len(emoji_headings),
        "inline_enum_triads": len(inline_enum_runs),
        "heading_echoes": heading_echoes,
    }


def analyze_burstiness_and_fragments(paragraphs: list[str], lang: str) -> dict[str, Any]:
    lengths: list[int] = []
    telegraph_paras = 0
    long_sentences: list[str] = []
    extreme_short_limit = 12 if lang == "zh" else 6
    long_limit = 45 if lang == "zh" else 48

    for para in paragraphs:
        sents = split_sentences(para, lang)
        p_lens = [sentence_length(s, lang) for s in sents]
        lengths.extend(p_lens)
        for s, slen in zip(sents, p_lens):
            if slen > long_limit:
                long_sentences.append(s[:60] + ("..." if len(s) > 60 else ""))

        if len(p_lens) >= 3:
            run = 0
            for slen in p_lens:
                if 0 < slen <= extreme_short_limit:
                    run += 1
                    if run >= 3:
                        telegraph_paras += 1
                        break
                else:
                    run = 0

    unit = "chars" if lang == "zh" else "words"
    if len(lengths) < 3:
        return {
            "sentence_count": len(lengths),
            "avg_len": round(sum(lengths) / max(len(lengths), 1), 1) if lengths else 0.0,
            "std_len": 0.0,
            "cv": 0.0,
            "unit": unit,
            "risk": "insufficient_data",
            "telegraph_fragment_paras": telegraph_paras,
            "overlong_sentences": long_sentences,
        }

    avg_len = sum(lengths) / len(lengths)
    variance = sum((x - avg_len) ** 2 for x in lengths) / len(lengths)
    std_len = variance ** 0.5
    cv = std_len / max(avg_len, 1.0)

    if len(lengths) < 5:
        risk = "medium" if cv < 0.22 else "low"
    elif cv < 0.26:
        risk = "high"
    elif cv < 0.36:
        risk = "medium"
    else:
        risk = "low"

    return {
        "sentence_count": len(lengths),
        "avg_len": round(avg_len, 1),
        "std_len": round(std_len, 1),
        "cv": round(cv, 3),
        "unit": unit,
        "risk": risk,
        "telegraph_fragment_paras": telegraph_paras,
        "overlong_sentences": long_sentences[:10],
    }


def analyze_para_symmetry(paragraphs: list[str]) -> dict[str, Any]:
    lens = [len(p) for p in paragraphs if len(p) >= 20]
    if len(lens) < 3:
        return {"symmetrical_runs": [], "risk": "low"}
    runs: list[int] = []
    cur = 0
    for i in range(1, len(lens)):
        dev = abs(lens[i] - lens[i - 1]) / max(lens[i - 1], 1)
        if dev < 0.20:
            cur += 1
        else:
            if cur >= 2:
                runs.append(cur + 1)
            cur = 0
    if cur >= 2:
        runs.append(cur + 1)
    return {
        "symmetrical_runs": runs,
        "risk": "medium" if runs else "low",
    }


def analyze_dashes(paragraphs: list[str], lang: str) -> dict[str, Any]:
    total = 0
    over_limit_paras = 0
    for para in paragraphs:
        if lang == "zh":
            cnt = para.count("——") + len(re.findall(r"\s--\s", para))
        else:
            cnt = para.count("—") + len(re.findall(r"\s--\s", para))
        total += cnt
        if cnt >= 2:
            over_limit_paras += 1
    return {
        "total_em_dashes": total,
        "over_limit_paras": over_limit_paras,
        "risk": "high" if over_limit_paras > 0 else "low",
    }


def analyze_en_style_signals(prose: str) -> dict[str, Any]:
    """Measure English syntactic compression, participial tails, and voice/tense variety."""
    tokens = re.findall(r"[A-Za-z0-9'-]+", prose)
    word_count = len(tokens)
    fw_count = sum(1 for tok in tokens if tok.lower() in EN_FUNCTION_WORDS)
    function_word_ratio = round(fw_count / max(word_count, 1), 3)

    compression_verbs = EN_COMPRESSION_VERB_RE.findall(prose)

    participial_ing_tails: list[str] = []
    for m in EN_PARTICIPIAL_TAIL_RE.finditer(prose):
        verb = m.group(1).lower()
        if verb not in _PARTICIPIAL_STOPWORDS:
            participial_ing_tails.append(m.group(0).strip())

    passive_count = len(EN_PASSIVE_RE.findall(prose))
    present_perfect_count = len(EN_PRESENT_PERFECT_RE.findall(prose))

    return {
        "word_count": word_count,
        "function_word_ratio": function_word_ratio,
        "compression_verbs": compression_verbs,
        "participial_ing_tails": participial_ing_tails,
        "passive_count": passive_count,
        "present_perfect_count": present_perfect_count,
    }


def _classify_zh_opening(sent: str) -> str:
    cleaned = re.sub(r"^[“\"'‘（(\s]+", "", sent.strip())
    for bucket, pat in _ZH_OPENING_BUCKETS:
        if pat.match(cleaned):
            return bucket
    cjk_chars = "".join(ch for ch in cleaned if "\u4e00" <= ch <= "\u9fff")
    return f"prefix:{cjk_chars[:2]}" if len(cjk_chars) >= 2 else "other"


def analyze_zh_style_signals(prose: str, paragraphs: list[str]) -> dict[str, Any]:
    """
    Detect covert/implicit Chinese AIGC statistical fingerprints:
      1. Uniform comma-delimited clause pacing (CV of clause lengths)
      2. Sentence-opening syntactic isomorphism (consecutive identical opening buckets)
      3. High-frequency skeleton token density per 100 CJK chars
    """
    cjk_total = sum(1 for ch in prose if "\u4e00" <= ch <= "\u9fff")

    # 1. Clause-pacing CV (comma/semicolon/colon delimited clauses >= 4 CJK chars)
    clause_lens: list[int] = []
    for raw_clause in re.split(r"[，,；;：:。！？!?]+", prose):
        cjk_len = sum(1 for ch in raw_clause if "\u4e00" <= ch <= "\u9fff")
        if cjk_len >= 4:
            clause_lens.append(cjk_len)

    if len(clause_lens) >= 2:
        c_avg = sum(clause_lens) / len(clause_lens)
        c_var = sum((x - c_avg) ** 2 for x in clause_lens) / len(clause_lens)
        clause_cv = round((c_var ** 0.5) / max(c_avg, 1e-6), 3)
    else:
        clause_cv = 0.0

    # 2. Sentence-opening isomorphism
    all_sents: list[str] = []
    for para in paragraphs:
        all_sents.extend(split_sentences(para, "zh"))
    buckets = [_classify_zh_opening(s) for s in all_sents]
    max_consec_run = 0
    max_run_bucket = ""
    cur_run = 0
    prev_b = ""
    for b in buckets:
        if b == "other":
            cur_run = 0
            prev_b = ""
            continue
        if b == prev_b:
            cur_run += 1
        else:
            cur_run = 1
            prev_b = b
        if cur_run > max_consec_run:
            max_consec_run = cur_run
            max_run_bucket = b

    non_other = [b for b in buckets if b != "other"]
    dominant_bucket = ""
    dominant_ratio = 0.0
    if non_other:
        counts: dict[str, int] = {}
        for b in non_other:
            counts[b] = counts.get(b, 0) + 1
        dominant_bucket, top_cnt = max(counts.items(), key=lambda kv: kv[1])
        dominant_ratio = round(top_cnt / len(non_other), 3)

    # 3. Skeleton density per 100 CJK chars
    skeleton_hits = ZH_SKELETON_RE.findall(prose)
    skeleton_per_100 = round(len(skeleton_hits) / max(cjk_total, 1) * 100, 2) if cjk_total > 0 else 0.0

    return {
        "cjk_chars": cjk_total,
        "clause_count": len(clause_lens),
        "clause_pacing_cv": clause_cv,
        "sentence_count": len(all_sents),
        "opening_max_consecutive_run": max_consec_run,
        "opening_max_run_bucket": max_run_bucket,
        "opening_dominant_bucket": dominant_bucket,
        "opening_dominant_ratio": dominant_ratio,
        "skeleton_hits": len(skeleton_hits),
        "skeleton_per_100_cjk": skeleton_per_100,
    }


def _unit_size(text: str, lang: str) -> int:
    if lang == "zh":
        return sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return len(text.split())


def analyze_sliding_windows(
    paragraphs: list[str],
    lang: str,
    mode: str,
) -> dict[str, Any]:
    """
    Scan long documents with overlapping sliding windows (EN 250w / ZH 400 CJK chars, 50% step)
    so localized AI paragraphs diluted by human prose still surface as hotspots.
    """
    window_size = 400 if lang == "zh" else 250
    step_size = window_size // 2
    para_sizes = [_unit_size(p, lang) for p in paragraphs]
    total_size = sum(para_sizes)

    if len(paragraphs) < 2 or total_size < int(1.2 * window_size):
        return {
            "enabled": False,
            "window_size": window_size,
            "step_size": step_size,
            "window_count": 0,
            "hot_windows": [],
        }

    windows: list[dict[str, Any]] = []
    start = 0
    seen_spans: set[tuple[int, int]] = set()
    while start < len(paragraphs):
        acc = 0
        end = start
        while end < len(paragraphs) and (acc < window_size or end == start):
            acc += para_sizes[end]
            end += 1
        span = (start + 1, end)  # 1-indexed inclusive
        if span not in seen_spans:
            seen_spans.add(span)
            win_prose = "\n\n".join(paragraphs[start:end])
            win_res = analyze_text(
                win_prose,
                prose_text=win_prose,
                mode=mode,
                lang=lang,
                _skip_windows=True,
            )
            sig_cnt = win_res["summary"]["high_issues"] + win_res["summary"]["medium_issues"]
            top_rules = [x["rule_id"] for x in win_res["ai_tell_issues"][:4]]
            windows.append(
                {
                    "paragraphs": f"P{span[0]}-P{span[1]}",
                    "start_paragraph": span[0],
                    "end_paragraph": span[1],
                    "size": acc,
                    "risk": win_res["summary"]["overall_risk"],
                    "high_issues": win_res["summary"]["high_issues"],
                    "medium_issues": win_res["summary"]["medium_issues"],
                    "signal_count": sig_cnt,
                    "rules": top_rules,
                }
            )
        if end >= len(paragraphs):
            break
        # Advance by at least step_size (minimum 1 paragraph)
        moved = 0
        next_start = start
        while next_start < end and moved < step_size:
            moved += para_sizes[next_start]
            next_start += 1
        start = max(next_start, start + 1)

    hot_windows = [w for w in windows if w["signal_count"] >= 2 or w["high_issues"] >= 1]
    return {
        "enabled": True,
        "window_size": window_size,
        "step_size": step_size,
        "window_count": len(windows),
        "hot_windows": hot_windows,
    }


def analyze_text(
    raw_text: str,
    prose_text: str | None = None,
    mode: str = "auto",
    lang: str = "auto",
    _skip_windows: bool = False,
) -> dict[str, Any]:
    prose = strip_markdown_to_prose(raw_text) if prose_text is None else prose_text
    detected_lang = detect_language(prose or raw_text) if lang == "auto" else lang
    resolved_mode = infer_mode(raw_text, mode)
    paragraphs = split_paragraphs(prose)
    issues: list[dict[str, Any]] = []
    over_reduction_issues: list[dict[str, Any]] = []

    def add_issue(
        rule_id: str,
        severity: str,
        desc: str,
        suggestion: str,
        matches: list[str],
        para_idx: int | None = None,
        is_over_reduction: bool = False,
    ) -> None:
        entry = {
            "rule_id": rule_id,
            "severity": severity,
            "paragraph": para_idx,
            "description": desc,
            "suggestion": suggestion,
            "matches": matches[:8],
            "count": len(matches),
        }
        if is_over_reduction:
            over_reduction_issues.append(entry)
        else:
            issues.append(entry)

    # 1. Macro stats
    burst = analyze_burstiness_and_fragments(paragraphs, detected_lang)
    if burst["risk"] == "high":
        add_issue(
            "low_burstiness",
            "high",
            f"Sentence lengths are overly uniform (CV={burst['cv']} < 0.26, avg={burst['avg_len']} {burst['unit']}).",
            "Alternate medium-long mechanism clauses with concise judgments (target CV 0.40-0.55).",
            [f"CV={burst['cv']}"],
        )
    elif burst["risk"] == "medium":
        add_issue(
            "low_burstiness",
            "medium",
            f"Sentence length variation is slightly flat (CV={burst['cv']}).",
            "Merge closely linked short clauses or split multi-claim long sentences to vary rhythm.",
            [f"CV={burst['cv']}"],
        )

    if burst["telegraph_fragment_paras"] > 0:
        add_issue(
            "telegraph_over_fragmentation",
            "high",
            f"Detected {burst['telegraph_fragment_paras']} paragraph(s) with >=3 consecutive ultra-short telegraph fragments.",
            "Combine closely related fragments into complete, natural prose sentences.",
            [f"{burst['telegraph_fragment_paras']} paragraph(s)"],
            is_over_reduction=True,
        )

    if burst["overlong_sentences"]:
        add_issue(
            "overlong_sentences",
            "medium",
            f"Found {len(burst['overlong_sentences'])} bloated sentence(s) exceeding length comfort threshold.",
            "Prune filler modifiers or split where a sentence carries two distinct propositions.",
            burst["overlong_sentences"],
        )

    symmetry = analyze_para_symmetry(paragraphs)
    if symmetry["symmetrical_runs"]:
        add_issue(
            "paragraph_symmetry",
            "medium",
            f"Consecutive paragraphs have nearly identical lengths (runs: {symmetry['symmetrical_runs']}).",
            "Break mechanical paragraph symmetry by merging coupled points or separating caveats.",
            [str(r) for r in symmetry["symmetrical_runs"]],
        )

    dashes = analyze_dashes(paragraphs, detected_lang)
    if dashes["over_limit_paras"] > 0 and resolved_mode in {"academic", "technical"}:
        add_issue(
            "em_dash_overuse",
            "high",
            f"{dashes['over_limit_paras']} paragraph(s) contain >=2 em-dashes (total={dashes['total_em_dashes']}).",
            "Keep at most 1 em-dash per paragraph; replace extras with commas, colons, parentheses, or periods.",
            [f"{dashes['over_limit_paras']} paragraph(s)"],
            is_over_reduction=True,
        )
    elif dashes["over_limit_paras"] > 0:
        add_issue(
            "em_dash_overuse",
            "medium",
            f"{dashes['over_limit_paras']} paragraph(s) use >=2 em-dashes.",
            "Replace repetitive em-dashes unless matching an explicit author voice sample.",
            [f"{dashes['over_limit_paras']} paragraph(s)"],
        )

    fmt = analyze_formatting_tells(raw_text)
    if fmt["bold_colon_bullets"] >= 2:
        add_issue(
            "bold_colon_bullets",
            "high",
            f"Found {fmt['bold_colon_bullets']} decorative '- **Label:** ...' list items.",
            "Convert decorative bold-label lists into cohesive prose unless writing an API/config reference.",
            [f"{fmt['bold_colon_bullets']} items"],
        )
    if fmt["emoji_headings"] > 0:
        add_issue(
            "emoji_headings",
            "medium",
            f"Found {fmt['emoji_headings']} heading(s) decorated with emojis/icons.",
            "Remove decorative emojis from headings.",
            [f"{fmt['emoji_headings']} heading(s)"],
        )
    if fmt["inline_enum_triads"] > 0:
        add_issue(
            "inline_numbered_triads",
            "high",
            f"Found {fmt['inline_enum_triads']} inline '(1)...(2)...(3)...' symmetrical enumeration(s).",
            "Unpack mechanical (1)(2)(3) inline lists into primary-vs-secondary or causal prose.",
            [f"{fmt['inline_enum_triads']} triad(s)"],
        )
    if fmt["heading_echoes"] > 0:
        add_issue(
            "heading_echo_first_sentence",
            "medium",
            f"Found {fmt['heading_echoes']} section(s) where the opening line merely restates the heading.",
            "Delete the redundant echo sentence and start directly with concrete content.",
            [f"{fmt['heading_echoes']} section(s)"],
        )

    # 2. Paragraph-by-paragraph language-specific analysis
    para_reports: list[dict[str, Any]] = []

    for idx, para in enumerate(paragraphs, start=1):
        p_high = 0
        p_med = 0
        p_notes: list[str] = []

        if detected_lang == "zh":
            # High clichés
            cliche_hits: list[str] = []
            for pat in ZH_HIGH_CLICHES:
                cliche_hits.extend(m.group(0) for m in re.finditer(pat, para))
            if cliche_hits:
                p_high += len(cliche_hits)
                p_notes.append(f"AI套话/拔高({len(cliche_hits)})")
                add_issue(
                    "zh_high_cliche",
                    "high",
                    "High-risk Chinese AIGC template or hollow cliché.",
                    "Delete empty staging/applause and state the concrete mechanism, scope, or metric.",
                    cliche_hits,
                    para_idx=idx,
                )

            # Medium templates
            med_hits: list[str] = []
            for pat in ZH_MEDIUM_TEMPLATES:
                med_hits.extend(m.group(0) for m in re.finditer(pat, para))
            if med_hits:
                p_med += len(med_hits)
                p_notes.append(f"模板转折/模糊归因({len(med_hits)})")
                add_issue(
                    "zh_template_structure",
                    "medium",
                    "Chinese template transition, paired contrast, or unattributed authority.",
                    "Replace mechanical connectors/contrasts with direct content logic or cited facts.",
                    med_hits,
                    para_idx=idx,
                )

            # Verb+了 chains
            le_hits = [m.group(0) for m in ZH_VERB_LE_RE.finditer(para)]
            if len(le_hits) >= 3 or (len(le_hits) >= 2 and len(para) < 90):
                p_high += 1
                p_notes.append(f"动词+了连用({len(le_hits)})")
                add_issue(
                    "zh_verb_le_chain",
                    "high",
                    f"Dense '动词+了' chain ({len(le_hits)} hits in paragraph {idx}).",
                    "Rotate repairs: drop redundant '了', shift subject to data/object, or nominalize (do NOT turn all into '对…进行').",
                    le_hits,
                    para_idx=idx,
                )

            # X的Y与Z symmetrical noun pairs
            de_yu_hits = [m.group(0) for m in ZH_PAIRED_DE_YU_RE.finditer(para)]
            if len(de_yu_hits) >= 2:
                p_high += 1
                p_notes.append(f"X的Y与Z对偶({len(de_yu_hits)})")
                add_issue(
                    "zh_paired_de_yu_z",
                    "high",
                    f"Repeated 'X的Y与Z' symmetrical noun phrases ({len(de_yu_hits)} hits in paragraph {idx}).",
                    "Break couplet symmetry into asymmetric clauses; avoid replacing with '既…也…'.",
                    de_yu_hits,
                    para_idx=idx,
                )
            elif len(de_yu_hits) == 1:
                p_med += 1

            # Stacked 的 (>=4 per sentence)
            de_heavy_sents = [
                s for s in split_sentences(para, "zh") if s.count("的") >= 4
            ]
            if de_heavy_sents:
                p_med += len(de_heavy_sents)
                p_notes.append(f"层叠'的'({len(de_heavy_sents)}句)")
                add_issue(
                    "zh_stacked_de",
                    "medium",
                    f"Sentence(s) with >=4 '的' modifiers in paragraph {idx}.",
                    "Unpack nested pre-modifiers into two clauses and prune filler '一定的/相关的'.",
                    de_heavy_sents,
                    para_idx=idx,
                )

            # Repeated 在…中
            zai_hits = [m.group(0) for m in ZH_ZAI_ZHONG_RE.finditer(para)]
            if len(zai_hits) >= 2:
                p_med += 1
                p_notes.append(f"'在…中'复读({len(zai_hits)})")
                add_issue(
                    "zh_zai_zhong_repeat",
                    "medium",
                    f"Repeated '在…中' locative frames ({len(zai_hits)}x in paragraph {idx}).",
                    "Drop redundant '在…中' wrappers and let the stage/scenario act directly as subject or topic.",
                    zai_hits,
                    para_idx=idx,
                )

            # 对…进行+动词 cluster (also catches bad repair substitution!)
            jinxing_hits = [m.group(0) for m in ZH_JINXING_RE.finditer(para)]
            if len(jinxing_hits) >= 2:
                p_med += 1
                p_notes.append(f"'进行+动词'堆叠({len(jinxing_hits)})")
                add_issue(
                    "zh_jinxing_dummy_verb",
                    "medium",
                    f"Clustered '对…进行+动词' nominalized verb frames ({len(jinxing_hits)}x in paragraph {idx}).",
                    "Use direct transitive verbs ('测试系统' instead of '对系统进行测试').",
                    jinxing_hits,
                    para_idx=idx,
                )

            # Academic colloquial drift gate
            if resolved_mode == "academic":
                colloq_hits: list[str] = []
                for terms in ZH_COLLOQUIAL_ACADEMIC.values():
                    for term in terms:
                        if term in para:
                            colloq_hits.append(term)
                if colloq_hits:
                    p_high += len(colloq_hits)
                    p_notes.append(f"口语化越界({len(colloq_hits)})")
                    add_issue(
                        "zh_academic_colloquial_drift",
                        "high",
                        f"Colloquial or internet slang detected in academic mode (paragraph {idx}).",
                        "Revert immediately to formal scholarly prose (see references/register-contracts.md).",
                        colloq_hits,
                        para_idx=idx,
                        is_over_reduction=True,
                    )

        else:
            # English lexical & structural checks
            hi_vocab = EN_HIGH_VOCAB_RE.findall(para)
            if hi_vocab:
                p_high += len(hi_vocab)
                p_notes.append(f"high_ai_vocab({len(hi_vocab)})")
                add_issue(
                    "en_high_excess_vocab",
                    "high",
                    f"High-excess LLM fingerprint vocabulary in paragraph {idx} (Kobak/Liang Tier-1).",
                    "Replace with plain, exact verbs and nouns (see references/en-patterns.md §6).",
                    hi_vocab,
                    para_idx=idx,
                )

            mid_vocab = EN_MID_VOCAB_RE.findall(para)
            word_cnt = max(len(para.split()), 1)
            if len(mid_vocab) >= 3 or (len(mid_vocab) / word_cnt * 1000 > 18 and len(mid_vocab) >= 2):
                p_med += 1
                p_notes.append(f"mid_ai_vocab_cluster({len(mid_vocab)})")
                add_issue(
                    "en_mid_vocab_cluster",
                    "medium",
                    f"Dense cluster of LLM-favored style words ({len(mid_vocab)} hits in paragraph {idx}).",
                    "Prune buzzword clusters ('leverage/foster/crucial/utilize/landscape') unless literal domain terms.",
                    mid_vocab,
                    para_idx=idx,
                )

            for rule_id, (sev, regex, tip) in EN_STRUCTURAL_PATTERNS.items():
                s_hits = [m.group(0) for m in regex.finditer(para)]
                if s_hits:
                    if sev == "high":
                        p_high += len(s_hits)
                    else:
                        p_med += len(s_hits)
                    p_notes.append(f"{rule_id}({len(s_hits)})")
                    add_issue(
                        f"en_{rule_id}",
                        sev,
                        f"English structural AI tell '{rule_id}' in paragraph {idx}.",
                        tip,
                        s_hits,
                        para_idx=idx,
                    )

            if resolved_mode == "academic":
                contractions: list[str] = []
                for cre in EN_CONTRACTIONS_RE:
                    contractions.extend(m.group(0) for m in cre.finditer(para))
                if contractions:
                    p_high += 1
                    p_notes.append(f"contractions({len(contractions)})")
                    add_issue(
                        "en_academic_contractions",
                        "high",
                        f"Informal contractions found in English academic mode (paragraph {idx}).",
                        "Expand all contractions ('do not', 'it is', 'cannot') in academic prose.",
                        contractions,
                        para_idx=idx,
                        is_over_reduction=True,
                    )

                en_colloq: list[str] = []
                for cre in EN_COLLOQ_RES.values():
                    en_colloq.extend(cre.findall(para))
                if en_colloq:
                    p_high += len(en_colloq)
                    p_notes.append(f"colloquial_drift({len(en_colloq)})")
                    add_issue(
                        "en_academic_colloquial_drift",
                        "high",
                        f"Colloquial idiom or slang detected in English academic mode (paragraph {idx}).",
                        "Replace conversational phrasing with precise scholarly wording.",
                        en_colloq,
                        para_idx=idx,
                        is_over_reduction=True,
                    )

        p_tier = "high" if p_high >= 2 or (p_high == 1 and p_med >= 2) else ("medium" if (p_high == 1 or p_med >= 2) else "low")
        para_reports.append(
            {
                "paragraph": idx,
                "risk": p_tier,
                "high_signals": p_high,
                "medium_signals": p_med,
                "notes": p_notes,
                "preview": para[:65].replace("\n", " ") + ("..." if len(para) > 65 else ""),
            }
        )

    en_style_signals: dict[str, Any] | None = None
    if detected_lang == "en":
        en_style_signals = analyze_en_style_signals(prose)
        wc = en_style_signals["word_count"]
        fwr = en_style_signals["function_word_ratio"]
        comp_verbs = en_style_signals["compression_verbs"]
        ing_tails = en_style_signals["participial_ing_tails"]
        voice_mix = en_style_signals["passive_count"] + en_style_signals["present_perfect_count"]

        if wc >= 120 and fwr < 0.20:
            add_issue(
                "en_telegraphic_compression",
                "high",
                f"Prose is hyper-compressed / telegraphic (function-word ratio={fwr} < 0.20 across {wc} words).",
                "Restore natural syntactic scaffolding (articles, prepositions, explicit finite clauses) toward 0.24-0.32.",
                [f"function_word_ratio={fwr}"],
            )
        elif wc >= 120 and fwr < 0.225:
            add_issue(
                "en_telegraphic_compression",
                "medium",
                f"Prose has borderline low function-word scaffolding (function-word ratio={fwr}).",
                "Unpack dense noun-verb headlines into full natural clauses.",
                [f"function_word_ratio={fwr}"],
            )

        comp_per_300 = len(comp_verbs) / max(wc, 1) * 300
        if len(comp_verbs) >= 4 or (wc >= 120 and comp_per_300 >= 3.0):
            add_issue(
                "en_llm_compression_verbs",
                "high",
                f"Dense LLM technical-abstract compression verbs ({len(comp_verbs)} hits; {comp_per_300:.1f} per 300 words).",
                "Replace elevated compression verbs (governs/seeds/traverses/evicts/dampens/exhausts) with plain domain verbs.",
                comp_verbs,
            )
        elif len(comp_verbs) >= 2:
            add_issue(
                "en_llm_compression_verbs",
                "medium",
                f"Elevated LLM compression verbs detected ({len(comp_verbs)} hits).",
                "Prefer ordinary engineering verbs ('controls', 'gives', 'is sent over', 'removes', 'consumes').",
                comp_verbs,
            )

        ing_per_250 = len(ing_tails) / max(wc, 1) * 250
        if (wc < 220 and len(ing_tails) >= 3) or (wc >= 120 and ing_per_250 >= 1.8):
            add_issue(
                "en_participial_ing_tails",
                "high",
                f"Frequent comma + '-ing' participial tails ({len(ing_tails)} hits; {ing_per_250:.1f} per 250 words).",
                "Convert trailing ', <verb>ing ...' clauses into explicit finite clauses ('so that', 'which', 'because', 'and thus').",
                ing_tails,
            )
        elif (wc < 220 and len(ing_tails) == 2) or (wc >= 220 and ing_per_250 >= 1.2):
            add_issue(
                "en_participial_ing_tails",
                "medium",
                f"Repeated comma + '-ing' participial tail structures ({len(ing_tails)} hits).",
                "Vary clause linkage using explicit subordinators or split sentences.",
                ing_tails,
            )

        if resolved_mode in {"academic", "technical"} and wc >= 200 and (voice_mix / wc * 250) < 1.0:
            add_issue(
                "en_voice_monotony",
                "medium",
                f"Monotonous simple-present active voice (passives={en_style_signals['passive_count']}, present_perfect={en_style_signals['present_perfect_count']} in {wc} words).",
                "Mix in natural present-perfect ('we have built/verified') and legitimate procedural passives ('is encrypted with', 'was validated').",
                [f"passives={en_style_signals['passive_count']}", f"perfects={en_style_signals['present_perfect_count']}"],
            )

    zh_style_signals: dict[str, Any] | None = None
    if detected_lang == "zh":
        zh_style_signals = analyze_zh_style_signals(prose, paragraphs)
        c_cnt = zh_style_signals["clause_count"]
        c_cv = zh_style_signals["clause_pacing_cv"]
        if c_cnt >= 12 and c_cv < 0.20:
            add_issue(
                "zh_uniform_clause_pacing",
                "high",
                f"Chinese comma-delimited clauses are overly uniform (CV={c_cv} < 0.20 across {c_cnt} clauses).",
                "Break even clause pacing by combining short parallel phrases or inserting a crisp short judgment.",
                [f"clause_cv={c_cv}"],
            )
        elif c_cnt >= 8 and c_cv < 0.25:
            add_issue(
                "zh_uniform_clause_pacing",
                "medium",
                f"Chinese clause pacing is somewhat uniform (CV={c_cv} < 0.25 across {c_cnt} clauses).",
                "Vary comma-clause length so rhythm alternates naturally between concise and detailed segments.",
                [f"clause_cv={c_cv}"],
            )

        run_len = zh_style_signals["opening_max_consecutive_run"]
        dom_ratio = zh_style_signals["opening_dominant_ratio"]
        sent_cnt = zh_style_signals["sentence_count"]
        if sent_cnt >= 4 and (run_len >= 4 or (sent_cnt >= 5 and dom_ratio >= 0.65)):
            add_issue(
                "zh_opening_isomorphism",
                "high",
                f"Consecutive Chinese sentences share isomorphic openings (max_run={run_len} [{zh_style_signals['opening_max_run_bucket']}], dominant={dom_ratio}).",
                "Alternate sentence openings between subject, observation, condition, and concrete finding.",
                [f"run={run_len}:{zh_style_signals['opening_max_run_bucket']}", f"dominant={dom_ratio}"],
            )
        elif sent_cnt >= 4 and (run_len == 3 or (sent_cnt >= 5 and dom_ratio >= 0.55)):
            add_issue(
                "zh_opening_isomorphism",
                "medium",
                f"Repeated Chinese sentence-opening pattern (max_run={run_len} [{zh_style_signals['opening_max_run_bucket']}], dominant={dom_ratio}).",
                "Vary the syntactic lead-in of adjacent sentences instead of repeating the same frame.",
                [f"run={run_len}:{zh_style_signals['opening_max_run_bucket']}"],
            )

        cjk_len = zh_style_signals["cjk_chars"]
        skel_rate = zh_style_signals["skeleton_per_100_cjk"]
        if cjk_len >= 180 and skel_rate >= 6.5:
            add_issue(
                "zh_skeleton_density",
                "high",
                f"High density of Chinese LLM skeleton tokens ({skel_rate}/100 CJK chars >= 6.5; {zh_style_signals['skeleton_hits']} hits).",
                "Trim boilerplate frame words (通过/基于/实现/有效/显著/该/其/从而/进行) and use concrete domain verbs.",
                [f"skeleton_per_100={skel_rate}"],
            )
        elif cjk_len >= 180 and skel_rate >= 5.0:
            add_issue(
                "zh_skeleton_density",
                "medium",
                f"Elevated density of Chinese skeleton tokens ({skel_rate}/100 CJK chars >= 5.0).",
                "Replace generic frame connectors with direct causal or empirical phrasing.",
                [f"skeleton_per_100={skel_rate}"],
            )

    sliding_windows: dict[str, Any] | None = None
    if not _skip_windows:
        sliding_windows = analyze_sliding_windows(paragraphs, detected_lang, resolved_mode)
        hot_wins = sliding_windows["hot_windows"]
        if hot_wins:
            win_labels = [f"{w['paragraphs']}({w['risk']}:{w['signal_count']})" for w in hot_wins]
            add_issue(
                "sliding_window_hotspot",
                "high" if len(hot_wins) >= 2 else "medium",
                f"Sliding-window scan flagged {len(hot_wins)}/{sliding_windows['window_count']} localized hotspot window(s) "
                f"(size={sliding_windows['window_size']} {'CJK chars' if detected_lang == 'zh' else 'words'}).",
                "Prioritize rewriting the flagged paragraph spans to eliminate localized AI pockets.",
                win_labels,
            )

    high_cnt = sum(1 for x in issues if x["severity"] == "high")
    high_signal_hits = sum(x["count"] for x in issues if x["severity"] == "high")
    med_cnt = sum(1 for x in issues if x["severity"] == "medium")
    over_cnt = len(over_reduction_issues)

    if high_cnt >= 2 or high_signal_hits >= 3 or (high_cnt >= 1 and med_cnt >= 2) or over_cnt > 0:
        overall_risk = "high"
    elif high_cnt >= 1 or med_cnt >= 2:
        overall_risk = "medium"
    else:
        overall_risk = "low"

    metrics_payload: dict[str, Any] = {
        "burstiness": burst,
        "paragraph_symmetry": symmetry,
        "dashes": dashes,
        "formatting": fmt,
    }
    if en_style_signals is not None:
        metrics_payload["en_style_signals"] = en_style_signals
    if zh_style_signals is not None:
        metrics_payload["zh_style_signals"] = zh_style_signals
    if sliding_windows is not None:
        metrics_payload["sliding_windows"] = sliding_windows

    return {
        "summary": {
            "language": detected_lang,
            "mode": resolved_mode,
            "raw_chars": len(raw_text),
            "prose_chars": len(prose),
            "paragraphs": len(paragraphs),
            "sentences": burst["sentence_count"],
            "overall_risk": overall_risk,
            "high_issues": high_cnt,
            "medium_issues": med_cnt,
            "over_reduction_issues": over_cnt,
        },
        "metrics": metrics_payload,
        "paragraph_triage": para_reports,
        "ai_tell_issues": issues,
        "over_reduction_warnings": over_reduction_issues,
    }


# ─── CLI Formatting ─────────────────────────────────────────────────────────

def format_report(result: dict[str, Any]) -> str:
    s = result["summary"]
    b = result["metrics"]["burstiness"]
    lines = [
        "=" * 68,
        "  DeAI Diagnostic Scan Report",
        "=" * 68,
        f"Language : {s['language'].upper()}   |   Register Mode : {s['mode']}",
        f"Length   : {s['prose_chars']} prose chars ({s['paragraphs']} paragraphs, {s['sentences']} sentences)",
        f"Burstiness CV : {b['cv']} (avg {b['avg_len']} {b['unit']}, std {b['std_len']}) -> [{b['risk'].upper()}]",
        f"Overall Risk  : {s['overall_risk'].upper()} "
        f"(High AI Tells: {s['high_issues']}, Medium: {s['medium_issues']}, "
        f"Over-Reduction Alerts: {s['over_reduction_issues']})",
    ]
    en_sig = result["metrics"].get("en_style_signals")
    if en_sig:
        lines.append(
            f"EN Style      : Function-Word Ratio={en_sig['function_word_ratio']} | "
            f"Passives/Perfects={en_sig['passive_count']}/{en_sig['present_perfect_count']} | "
            f"Participial -ing Tails={len(en_sig['participial_ing_tails'])} | "
            f"Compressed Verbs={len(en_sig['compression_verbs'])}"
        )
    zh_sig = result["metrics"].get("zh_style_signals")
    if zh_sig:
        lines.append(
            f"ZH Style      : Clause-Pacing CV={zh_sig['clause_pacing_cv']} ({zh_sig['clause_count']} clauses) | "
            f"Opening Run={zh_sig['opening_max_consecutive_run']} | "
            f"Skeleton={zh_sig['skeleton_per_100_cjk']}/100 CJK"
        )
    sw = result["metrics"].get("sliding_windows")
    if sw and sw.get("enabled"):
        hot_str = ", ".join(f"{w['paragraphs']}({w['risk']})" for w in sw["hot_windows"]) or "None"
        lines.append(
            f"Windows       : {sw['window_count']} window(s) @ {sw['window_size']} | Hotspots: {hot_str}"
        )
    lines.append("")

    flagged_paras = [p for p in result["paragraph_triage"] if p["risk"] in {"high", "medium"}]
    if flagged_paras:
        lines.append("-" * 68)
        lines.append("Paragraph Risk Triage (Focus rewrites on HIGH/MEDIUM; leave LOW intact):")
        for p in flagged_paras:
            tags = ", ".join(p["notes"]) if p["notes"] else "statistical rhythm"
            lines.append(f"  [P{p['paragraph']} | {p['risk'].upper()}] {tags}")
            lines.append(f"      \"{p['preview']}\"")
        lines.append("")

    if result["ai_tell_issues"]:
        lines.append("-" * 68)
        lines.append("Detected AI Fingerprints:")
        for i, item in enumerate(result["ai_tell_issues"], start=1):
            loc = f" (P{item['paragraph']})" if item["paragraph"] else ""
            lines.append(f"  {i}. [{item['severity'].upper()}]{loc} {item['rule_id']}: {item['description']}")
            lines.append(f"     Matches : {item['matches']}")
            lines.append(f"     Fix     : {item['suggestion']}")
        lines.append("")

    if result["over_reduction_warnings"]:
        lines.append("-" * 68)
        lines.append("OVER-REDUCTION / REGISTER VIOLATIONS (Must Revert Before Delivery!):")
        for i, item in enumerate(result["over_reduction_warnings"], start=1):
            loc = f" (P{item['paragraph']})" if item["paragraph"] else ""
            lines.append(f"  !{i}. [GATE]{loc} {item['rule_id']}: {item['description']}")
            lines.append(f"     Matches : {item['matches']}")
            lines.append(f"     Action  : {item['suggestion']}")
        lines.append("")

    if not result["ai_tell_issues"] and not result["over_reduction_warnings"]:
        lines.append("Clean: No significant AI structural tells or register violations detected.")

    lines.append("=" * 68)
    return "\n".join(lines)


_BATCH_EXTENSIONS = {".txt", ".md", ".markdown", ".mdx", ".tex", ".docx"}
_BATCH_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist"}


def scan_directory(
    dir_path: Path,
    mode: str = "auto",
    lang: str = "auto",
    recursive: bool = True,
    follow_includes: bool = True,
) -> dict[str, Any]:
    """Batch-scan supported prose files under a directory and return aggregate metrics."""
    if not dir_path.is_dir():
        raise NotADirectoryError(f"Not a directory: {dir_path}")

    candidates: list[Path] = []
    if recursive:
        for p in sorted(dir_path.rglob("*")):
            if any(part in _BATCH_SKIP_DIRS for part in p.parts):
                continue
            if p.is_file() and p.suffix.lower() in _BATCH_EXTENSIONS:
                candidates.append(p)
    else:
        for p in sorted(dir_path.iterdir()):
            if p.is_file() and p.suffix.lower() in _BATCH_EXTENSIONS:
                candidates.append(p)

    file_entries: list[dict[str, Any]] = []
    high_files = 0
    med_files = 0
    low_files = 0
    total_high_issues = 0
    total_over_red = 0

    for fp in candidates:
        rel = str(fp.relative_to(dir_path)).replace("\\", "/")
        try:
            raw, prose, ext = load_document(str(fp), follow_includes=follow_includes)
            res = analyze_text(raw, prose_text=prose, mode=mode, lang=lang)
            s = res["summary"]
            risk = s["overall_risk"]
            if risk == "high":
                high_files += 1
            elif risk == "medium":
                med_files += 1
            else:
                low_files += 1
            total_high_issues += s["high_issues"]
            total_over_red += s["over_reduction_issues"]
            file_entries.append(
                {
                    "path": rel,
                    "ext": ext,
                    "language": s["language"],
                    "mode": s["mode"],
                    "overall_risk": risk,
                    "high_issues": s["high_issues"],
                    "medium_issues": s["medium_issues"],
                    "over_reduction_issues": s["over_reduction_issues"],
                    "burstiness_cv": res["metrics"]["burstiness"]["cv"],
                    "sentences": s["sentences"],
                }
            )
        except Exception as exc:
            file_entries.append({"path": rel, "error": str(exc)})

    return {
        "directory": str(dir_path),
        "summary": {
            "total_files": len(candidates),
            "high_risk_files": high_files,
            "medium_risk_files": med_files,
            "low_risk_files": low_files,
            "total_high_issues": total_high_issues,
            "total_over_reduction_issues": total_over_red,
        },
        "files": file_entries,
    }


def format_directory_report(batch: dict[str, Any]) -> str:
    s = batch["summary"]
    lines = [
        "=" * 72,
        "  DeAI Batch Directory Scan Report",
        "=" * 72,
        f"Directory : {batch['directory']}",
        f"Files     : {s['total_files']} total "
        f"(HIGH={s['high_risk_files']}, MEDIUM={s['medium_risk_files']}, LOW={s['low_risk_files']})",
        f"Totals    : High AI Tells={s['total_high_issues']} | Over-Reduction Alerts={s['total_over_reduction_issues']}",
        "-" * 72,
    ]
    for entry in batch["files"]:
        if "error" in entry:
            lines.append(f"  [ERR ] {entry['path']} -> {entry['error']}")
            continue
        risk = entry["overall_risk"].upper()
        lines.append(
            f"  [{risk:6s}] {entry['path']:40s} "
            f"({entry['language']}/{entry['mode']:9s}) "
            f"hi={entry['high_issues']} med={entry['medium_issues']} "
            f"over={entry['over_reduction_issues']} cv={entry['burstiness_cv']}"
        )
    lines.append("=" * 72)
    return "\n".join(lines)


def configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    elif sys.platform == "win32":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")


def main() -> int:
    configure_stdio()
    parser = argparse.ArgumentParser(
        description="DeAI bilingual AST-aware AIGC fingerprint & register scanner."
    )
    parser.add_argument("positional_file", nargs="?", help="Path to .txt, .md, .tex, .docx file or directory")
    parser.add_argument("--file", "-f", dest="opt_file", help="Path to .txt, .md, .tex, .docx file or directory")
    parser.add_argument("--text", "-t", help="Inline text string to scan")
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
        "--no-follow-includes",
        action="store_true",
        help="Do not recursively expand LaTeX \\input/\\include directives",
    )
    parser.add_argument("--json", action="store_true", help="Output full structured JSON")
    parser.add_argument("--quiet", action="store_true", help="Output compact JSON summary only")
    parser.add_argument(
        "--fail-on-high",
        action="store_true",
        help="Exit with code 1 if high-severity tells or over-reduction violations exist (for CI)",
    )
    args = parser.parse_args()

    target_file = args.opt_file or args.positional_file
    if target_file:
        target_path = Path(target_file)
        if target_path.is_dir():
            batch = scan_directory(
                target_path,
                mode=args.mode,
                lang=args.lang,
                follow_includes=not args.no_follow_includes,
            )
            if args.json:
                print(json.dumps(batch, ensure_ascii=False, indent=2))
            elif args.quiet:
                print(json.dumps(batch["summary"], ensure_ascii=False))
            else:
                print(format_directory_report(batch))
            if args.fail_on_high and (
                batch["summary"]["total_high_issues"] > 0
                or batch["summary"]["total_over_reduction_issues"] > 0
            ):
                return 1
            return 0
        try:
            raw_text, prose_text, _ = load_document(
                target_file, follow_includes=not args.no_follow_includes
            )
        except Exception as exc:
            print(f"Error loading file: {exc}", file=sys.stderr)
            return 2
    elif args.text is not None:
        raw_text = args.text
        prose_text = strip_markdown_to_prose(raw_text)
    elif not sys.stdin.isatty():
        raw_text = sys.stdin.read()
        prose_text = strip_markdown_to_prose(raw_text)
    else:
        parser.print_help()
        return 2

    result = analyze_text(raw_text, prose_text=prose_text, mode=args.mode, lang=args.lang)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    elif args.quiet:
        print(json.dumps(result["summary"], ensure_ascii=False))
    else:
        print(format_report(result))

    if args.fail_on_high:
        s = result["summary"]
        if s["high_issues"] > 0 or s["over_reduction_issues"] > 0:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
