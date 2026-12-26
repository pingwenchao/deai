import math
import tempfile
import unittest
import zipfile
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import docx_patch  # noqa: E402
import extract_voice  # noqa: E402
import ppl_heatmap  # noqa: E402
import refine_hotspots  # noqa: E402
import run_benchmark  # noqa: E402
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

    def test_english_hyper_compressed_llm_style_flagged_high(self) -> None:
        compressed_llm = (
            "Sequential Arduino loop stalls 3 seconds during TLS handshakes, missing falls. "
            "FreeRTOS matches ESP32 constraints, yielding preemptive scheduling. "
            "Stacks follow demand: mqttTask allocates 8192 bytes; sensorTask uses 4096 bytes. "
            "Calling vTaskDelayUntil() locks wake-ups, keeping 20 Hz timing steady despite I2C jitter. "
            "Overflow-safe math governs local alarms. When Wi-Fi fails, mqttTask reconnects before reading eventQueue, "
            "buffering packets; failed sends return via xQueueSendToFront(). "
            "Extended outages evict older packets while emergency alerts traverse TLS 8883. "
            "Temporal smoothing dampens brief spikes; HTTP stacks exhaust MCU RAM. "
            "Workloads execute at lowest viable tier; alert logs reside in cloud storage. "
            "Zero-trust controls protect credentials; independent tokens separate write access. "
            "W3C Thing Description exposes telemetry endpoints; Python client parses forms dynamically. "
            "Startup calibration collects 50 samples; complementary filtering tracks tilt angles cleanly. "
            "Hardware timers trigger local buzzers; priority mutex guards serial output."
        )
        res = scan_ai.analyze_text(compressed_llm, mode="academic", lang="en")
        self.assertEqual(res["summary"]["overall_risk"], "high")
        rule_ids = {x["rule_id"] for x in res["ai_tell_issues"]}
        self.assertIn("en_telegraphic_compression", rule_ids)
        self.assertIn("en_llm_compression_verbs", rule_ids)
        self.assertIn("en_participial_ing_tails", rule_ids)

    def test_english_human_technical_prose_passes_low_risk(self) -> None:
        human_tech = (
            "When elderly people live alone, a fall can go unnoticed and quickly create a serious risk. "
            "Continuous uploading of raw motion data to a remote server is slow, consumes a lot of Wi-Fi power, "
            "and exposes daily routines. We have developed a secure edge fall detector for the ESP32 DevKitC "
            "with FreeRTOS on Wokwi for this project.\n\n"
            "Using a single Arduino super-loop, Wi-Fi or TLS handshakes would delay the loop for 1 to 3 seconds "
            "and potentially miss a fall entirely. Given that the duration of a human fall impact is generally "
            "about 100 to 300 ms, a sampling rate of 20 Hz is suitable for capturing the peak of this event "
            "without excessive load on the I2C bus or the CPU. Furthermore, mqttTask is allocated 8192 bytes "
            "for TLS handshakes and JSON buffers, while sensorTask is allocated 4096 bytes. Validation in the "
            "W3C TD Playground for JSON, JSON Schema, and JSON-LD was successful."
        )
        res = scan_ai.analyze_text(human_tech, mode="academic", lang="en")
        self.assertEqual(res["summary"]["overall_risk"], "low", msg=res)
        self.assertEqual(res["summary"]["high_issues"], 0, msg=res["ai_tell_issues"])
        self.assertEqual(res["summary"]["over_reduction_issues"], 0, msg=res["over_reduction_warnings"])

    def test_hyphenated_compound_not_flagged_as_slang(self) -> None:
        text = (
            "A single Arduino super-loop blocks network retries, whereas a low-key-store keeps "
            "configuration state isolated across reboots."
        )
        res = scan_ai.analyze_text(text, mode="academic", lang="en")
        self.assertEqual(res["summary"]["over_reduction_issues"], 0, msg=res["over_reduction_warnings"])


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

    def test_verifier_flags_over_compressed_llm_rewrite(self) -> None:
        before = (
            "If we used a single Arduino super-loop, Wi-Fi or TLS handshakes would stall the loop for 1 to 3 seconds "
            "and could miss a fall completely. FreeRTOS fits the ESP32 well and gives preemptive priority scheduling. "
            "Stack sizes match each task needs: mqttTask gets 8192 bytes for TLS handshakes and JSON buffers, "
            "while sensorTask uses 4096 bytes. When a long outage fills all 10 slots, sensorTask still never blocks: "
            "normal 5 s heartbeats are dropped, whereas a FALL_DETECTED alert removes the oldest item and pushes the "
            "emergency alert straight in. Hosting an HTTP server on an MCU eats RAM and causes firewall headaches."
        )
        after = (
            "Arduino super-loop stalls 1 to 3 seconds, missing falls. FreeRTOS matches ESP32 constraints. "
            "Stacks follow demand: mqttTask allocates 8192 bytes; sensorTask uses 4096 bytes. "
            "Outages fill 10 slots without blocking: heartbeats drop while alerts evict older items. "
            "HTTP stacks exhaust MCU RAM. Workloads execute at lowest viable tier."
        )
        rep = verify_rewrite.verify_pair(before, before, after, after, is_markdown=False, mode="academic", lang="en")
        self.assertFalse(rep["passed"], msg=rep)
        warn_ids = {w["rule_id"] for w in rep["over_reduction_warnings"]}
        self.assertIn("en_over_compressed_rewrite", warn_ids)


