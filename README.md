# DeAI — 中英双语降 AI 率与自然文风重构 Skill

**简体中文** | [English](./README.en.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Version](https://img.shields.io/badge/version-3.0.0-informational.svg)](./CHANGELOG.md)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B%20(Zero%20Deps)-success.svg)](./scripts/scan_ai.py)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-Claude%20%7C%20Codex%20%7C%20Cursor%20%7C%20Antigravity-purple.svg)](./SKILL.md)

**DeAI** 是一个面向 AI 编程与写作智能体（Claude Code、Codex、Antigravity、Cursor、Windsurf、Gemini CLI 等）的开源 **降 AIGC 检测率 & 去 AI 味** Skill。

它融合了主流 AIGC 检测器（知网 3.0、维普、万方、Turnitin、GPTZero）的统计与句法指纹研究，以及 Wikipedia *Signs of AI writing* 与 PubMed/arXiv 超额词汇实证成果，配备**零第三方依赖的双语诊断、曲率寻优、个人文风指纹、术语锁定、Word 修订模式回填与并排 Diff 工具链**——在打散 AI 模板骨架的同时，**100% 锁死事实数据、文献引用、术语缩写、代码块与目标文体语域**。

## 可视化效果预览

| 逐句热点热力图（`ppl_heatmap.py --html`） | 并排 Diff 与多重门禁报告（`verify_rewrite.py --html`） |
| :---: | :---: |
| ![Sentence Predictability Heatmap](./assets/ppl-heatmap-preview.png) | ![Side-by-Side Verification Diff](./assets/verify-diff-preview.png) |

---

## 改写效果直观对比

### 场景 1：中文学术论文（知网 / 维普模式 —— 破除模板且严禁口语化）

> **改写前（典型高风险 AI 腔）：**
> 近年来，随着深度学习技术的飞速发展，城市交通信号控制受到了广泛关注。本文构建了状态感知强化学习网络，探讨了奖励函数权重的影响，验证了所提方法的有效性。实验结果表明，该方法具有以下优点：（1）平均等待时间降低了 23%[12]；（2）参数规模小；（3）泛化能力强。综上所述，本研究具有重要的理论意义和广阔的应用前景。

> **❌ 常见劣质降重（滑向口语与电报体，机审虽降但导师一票否决）：**
> 这几年深度学习火得不行。说白了，我们一步步磨出了一套强化学习配时方案。一跑仿真就发现这方法真的强——等待时间直接砍了 23%[12]！参数还少。泛化也稳。

> **✅ DeAI 改写后（结构重构 + 句长错落 + 严守学术书面语域 + 引用数字零丢失）：**
> 固定周期配时难以适应平峰车流波动，常造成绿灯空放与排队积压。本文转而采用强化学习在线调控绿灯时长。模型将实时队列长度与到达率编码为状态输入，并考察奖励权重对策略收敛的影响。仿真显示，该方案在压缩参数规模的同时保持了跨路网稳定，车辆平均等待时间缩短 23%[12]。

### 场景 2：英文 SCI / 技术文章（Turnitin / GPTZero 模式）

> **Before (AI-sounding):**
> Let's dive in! In the rapidly evolving landscape of distributed storage, RocksDB serves as a pivotal engine. It's not just a key-value store; it's a testament to meticulous engineering, showcasing seamless compaction and underscoring robust write throughput across 128 threads.

> **After (DeAI):**
> RocksDB is an embedded key-value store built around log-structured merge trees. Background compaction keeps write throughput steady across 128 concurrent threads without blocking foreground reads.

---

## 为什么做 DeAI？（解决现有工具的三大痛点）

1. **拒绝「降重 = 口语化 / 超压缩电报体」**
   大模型被要求“写得像人”时，默认会滑向两种极端：要么塞入 `说白了`、`踩坑` 等网络口语，要么把英文学术段落大幅压缩成去冠词的电报体并堆砌 `governs/evicts/traverses` 与 `, -ing` 分词尾巴（极易命中 Turnitin 的 AI-Paraphrase 检测）。DeAI v2.0 内置 **三大文体语域合同** 与 **防过度压缩门禁**，在打散句式的同时保住自然功能词骨架与时态/语态混用。
2. **拒绝「以套话替套话」与「捏造实验细节」**
   许多降重规则把所有 `研究了/分析了` 机械替换成 `对……进行了研究`，或教模型插入 `值得注意的是`、甚至编造原文没有的实验异常值。DeAI 强制执行**修法轮换矩阵**与**零幻觉铁律**。
3. **独创「改前扫描 + 改后双盲保真验收」零依赖闭环（支持高风险人工终稿协同）**
   仅使用 Python 标准库（无需 `pip install`），原生解析 `.txt`、`.md`（自动剥离代码块/公式/链接再算句长，零误报）与 `.docx` Word 论文，自动核对改写前后**所有数字、百分比、文献角标 `[12]`、代码块与标题锚点零丢失、零编造**；针对 Turnitin 等高敏感检测，提供“结构重构 → 人工终稿微调 → 自动化保真复核”工作流。

---

## 一键安装

按你使用的 Agent 平台复制对应命令即可安装：

### 1. 通用安装（Skills CLI：支持 Claude Code / Codex / Gemini CLI / Windsurf / Copilot）

```bash
npx skills add pingwenchao/deai --global --agent '*'
```

### 2. Claude Code

```text
/plugin marketplace add pingwenchao/deai
/plugin install deai@deai
```
或直接克隆到技能目录：
```bash
git clone https://github.com/pingwenchao/deai.git ~/.claude/skills/deai
```

### 3. Antigravity

```bash
# 全局安装（对所有工作区生效）
git clone https://github.com/pingwenchao/deai.git ~/.gemini/config/skills/deai

# 或项目级安装
git clone https://github.com/pingwenchao/deai.git .agents/skills/deai
```

### 4. OpenAI Codex / Cursor / pi

```bash
# Codex
git clone https://github.com/pingwenchao/deai.git ~/.agents/skills/deai

# Cursor
git clone https://github.com/pingwenchao/deai.git ~/.cursor/skills/deai

# pi
pi install git:github.com/pingwenchao/deai
```

### 5. Claude.ai / Claude Desktop 网页与桌面端
点击 GitHub 页面右上角 **Code → Download ZIP**，在设置（Settings → Skills）中直接上传 ZIP 包即可。

---

## 使用方式

### 基础调用（直接粘贴文本）

```text
/deai

请按学术论文模式降低下面这段文字的 AI 率：
[粘贴你的文本]
```

### 文件直改模式（自动保护代码、公式、链接与标题结构）

```text
请用 deai 改写 docs/architecture.md 中的正文，保持技术文档风格，不要改动代码块和标题锚点。
```
（同样支持直接传入 `.docx` Word 稿件路径进行扫描诊断！）

### 检测报告驱动模式（只改高/中风险段，保护已过关段落）

```text
这是我的知网/Turnitin AIGC 检测报告和高风险段落（标红 88%，标黄 52%），请用 deai 按风险分级精准改写：
[粘贴段落与对应风险值]
```

### 作者声音克隆（附带个人样本）

```text
/deai

以下两段是我以前亲手写的文章（仅作句长、标点与语气参考，不要搬用里面的事实）：
[粘贴 1-2 段你的真实旧作]

请按我的写作习惯改写下面这段 AI 初稿：
[粘贴待改写文本]
```

---

## 零依赖命令行工具链（可独立运行或接入 CI）

### 1. 诊断扫描器：`scripts/scan_ai.py`

支持中文与英文自动识别、Markdown / **多文件 LaTeX 项目（`\input`/`\include` 自动展开）** AST 剥离、`.docx`（**正文 + 表格 + 脚注**）免依赖直读与**目录级批量扫描**、滑动窗口局部热点定位（英文 250 词 / 中文 400 字）、**中文隐式统计指纹**、**英文功能词占比与防超压缩检测**，以及**过度口语化/电报体反向报警**：

```bash
# 扫描单个文件（.txt / .md / .tex / .docx）或整个论文目录
python scripts/scan_ai.py main.tex --mode academic
python scripts/scan_ai.py ./paper_sections/ --mode academic

# 扫描单段字符串并输出 JSON
python scripts/scan_ai.py --text "近年来，随着技术的飞速发展..." --mode academic --json
```

### 2. 改写双盲验收器：`scripts/verify_rewrite.py`

对比 `原稿` 与 `改写稿`，自动审计：**数字与百分比 100% 守恒**、**文献引用完整性**、**Markdown / LaTeX AST 保护**、**确定度与否定/边界语义门禁**、**自动领域术语/缩写锁（+ `--terms` 白名单）**、**可选作者文风指纹对齐（`--voice-profile`）**与**独立并排 HTML Diff 报告（`--html`）**：

```bash
python scripts/verify_rewrite.py original.md rewritten.md --mode academic --terms "FreeRTOS,WoT" --voice-profile voice_profile.json --html diff.html
```

### 3. 逐句困惑度 / 多模型集成曲率插件：`scripts/ppl_heatmap.py`

零顶层依赖，把文章拆成逐句热度图；`hf` 后端同步计算 **Fast-DetectGPT 条件概率曲率**，并支持 **`--models` 多模型交叉集成**（抗单模型过拟合）：

```bash
# 零依赖开箱即用（自动检测 torch+transformers；未安装时使用压缩增益+3-gram 代理指标，绝不冒充神经 PPL）
python scripts/ppl_heatmap.py paper.docx --mode academic --html heatmap.html

# 多模型集成曲率（PPL 几何平均 + 曲率算术平均）
python scripts/ppl_heatmap.py paper.md --backend hf --models gpt2,Qwen/Qwen2.5-0.5B --html heatmap.html
```

### 4. 个人文风指纹与 Best-of-N 曲率精修：`scripts/extract_voice.py` & `scripts/refine_hotspots.py`

```bash
# 从本人 1-2 篇真实旧作提取量化风格画像（sentence CV、FWR、分句节奏、连接词偏好）
python scripts/extract_voice.py my_old_paper.docx -o voice_profile.json

# 对 HOT/HIGH 段落执行 Best-of-N 候选排优（自动淘汰幻觉/超压缩/丢术语候选）
python scripts/refine_hotspots.py rank original.md candidates.json --mode academic --voice-profile voice_profile.json

# 自动调用兼容 OpenAI 的 /v1/chat/completions 对高危段生成 N 候选并择优回填
python scripts/refine_hotspots.py auto draft.md -o refined.md --llm-url http://localhost:11434/v1 --llm-model qwen2.5:7b --n 3 --mode academic
```

### 5. 无损 `.docx` Word 修订模式回填器：`scripts/docx_patch.py`（正文 + 表格 + 脚注）

零依赖操作 OOXML，除被修改的 XML 外其余 ZIP 成员字节级原样保留；支持 `body:pN`、`table:T:rR:cC:pP`、`footnote:ID:pP` 与顺序编号寻址，生成 **Word 原生修订模式（`<w:del>/<w:ins>`）**：

```bash
python scripts/docx_patch.py extract manuscript.docx -o paras.json
python scripts/docx_patch.py apply manuscript.docx patches.json -o manuscript_deai.docx --track-changes --verify --mode academic
```

### 6. 一键打包发行 ZIP：`scripts/build_release_zip.py`

```bash
python scripts/build_release_zip.py
```

---

## 公开可复现评测基准（Benchmark）

完整 10 例中英双语语料、逐例明细、脱敏 Turnitin 实证复盘及社区多平台提交规范见 [evals/BENCHMARK_REPORT.md](./evals/BENCHMARK_REPORT.md)。一键复现：

```bash
python scripts/run_benchmark.py --check --markdown
```

| 指标（10 例：8 SF 待改 + 2 SNF 防误杀） | 结果 |
| :--- | :---: |
| SF 高危 AI 指纹消除率 | **100.0%** |
| 受保护片段（数字/引用/代码/链接）保真率 | **100.0%** |
| 零幻觉率（无新增虚假数据或引用） | **100.0%** |
| 过度降重（口语/超压缩）违规率 | **0.0%** (0/8) |
| SNF 规范人类文本误杀率 | **0.0%** (0/2) |
| 平均 SF 结构修改率 / 3-gram 新颖度 | 66.3% / 86.5% |
| 英文改后平均功能词占比（FWR） | `0.271` |

> **真实外部检测器实证（脱敏嵌入式系统报告）**：原稿 Turnitin AI **75%** / 查重 **4%**；`v1.0` 超压缩反例（`-26.1%`，FWR `0.177`）已被 `v2.0+` 门禁直接判为 `FAILED_GUARDRAILS`；`v2.1` 自动重构版（`+4.9%`，FWR `0.254`）与人工微调终稿（查重 **1%**，FWR `0.287`）本地风险均为 `LOW`（未实测的外部检测器分数一律标注 `Pending`，绝不编造）。

---

## 仓库目录结构

```text
deai/
├── SKILL.md                          # 核心指令引擎（渐进式披露入口）
├── README.md                         # 中文说明文档
├── README.en.md                      # 英文说明文档
├── CHANGELOG.md                      # 版本记录
├── LICENSE                           # MIT 开源协议
├── references/                       # 按需加载的深度知识库
│   ├── register-contracts.md         # 学术/技术/通用三大语域合同与三级对照标尺
│   ├── protected-spans.md            # 7 类禁改受保护片段与确定度保真规范
│   ├── zh-patterns.md                # 中文 20 类高危 AIGC 模式、修法轮换与保留边界
│   ├── en-patterns.md                # 英文 22 类高危模式（含 Kobak/Liang 超额词表与 Turnitin 防压缩/防单调语态）
│   ├── academic-sections.md          # 论文全章节（摘要/引言/综述/方法/实验/结论/答辩稿）破局指南
│   └── detector-principles.md        # 知网 3.0 / 维普 / Turnitin / GPTZero / 水印原理护栏
├── scripts/                          # 零顶层依赖 Python 工具链
│   ├── scan_ai.py                    # 双语 AST 感知（.md/多文件.tex/.docx表注/目录批扫）扫描器
│   ├── verify_rewrite.py             # 保真/确定度/术语锁/文风对齐门禁与 HTML 并排 Diff
│   ├── ppl_heatmap.py                # 逐句困惑度/多模型集成 Fast-DetectGPT 曲率热力图插件
│   ├── extract_voice.py              # 个人文风指纹提取器与对齐评分（voice_profile.json）
│   ├── refine_hotspots.py            # 曲率驱动 Best-of-N 局部热点自动精修与排优器
│   ├── docx_patch.py                 # 零依赖无损 .docx（正文/表格/脚注）Word 修订回填器
│   ├── build_release_zip.py          # 一键打包可导入 Claude/Antigravity 的发行 ZIP
│   ├── run_benchmark.py              # 10 例中英双语可复现 Benchmark 自动化跑分与 CI 门禁
│   └── validate_package.py           # 跨平台插件清单与文档链接完整性校验脚本
├── assets/                           # README 真实可视化预览截图
│   ├── ppl-heatmap-preview.png       # 逐句热点热力图实拍截图
│   └── verify-diff-preview.png       # 并排 Diff 与多重门禁实拍截图
├── evals/
│   ├── benchmark.md                  # 双向评测规则说明（SF 该改 / SNF 防误杀）
│   ├── BENCHMARK_REPORT.md           # 公开评测报告、脱敏 Turnitin 复盘与社区提交规范
│   └── cases/corpus.json             # 10 例无隐私双语评测语料（6 中 + 4 英）
├── tests/
│   └── test_deai.py                  # 扫描器、验收器与 .docx/.md 解析单元测试
├── .claude-plugin/                   # Claude Code 插件市场清单
├── .cursor-plugin/                   # Cursor 插件清单
├── agents/openai.yaml                # OpenAI Codex UI 元数据
└── .github/workflows/ci.yml          # Ubuntu / Windows / macOS 全平台自动化测试流
```

---

## 研究参考与致谢

本项目的规则边界与词频模型参考了以下公开实证研究与开源社区探索：

- **Wikipedia WikiProject AI Cleanup**: [Signs of AI writing](https://en.wikipedia.org/wiki/Wikipedia:Signs_of_AI_writing)
- **Kobak et al. (2024)**: *Delving into ChatGPT usage in academic writing through excess vocabulary* ([arXiv:2406.07016](https://arxiv.org/abs/2406.07016), 1400 万篇 PubMed 摘要词频分析)
- **Liang et al. (2024)**: *Mapping the Increasing Use of LLMs in Scientific Papers* ([arXiv:2404.01268](https://arxiv.org/abs/2404.01268), 95 万篇学术论文跟踪)
- **El Attar et al. (2026)**: *A Systematic Analysis of Linguistic Features in AI-Generated English Text Detection Across Domains and Models* ([arXiv:2606.04177](https://arxiv.org/abs/2606.04177))
- 开源社区旗舰参考：[blader/humanizer](https://github.com/blader/humanizer)、[op7418/Humanizer-zh](https://github.com/op7418/Humanizer-zh)

> **免责声明**：DeAI 旨在帮助真实作者消除大模型润色或辅助写作留下的机械模板痕迹、降低优质规范文本在检测器上的假阳性误判，并守护学术与工程文档的事实准确性。请遵守所在机构或期刊关于生成式 AI 辅助写作的披露与学术诚信规范。

## License

[MIT](./LICENSE)
