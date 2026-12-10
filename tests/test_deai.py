import tempfile
import unittest
import zipfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import scan_ai  # noqa: E402
import verify_rewrite  # noqa: E402


def build_minimal_docx(path: Path, paragraphs: list[str]) -> None:
    """Create a valid minimal OpenXML .docx file using stdlib zipfile."""
    body_xml = "".join(
        f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body_xml}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))


class TestDeAIScanner(unittest.TestCase):
    def test_chinese_high_ai_tells_detected(self) -> None:
        ai_zh = (
            "近年来，随着人工智能技术的飞速发展，图像分割受到了广泛关注。"
            "本文研究了多尺度特征融合，分析了损失函数权重，构建了轻量级解码器，验证了所提方法的有效性。"
            "综上所述，本研究具有重要的理论意义和广阔的应用前景。"
        )
        res = scan_ai.analyze_text(ai_zh, mode="academic", lang="zh")
        self.assertEqual(res["summary"]["language"], "zh")
        self.assertEqual(res["summary"]["overall_risk"], "high")
        rule_ids = {x["rule_id"] for x in res["ai_tell_issues"]}
        self.assertIn("zh_high_cliche", rule_ids)
        self.assertIn("zh_verb_le_chain", rule_ids)

    def test_chinese_clean_academic_low_risk(self) -> None:
        clean_zh = (
            "固定周期的路口配时方案难以适应平峰时段的车流波动。"
            "本文引入强化学习框架，以实时队列长度与车辆到达率作为状态输入，在线动态调整绿灯放行时长。"
            "仿真压力测试中，车辆平均等待时间较固定配时缩短 23%[12]；但在极端突发事故流下的收敛速度仍有待后续实测。"
        )
        res = scan_ai.analyze_text(clean_zh, mode="academic", lang="zh")
        self.assertEqual(res["summary"]["high_issues"], 0)
        self.assertEqual(res["summary"]["over_reduction_issues"], 0)
        self.assertEqual(res["summary"]["overall_risk"], "low")

    def test_chinese_academic_colloquial_drift_flagged(self) -> None:
        over_colloq = (
            "说白了，这方法是一点一点磨出来的，中间踩了不少坑才搞定。"
            "麻烦来了，小样本下准确率还是掉了一截。"
        )
        res = scan_ai.analyze_text(over_colloq, mode="academic", lang="zh")
        self.assertGreater(res["summary"]["over_reduction_issues"], 0)
        warn_ids = {w["rule_id"] for w in res["over_reduction_warnings"]}
        self.assertIn("zh_academic_colloquial_drift", warn_ids)

    def test_telegraph_over_fragmentation_flagged(self) -> None:
        telegraph = "温度升高。速率快了。过了六十度。产率就掉。副反应多了。"
        res = scan_ai.analyze_text(telegraph, mode="academic", lang="zh")
        warn_ids = {w["rule_id"] for w in res["over_reduction_warnings"]}
        self.assertIn("telegraph_over_fragmentation", warn_ids)

    def test_english_ai_tells_and_possessive_safety(self) -> None:
        ai_en = (
            "Let's dive in. In the evolving landscape of genomics, this study delves into "
            "intricate regulatory networks, showcasing a pivotal framework. "
            "It's not just a model; it's a testament to scale, underscoring broad impact."
        )
        res = scan_ai.analyze_text(ai_en, mode="academic", lang="en")
        self.assertEqual(res["summary"]["overall_risk"], "high")
        rule_ids = {x["rule_id"] for x in res["ai_tell_issues"]}
        self.assertIn("en_high_excess_vocab", rule_ids)
        self.assertIn("en_negative_parallelism", rule_ids)
        # Academic mode must catch "Let's" and "It's" contractions
        warn_ids = {w["rule_id"] for w in res["over_reduction_warnings"]}
        self.assertIn("en_academic_contractions", warn_ids)

        # Possessive 's (e.g. Newton's, model's) must NOT trigger contraction warnings
        clean_en = (
            "Newton's method converges quadratically near the root when the Jacobian is nonsingular. "
            "However, the model's memory footprint grows cubically with parameter dimension, "
            "limiting direct deployment on edge microcontrollers."
        )
        clean_res = scan_ai.analyze_text(clean_en, mode="academic", lang="en")
        self.assertEqual(clean_res["summary"]["over_reduction_issues"], 0)
        self.assertEqual(clean_res["summary"]["high_issues"], 0)

    def test_markdown_ast_stripping_ignores_code_blocks(self) -> None:
        md = (
            "---\ntitle: Cache Guide\n---\n\n"
            "## Cache Eviction\n\n"
            "The service evicts stale entries after `ttl_ms` expires. "
            "When memory pressure exceeds 80%, the worker drops cold keys first.\n\n"
            "```python\n"
            "# Code comments with delve, tapestry, it's, don't, and --flags must be ignored!\n"
            "def delve_into_tapestry():\n"
            "    return \"It's not just X -- it's Y!\"\n"
            "```\n"
        )
        prose = scan_ai.strip_markdown_to_prose(md)
        res = scan_ai.analyze_text(md, prose_text=prose, mode="academic", lang="en")
        self.assertEqual(res["summary"]["high_issues"], 0)
        self.assertEqual(res["summary"]["over_reduction_issues"], 0)

    def test_docx_native_reader(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "sample.docx"
            build_minimal_docx(
                docx_path,
                [
                    "近年来，随着人工智能技术的飞速发展，该领域受到了广泛关注。",
                    "综上所述，本研究具有重要的理论意义和广阔的应用前景。",
                ],
            )
            raw, prose, ext = scan_ai.load_document(str(docx_path))
            self.assertEqual(ext, ".docx")
            res = scan_ai.analyze_text(raw, prose_text=prose, mode="academic")
            self.assertGreaterEqual(res["summary"]["high_issues"], 2)


class TestDeAIVerifier(unittest.TestCase):
    def test_valid_rewrite_passes_all_guardrails(self) -> None:
        before = (
            "---\ntitle: Test\n---\n\n"
            "## 实验分析\n\n"
            "值得注意的是，本文研究了特征融合模块，验证了模型的有效性[12]。"
            "该方法具有以下优点：（1）准确率达 87.3%；（2）延迟降低 15%。"
            "详见 [配置文件](./config.yaml) 中的 `--batch-size` 参数。\n"
        )
        after = (
            "---\ntitle: Test\n---\n\n"
            "## 实验分析\n\n"
            "引入特征融合模块后，模型在测试集上的识别准确率达到 87.3%[12]，端到端推理延迟同步下降 15%。"
            "具体批量参数可通过 [配置文件](./config.yaml) 中的 `--batch-size` 调整。\n"
        )
        rep = verify_rewrite.verify_pair(
            before,
            scan_ai.strip_markdown_to_prose(before),
            after,
            scan_ai.strip_markdown_to_prose(after),
            is_markdown=True,
            mode="academic",
        )
        self.assertTrue(rep["passed"], msg=rep)
        self.assertEqual(rep["verdict"], "PASSED")
        self.assertGreater(rep["modification_metrics"]["sequence_edit_ratio_pct"], 25.0)
        self.assertLess(
            rep["ai_risk_comparison"]["high_issues"]["after"],
            rep["ai_risk_comparison"]["high_issues"]["before"],
        )

    def test_hallucinated_number_and_dropped_citation_caught(self) -> None:
        before = "实验在 VOC2012 上的准确率为 78.3%[14]。"
        after = "实验在 VOC2012 上的准确率为 78.3%，其中椅子类别提升了 9.2%[15]。"
        rep = verify_rewrite.verify_pair(before, before, after, after, is_markdown=False, mode="academic")
        self.assertFalse(rep["passed"])
        self.assertIn("9.2%", rep["protected_spans"]["hallucinated_numbers"])
        self.assertIn("[14]", rep["protected_spans"]["dropped_citations"])
        self.assertIn("[15]", rep["protected_spans"]["hallucinated_citations"])

    def test_broken_markdown_code_or_link_caught(self) -> None:
        before = "请运行 `npm test` 并查阅 [指南](./guide.md)。"
        after = "请运行 `npm run test` 并查阅 [指南](./other.md)。"
        rep = verify_rewrite.verify_pair(
            before,
            scan_ai.strip_markdown_to_prose(before),
            after,
            scan_ai.strip_markdown_to_prose(after),
            is_markdown=True,
            mode="technical",
        )
        self.assertFalse(rep["passed"])
        self.assertFalse(rep["protected_spans"]["markdown_ast_preserved"]["inline_code"])
        self.assertFalse(rep["protected_spans"]["markdown_ast_preserved"]["link_targets"])


if __name__ == "__main__":
    unittest.main()