class TestPplHeatmapAndBenchmark(unittest.TestCase):
    def test_ppl_math_and_tier_classification(self) -> None:
        ppl = ppl_heatmap.compute_ppl_from_logprobs([-1.0, -2.0, -3.0])
        self.assertAlmostEqual(ppl, round(math.exp(2.0), 2), places=2)
        self.assertEqual(ppl_heatmap.classify_ppl_tier(10.5, "en", is_proxy=False), "hot")
        self.assertEqual(ppl_heatmap.classify_ppl_tier(22.0, "en", is_proxy=False), "warm")
        self.assertEqual(ppl_heatmap.classify_ppl_tier(45.0, "en", is_proxy=False), "safe")
        self.assertEqual(ppl_heatmap.classify_ppl_tier(20.0, "zh", is_proxy=True), "hot")
        self.assertEqual(ppl_heatmap.classify_ppl_tier(35.0, "zh", is_proxy=True), "warm")
        self.assertEqual(ppl_heatmap.classify_ppl_tier(65.0, "zh", is_proxy=True), "safe")

    def test_ppl_openai_logprobs_parser(self) -> None:
        sent1 = "This sentence is predictable."
        sent2 = "Quixotic calibration surprises."
        full_text = f"{sent1} {sent2}"
        # Mock /v1/completions logprobs payload with BOS None token
        payload = {
            "choices": [
                {
                    "logprobs": {
                        "tokens": ["<bos>", "This sentence", " is predictable.", " Quixotic", " calibration surprises."],
                        "token_logprobs": [None, -0.5, -0.5, -4.0, -4.0],
                        "text_offset": [0, 0, 13, 29, 39],
                    }
                }
            ]
        }
        rows = ppl_heatmap.parse_openai_completion_logprobs(payload, [sent1, sent2], full_text, lang="en")
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(rows[0]["score"], round(math.exp(0.5), 2), places=2)
        self.assertEqual(rows[0]["tier"], "hot")
        self.assertAlmostEqual(rows[1]["score"], round(math.exp(4.0), 2), places=2)
        self.assertEqual(rows[1]["tier"], "safe")
        summary = ppl_heatmap.summarize_curve(rows)
        self.assertEqual(summary["top_hotspots"][0]["text"], sent1)

    def test_ppl_stats_proxy_and_html_export(self) -> None:
        sample = (
            "近年来，随着深度学习技术的飞速发展，图像分割受到了广泛关注。"
            "在低对比度病灶边缘处，常规编码器容易出现边界粘连。"
            "实验表明模型在测试集上的 Dice 系数为 91.4%[12]。"
        )
        rep = ppl_heatmap.analyze_heatmap(sample, backend="stats", mode="academic", lang="zh")
        self.assertTrue(rep["meta"]["is_proxy"])
        self.assertEqual(rep["meta"]["metric_type"], "proxy_predictability")
        self.assertEqual(rep["summary"]["sentence_count"], 3)
        html_out = ppl_heatmap.render_html_heatmap(rep)
        self.assertIn("DeAI Sentence Predictability Heatmap", html_out)
        self.assertIn("NOT</strong> neural perplexity", html_out)
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "heatmap.html"
            out_file.write_text(html_out, encoding="utf-8")
            self.assertTrue(out_file.exists())
            self.assertGreater(out_file.stat().st_size, 500)

    def test_benchmark_corpus_passes_gate(self) -> None:
        report = run_benchmark.run_all()
        s = report["summary"]
        self.assertTrue(s["passed"], msg=s)
        self.assertEqual(s["sf_high_tell_elimination_pct"], 100.0)
        self.assertEqual(s["protected_span_pass_rate_pct"], 100.0)
        self.assertEqual(s["over_reduction_violations"], 0)
        self.assertEqual(s["snf_false_positives"], 0)


