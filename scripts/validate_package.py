#!/usr/bin/env python3
"""
validate_package.py — Validate DeAI skill metadata, multi-agent plugin manifests, and Markdown links.
Zero external dependencies.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def fail(msg: str) -> None:
    print(f"[VALIDATION FAILED] {msg}", file=sys.stderr)
    raise SystemExit(1)


def read_utf8(rel_path: str) -> str:
    path = ROOT / rel_path
    if not path.exists():
        fail(f"Required file missing: {rel_path}")
    return path.read_text(encoding="utf-8")


def validate_frontmatter(skill_text: str) -> tuple[str, str]:
    m = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", skill_text, flags=re.DOTALL)
    if not m:
        fail("SKILL.md must begin with YAML frontmatter delimited by ---")
    fm = m.group(1)

    for forbidden in ("version:", "compatibility:", "allowed-tools:"):
        if re.search(rf"(?m)^{re.escape(forbidden)}", fm):
            fail(f"Remove non-portable top-level YAML field '{forbidden[:-1]}' from SKILL.md")

    name_match = re.search(r"(?m)^name:\s*(\S+)\s*$", fm)
    if not name_match or name_match.group(1) != "deai":
        fail("SKILL.md frontmatter must declare 'name: deai'")

    ver_match = re.search(r'(?m)^\s+version:\s*["\']?(\d+\.\d+\.\d+)["\']?\s*$', fm)
    if not ver_match:
        fail("SKILL.md frontmatter must declare metadata.version as semver (e.g., 1.0.0)")

    desc_match = re.search(r"(?m)^description:\s*\|\r?\n((?:  .*\r?\n)+)", fm + "\n")
    if not desc_match:
        fail("SKILL.md description should be an indented block scalar ('description: |')")
    first_line = desc_match.group(1).strip().splitlines()[0].strip()
    return ver_match.group(1), first_line


def validate_manifests(expected_version: str, expected_desc: str) -> None:
    claude_plugin = json.loads(read_utf8(".claude-plugin/plugin.json"))
    marketplace = json.loads(read_utf8(".claude-plugin/marketplace.json"))
    cursor_plugin = json.loads(read_utf8(".cursor-plugin/plugin.json"))
    pkg_json = json.loads(read_utf8("package.json"))
    changelog = read_utf8("CHANGELOG.md")
    openai_yaml = read_utf8("agents/openai.yaml")

    if claude_plugin.get("skills") != ["./"]:
        fail('.claude-plugin/plugin.json must set "skills": ["./"]')
    if "skills" in cursor_plugin:
        fail('.cursor-plugin/plugin.json must omit "skills" so Cursor loads root SKILL.md')
    if pkg_json.get("pi", {}).get("skills") != ["./"]:
        fail('package.json must set "pi": {"skills": ["./"]}')

    versions = {
        expected_version,
        str(claude_plugin.get("version", "")),
        str(cursor_plugin.get("version", "")),
        str(pkg_json.get("version", "")),
    }
    if len(versions) != 1:
        fail(f"Version mismatch across manifests: {sorted(versions)}")

    if f"## [{expected_version}]" not in changelog and f"## {expected_version}" not in changelog:
        fail(f"CHANGELOG.md must contain a heading for version {expected_version}")

    for label, manifest in [
        (".claude-plugin/plugin.json", claude_plugin),
        (".cursor-plugin/plugin.json", cursor_plugin),
        ("package.json", pkg_json),
    ]:
        if manifest.get("name") != "deai":
            fail(f"{label} must have name == 'deai'")
        if manifest.get("description") != expected_desc:
            fail(f"{label} description must match first line of SKILL.md description")

    mp_plugins = marketplace.get("plugins", [])
    if not mp_plugins or mp_plugins[0].get("description") != expected_desc:
        fail(".claude-plugin/marketplace.json plugin description must match SKILL.md")

    if "display_name:" not in openai_yaml or "$deai" not in openai_yaml:
        fail("agents/openai.yaml must define display_name and reference $deai in default_prompt")


def validate_relative_links(md_rel_path: str) -> None:
    content = read_utf8(md_rel_path)
    # Strip fenced code blocks and inline code spans before checking live Markdown links
    stripped = re.sub(
        r"^(?:```|~~~)[^\n]*\n.*?^(?:```|~~~)[ \t]*$",
        "",
        content,
        flags=re.MULTILINE | re.DOTALL,
    )
    stripped = re.sub(r"(?<!`)`[^`\n]+`(?!`)", "", stripped)
    base_dir = (ROOT / md_rel_path).parent
    for target in re.findall(r"\]\(([^)\n]+)\)", stripped):
        target = target.strip().split("#", 1)[0]
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        resolved = (base_dir / target).resolve()
        if not resolved.exists():
            fail(f"Broken relative link in {md_rel_path}: '{target}'")


def main() -> int:
    skill_text = read_utf8("SKILL.md")
    word_count = len(skill_text.split())
    if word_count > 5000:
        fail(f"Keep SKILL.md concise (<= 5,000 words); current count is {word_count}")

    version, first_desc = validate_frontmatter(skill_text)
    validate_manifests(version, first_desc)

    for doc in [
        "SKILL.md",
        "README.md",
        "README.en.md",
        "references/register-contracts.md",
        "references/protected-spans.md",
        "references/zh-patterns.md",
        "references/en-patterns.md",
        "references/academic-sections.md",
        "references/detector-principles.md",
        "evals/benchmark.md",
        "evals/BENCHMARK_REPORT.md",
    ]:
        validate_relative_links(doc)

    print(f"DeAI package v{version} validated successfully ({word_count} words in SKILL.md).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