class TestV22AlgorithmsAndFeatures(unittest.TestCase):
    def test_fast_detect_gpt_curvature_math(self) -> None:
        # Sharp distribution [0.8, 0.2] repeated over 4 steps; picking index 0 every time yields positive curvature
        p_hi, p_lo = 0.8, 0.2
        row = [math.log(p_hi), math.log(p_lo)]
        curv_ai = ppl_heatmap.compute_fast_detect_curvature([row] * 4, [0, 0, 0, 0])
        curv_low = ppl_heatmap.compute_fast_detect_curvature([row] * 4, [1, 1, 1, 1])
        self.assertGreater(curv_ai, 0.9)
        self.assertLess(curv_low, -1.0)
        # Stronger peaked sequence (60 tokens) yields curvature > 2.0 ('hot')
        row_peaked = [math.log(0.92), math.log(0.08)]
        curv_hot = ppl_heatmap.compute_fast_detect_curvature([row_peaked] * 60, [0] * 60)
        self.assertGreaterEqual(curv_hot, 2.0)
        self.assertEqual(ppl_heatmap.classify_curvature_tier(curv_hot), "hot")
        self.assertEqual(ppl_heatmap.classify_curvature_tier(1.2), "warm")
        self.assertEqual(ppl_heatmap.classify_curvature_tier(0.3), "safe")
        summary = ppl_heatmap.summarize_curve(
            [{"paragraph": 1, "sentence_index": 1, "text": "A.", "score": 12.0, "tier": "hot", "curvature": curv_hot, "curvature_tier": "hot"}]
        )
        self.assertEqual(summary["mean_curvature"], curv_hot)

    def test_sliding_window_hotspot_detection(self) -> None:
        clean_para = (
            "Each sensor sample is collected over the I2C bus and stored inside a bounded ring buffer "
            "before the main control task inspects the tilt angle. When the battery drops below the "
            "configured warning floor, a status packet is sent to the monitoring dashboard so operators "
            "can plan maintenance during the next scheduled inspection shift. Power draw during idle "
            "intervals remains well within the thermal budget of the sealed plastic enclosure."
        )
        hot_para = (
            "In the rapidly evolving landscape of embedded systems, this study delves into intricate "
            "telemetry pipelines, showcasing a pivotal architecture and underscoring its multifaceted "
            "value. It is not just a monitor; it is a testament to meticulous engineering, fostering "
            "seamless reliability across distributed edge clusters."
        )
        # 5 clean paragraphs diluted around 1 hot AI pocket
        doc = "\n\n".join([clean_para, clean_para, hot_para, clean_para, clean_para])
        res = scan_ai.analyze_text(doc, mode="academic", lang="en")
        sw = res["metrics"]["sliding_windows"]
        self.assertTrue(sw["enabled"])
        self.assertGreaterEqual(sw["window_count"], 2)
        self.assertGreaterEqual(len(sw["hot_windows"]), 1)
        rule_ids = {x["rule_id"] for x in res["ai_tell_issues"]}
        self.assertIn("sliding_window_hotspot", rule_ids)

    def test_chinese_implicit_statistical_fingerprints(self) -> None:
        covert_zh = (
            "通过构建特征融合模块，基于多层残差连接结构，结合动态权重分配机制，实现端到端联合优化。\n\n"
            "通过引入自适应损失函数，基于跨尺度语义对齐策略，结合通道注意力筛选机制，实现边界精度显著提升。\n\n"
            "通过采用轻量级解码网络，基于分阶段参数剪枝方案，结合量化感知训练流程，实现推理能耗有效降低。\n\n"
            "通过设计多任务协同框架，基于联合正则化约束条件，结合数据增强采样策略，实现泛化能力显著增强。\n\n"
            "通过建立分层检索索引，基于向量空间相似性度量，结合动态阈值重排机制，实现查询效率显著提升。"
        )
        res = scan_ai.analyze_text(covert_zh, mode="academic", lang="zh")
        rule_ids = {x["rule_id"] for x in res["ai_tell_issues"]}
        self.assertIn("zh_uniform_clause_pacing", rule_ids)
        self.assertIn("zh_opening_isomorphism", rule_ids)
        self.assertIn("zh_skeleton_density", rule_ids)

    def test_epistemic_escalation_and_negation_loss_caught(self) -> None:
        # 1. Escalation + negation loss + bound loss must fail
        orig = (
            "Our preliminary analysis suggests that the cache may not improve latency when batch size is <= 16. "
            "Results indicate potential gains under higher load."
        )
        bad_rew = (
            "Our analysis definitely proves that the cache improves latency when batch size is 16. "
            "Results show guaranteed gains under higher load."
        )
        bad_rep = verify_rewrite.verify_pair(orig, orig, bad_rew, bad_rew, mode="academic", lang="en")
        self.assertFalse(bad_rep["passed"], msg=bad_rep)
        self.assertFalse(bad_rep["epistemic_audit"]["passed"])
        ep_ids = {x["rule_id"] for x in bad_rep["epistemic_audit"]["issues"]}
        self.assertIn("epistemic_escalation", ep_ids)
        self.assertIn("negation_loss", ep_ids)
        self.assertIn("bound_loss", ep_ids)

        # Render standalone side-by-side HTML diff
        html_diff = verify_rewrite.render_html_diff(orig, bad_rew, bad_rep)
        self.assertIn("DeAI Side-by-Side Diff Report", html_diff)
        self.assertIn("FAILED_GUARDRAILS", html_diff)
        self.assertIn('<del class="d">', html_diff)
        self.assertIn('<ins class="i">', html_diff)

        # 2. Strawman removal ("not just X, but Y") must NOT trigger negation_loss
        straw_orig = "It is not just a parser, but a fast streaming engine for logs."
        straw_rew = "This tool is a fast streaming engine designed for log processing."
        straw_rep = verify_rewrite.verify_pair(straw_orig, straw_orig, straw_rew, straw_rew, mode="technical", lang="en")
        self.assertTrue(straw_rep["epistemic_audit"]["passed"], msg=straw_rep["epistemic_audit"])

    def test_latex_ast_stripping_and_protection(self) -> None:
        tex_orig = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "% Comment with delve and 999% should be ignored.\n"
            "\\section{Methodology}\n"
            "In our evaluation \\cite{vaswani2017}, the loss $\\mathcal{L} = 0.42$ remained below 5\\% "
            "(see Table~\\ref{tab:res}).\n"
            "\\begin{equation}\\label{eq:loss}\n"
            "y = Wx + b\n"
            "\\end{equation}\n"
            "\\end{document}\n"
        )
        prose = scan_ai.strip_latex_to_prose(tex_orig)
        self.assertNotIn("delve", prose)
        self.assertNotIn("\\begin{equation}", prose)
        self.assertNotIn("\\cite{vaswani2017}", prose)
        self.assertIn("MATH", prose)

        # Good rewrite preserving LaTeX AST passes
        tex_good = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "% Comment untouched.\n"
            "\\section{Methodology}\n"
            "Across our experiments \\cite{vaswani2017}, the objective $\\mathcal{L} = 0.42$ stayed under 5\\% "
            "as summarized in Table~\\ref{tab:res}.\n"
            "\\begin{equation}\\label{eq:loss}\n"
            "y = Wx + b\n"
            "\\end{equation}\n"
            "\\end{document}\n"
        )
        good_rep = verify_rewrite.verify_pair(tex_orig, prose, tex_good, scan_ai.strip_latex_to_prose(tex_good), is_latex=True, mode="academic")
        self.assertTrue(good_rep["passed"], msg=good_rep)

        # Broken \ref or inline math fails
        tex_bad = tex_good.replace("\\ref{tab:res}", "\\ref{tab:missing}").replace("0.42", "0.99")
        bad_rep = verify_rewrite.verify_pair(tex_orig, prose, tex_bad, scan_ai.strip_latex_to_prose(tex_bad), is_latex=True, mode="academic")
        self.assertFalse(bad_rep["passed"])
        self.assertFalse(bad_rep["protected_spans"]["latex_ast_preserved"]["refs_and_labels"])
        self.assertFalse(bad_rep["protected_spans"]["latex_ast_preserved"]["inline_math"])

    def test_docx_patch_extract_and_track_changes_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_docx = Path(tmp) / "in.docx"
            out_docx = Path(tmp) / "out.docx"
            doc_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
                '<w:body>'
                '<w:p><w:pPr><w:pStyle w:val="Normal"/></w:pPr>'
                '<w:r><w:rPr><w:b/></w:rPr><w:t>This study delves into cache eviction across 4 nodes.</w:t></w:r></w:p>'
                '<w:p><m:oMath><m:r><m:t>x+y</m:t></m:r></m:oMath><w:r><w:t>Equation paragraph.</w:t></w:r></w:p>'
                '</w:body></w:document>'
            )
            custom_xml = b"<custom>untouched-byte-for-byte</custom>"
            with zipfile.ZipFile(in_docx, "w") as zf:
                zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
                zf.writestr("customXml/item1.xml", custom_xml)

            extracted = docx_patch.extract_paragraphs(in_docx)
            self.assertEqual(len(extracted), 2)
            self.assertTrue(extracted[0]["editable"])
            self.assertEqual(extracted[0]["style"], "Normal")
            self.assertTrue(extracted[1]["has_math"])
            self.assertFalse(extracted[1]["editable"])

            patches = [
                {"index": 1, "text": "We examine how cache eviction behaves across all 4 nodes."},
                {"index": 2, "text": "Should be skipped automatically."},
            ]
            summary = docx_patch.apply_patches(
                in_docx,
                patches,
                out_docx,
                track_changes=True,
                author="DeAI-Test",
                verify=True,
                mode="academic",
            )
            self.assertEqual(summary["applied_paragraphs"], [1])
            self.assertEqual(summary["skipped_complex_paragraphs"], [2])
            self.assertTrue(summary["verification"]["passed"], msg=summary["verification"])

            with zipfile.ZipFile(out_docx, "r") as zf:
                self.assertEqual(zf.read("customXml/item1.xml"), custom_xml)
                out_xml = zf.read("word/document.xml").decode("utf-8")
                self.assertIn("w:del", out_xml)
                self.assertIn("w:delText", out_xml)
                self.assertIn("w:ins", out_xml)
                self.assertIn('w:author="DeAI-Test"', out_xml)
                self.assertIn("<w:b />", out_xml.replace("<w:b/>", "<w:b />"))
                self.assertIn("We examine how cache eviction behaves across all 4 nodes.", out_xml)
                self.assertIn("Equation paragraph.", out_xml)


class TestV30AlgorithmsAndFeatures(unittest.TestCase):
    def test_best_of_n_hotspot_candidate_ranking(self) -> None:
        orig = (
            "In the evolving landscape of edge computing, this study delves into FreeRTOS scheduling "
            "with a latency target of 50 ms across 4 nodes."
        )
        candidates = [
            {
                "id": "bad_halluc",
                "text": "Our team measured FreeRTOS scheduling at 50 ms and 99.9% uptime across 4 nodes.",
            },
            {
                "id": "bad_still_ai",
                "text": "This study delves into pivotal FreeRTOS scheduling for 50 ms latency across 4 nodes.",
            },
            {
                "id": "good_clean",
                "text": (
                    "We evaluate how FreeRTOS task scheduling behaves across 4 nodes when the "
                    "system must meet a 50 ms latency target."
                ),
            },
        ]
        res = refine_hotspots.select_best_candidate(
            orig, candidates, mode="academic", lang="en", backend="stats"
        )
        self.assertEqual(res["best"]["id"], "good_clean")
        self.assertTrue(res["best"]["eligible"])
        by_id = {c["id"]: c for c in res["candidates"]}
        self.assertFalse(by_id["bad_halluc"]["eligible"])
        self.assertLess(by_id["bad_halluc"]["selection_score"], by_id["good_clean"]["selection_score"])
        self.assertLess(by_id["bad_still_ai"]["selection_score"], by_id["good_clean"]["selection_score"])

    def test_voice_profile_extraction_and_alignment(self) -> None:
        en_sample = (
            "When a distributed broker loses connectivity, queued telemetry packets must be held "
            "in memory without blocking the sensor loop. We have observed that bounded ring buffers "
            "work reliably under short outages. However, long disconnections require priority-based "
            "dropping so that emergency alerts are delivered first. Each task stack was sized to match "
            "the observed peak memory footprint."
        )
        en_prof = extract_voice.extract_voice_profile([en_sample], lang="en")
        self.assertEqual(en_prof["language"], "en")
        self.assertIn("target_fwr_range", en_prof["en_metrics"])
        self.assertIn("Match author voice (EN)", en_prof["prompt_guidance"])

        rep_aligned = verify_rewrite.verify_pair(
            en_sample, en_sample, en_sample, en_sample, mode="academic", lang="en", voice_profile=en_prof
        )
        self.assertTrue(rep_aligned["voice_alignment"]["aligned"])
        self.assertGreaterEqual(rep_aligned["voice_alignment"]["alignment_score"], 90.0)

        zh_sample = (
            "低对比度病灶边缘常与周围组织重叠，常规分割网络容易漏检。"
            "不过，在引入多尺度融合后，边界连续性明显改善；但计算开销也随之增加。"
            "因此，本文进一步调整通道权重，以便在精度与延迟之间取得折中。"
        )
        zh_prof = extract_voice.extract_voice_profile([zh_sample], lang="zh")
        self.assertEqual(zh_prof["language"], "zh")
        self.assertIn("clause_pacing_cv", zh_prof["zh_metrics"])
        self.assertIn("因此", zh_prof["zh_metrics"]["top_connectors"])

    def test_domain_terminology_and_acronym_lock(self) -> None:
        orig = (
            "We wrote a Web of Things (WoT) descriptor using FreeRTOS and MQTT. "
            "FreeRTOS schedules both tasks, while MQTT sends encrypted payloads over TLS."
        )
        good_rew = (
            "A Web of Things (WoT) descriptor was authored for firmware running on FreeRTOS with MQTT. "
            "Task scheduling is handled by FreeRTOS, and encrypted MQTT packets are sent over TLS."
        )
        good_rep = verify_rewrite.verify_pair(orig, orig, good_rew, good_rew, mode="academic", lang="en")
        self.assertTrue(good_rep["terminology_audit"]["passed"], msg=good_rep["terminology_audit"])
        self.assertIn("WoT", good_rep["terminology_audit"]["auto_locked_terms"])
        self.assertIn("FreeRTOS", good_rep["terminology_audit"]["auto_locked_terms"])
        self.assertIn("MQTT", good_rep["terminology_audit"]["auto_locked_terms"])

        # Dropping auto-locked acronym or explicit term must fail
        bad_rew = good_rew.replace("WoT", "smart-device").replace("MQTT", "broker-protocol")
        bad_rep = verify_rewrite.verify_pair(
            orig, orig, bad_rew, bad_rew, mode="academic", lang="en", locked_terms=["TLS"]
        )
        self.assertFalse(bad_rep["passed"])
        self.assertFalse(bad_rep["terminology_audit"]["passed"])
        self.assertIn("WoT", bad_rep["terminology_audit"]["dropped_terms"])
        self.assertIn("MQTT", bad_rep["terminology_audit"]["dropped_terms"])

    def test_docx_tables_and_footnotes_extract_and_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_docx = Path(tmp) / "complex.docx"
            out_docx = Path(tmp) / "complex_out.docx"
            doc_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body>'
                '<w:p><w:r><w:t>Body intro paragraph.</w:t></w:r></w:p>'
                '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Original table cell note.</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                '</w:body></w:document>'
            )
            fn_xml = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:t>sep</w:t></w:r></w:p></w:footnote>'
                '<w:footnote w:id="1"><w:p><w:r><w:t>Original footnote text.</w:t></w:r></w:p></w:footnote>'
                '</w:footnotes>'
            )
            extra_bytes = b"<meta>preserve-me</meta>"
            with zipfile.ZipFile(in_docx, "w") as zf:
                zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
                zf.writestr("word/footnotes.xml", fn_xml.encode("utf-8"))
                zf.writestr("customXml/keep.xml", extra_bytes)

            full_text = scan_ai.read_docx_text(in_docx)
            self.assertIn("Body intro paragraph.", full_text)
            self.assertIn("Original table cell note.", full_text)
            self.assertIn("Original footnote text.", full_text)
            self.assertNotIn("sep", full_text)

            paras = docx_patch.extract_paragraphs(in_docx)
            self.assertEqual([p["location"] for p in paras], ["body", "table", "footnote"])
            self.assertEqual(paras[1]["target_id"], "table:1:r1:c1:p1")
            self.assertEqual(paras[2]["target_id"], "footnote:1:p1")

            patches = [
                {"target_id": "table:1:r1:c1:p1", "text": "Updated table cell note."},
                {"target_id": "footnote:1:p1", "text": "Updated footnote text."},
            ]
            summary = docx_patch.apply_patches(in_docx, patches, out_docx, track_changes=True, author="DeAI")
            self.assertEqual(summary["applied_targets"], ["table:1:r1:c1:p1", "footnote:1:p1"])

            with zipfile.ZipFile(out_docx, "r") as zf:
                self.assertEqual(zf.read("customXml/keep.xml"), extra_bytes)
                out_doc = zf.read("word/document.xml").decode("utf-8")
                out_fn = zf.read("word/footnotes.xml").decode("utf-8")
                self.assertIn("Updated table cell note.", out_doc)
                self.assertIn("w:del", out_doc)
                self.assertIn("Updated footnote text.", out_fn)
                self.assertIn("w:ins", out_fn)

    def test_multifile_latex_project_and_directory_batch_scan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sec = root / "sections"
            sec.mkdir()
            (sec / "intro.tex").write_text(
                "In this paper we delve into intricate pipelines.\n\\input{sections/method}\n",
                encoding="utf-8",
            )
            # Intentional cycle back to main.tex to test cycle guard
            (sec / "method.tex").write_text(
                "Each sensor sample is collected over I2C.\n\\input{main}\n",
                encoding="utf-8",
            )
            main_tex = root / "main.tex"
            main_tex.write_text(
                "\\documentclass{article}\n\\begin{document}\n"
                "% \\input{sections/ignored}\n"
                "\\input{sections/intro}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            (root / "clean.md").write_text(
                "Fixed timers struggle during peak load, so our scheduler adjusts polling intervals dynamically.",
                encoding="utf-8",
            )

            combined, included = scan_ai.resolve_latex_project(main_tex)
            self.assertIn("intricate pipelines", combined)
            self.assertIn("sensor sample", combined)
            self.assertIn("sections/intro.tex", included)
            self.assertIn("sections/method.tex", included)

            batch = scan_ai.scan_directory(root, mode="academic")
            self.assertEqual(batch["summary"]["total_files"], 4)
            self.assertGreaterEqual(batch["summary"]["total_high_issues"], 1)

    def test_ppl_multi_model_ensemble_curvature(self) -> None:
        run_a = [
            {"paragraph": 1, "sentence_index": 1, "text": "Test.", "score": 9.0, "metric": "ppl", "tier": "hot", "curvature": 2.4, "top10_ratio": 0.9},
        ]
        run_b = [
            {"paragraph": 1, "sentence_index": 1, "text": "Test.", "score": 25.0, "metric": "ppl", "tier": "warm", "curvature": 1.2, "top10_ratio": 0.7},
        ]
        merged = ppl_heatmap.ensemble_sentence_rows([("gpt2", run_a), ("qwen", run_b)], lang="en")
        self.assertEqual(len(merged), 1)
        # Geometric mean of 9 and 25 is exactly 15.0
        self.assertAlmostEqual(merged[0]["score"], 15.0, places=2)
        self.assertEqual(merged[0]["tier"], "hot")
        # Arithmetic mean of 2.4 and 1.2 is 1.8 ('warm')
        self.assertAlmostEqual(merged[0]["curvature"], 1.8, places=3)
        self.assertEqual(merged[0]["curvature_tier"], "warm")
        self.assertAlmostEqual(merged[0]["top10_ratio"], 0.8, places=3)
        self.assertIn("gpt2", merged[0]["per_model"])
        self.assertIn("qwen", merged[0]["per_model"])


if __name__ == "__main__":
    unittest.main()
