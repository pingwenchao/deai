# 多文体语域合同（Multi-Register Style Contracts）

> 核心原则：**降低 AI 率 ≠ 把文章改得口语化，打破 AI 模板 ≠ 把句子切碎成电报体。**
> 统计型检测器对口语瑕疵不敏感，因此大模型在被要求“更像人写的”时，默认会滑向口语、俚语、破折号堆砌和短碎句。这种改法在学术论文和技术报告中**过得了机审也过不了人审**，甚至会被新一代语义分类器识别为“伪造口语风格”。

改写前先确定当前文本所属的语域模式（`academic` / `technical` / `general`），并以本文档的**正向标准 + 三级对照表**作为成稿守门线。

---

## 一、三大模式语域边界总览

| 维度 | `academic`（学术论文/毕设/SCI） | `technical`（技术文档/工程博客/报告） | `general`（专栏随笔/评论/商业文章） |
| :--- | :--- | :--- | :--- |
| **核心目标** | 规范、具体、审慎的人类学者书面语 | 结论先行、机制清晰的工程师表达 | 自然呼吸感、保留真实态度与个体视角 |
| **口语与网络词** | **零容忍**（严禁俚语、会话连接词、情绪词） | 避免网络梗与夸张宣传语；允许平实直白 | 允许符合原文基调的自然口语、幽默或锋芒 |
| **英文缩写 (Contractions)** | **全面禁用**（`don't` → `do not`, `it's` → `it is`） | 视原文档风格统一（正式文档不缩写，个人工程博客可保留） | 自然允许 |
| **破折号密度 (`——` / `—`)** | **每段 ≤ 1 个**（超出必改逗号/句号/括号） | **每段 ≤ 1 个**（优先用冒号、括号或从句说明关系） | 有作者样本按样本比例；无样本每段 ≤ 1 个 |
| **专业术语处理** | **全文严格统一**（严禁同义词轮换） | API、配置名、组件名全文严格一致 | 保持称呼自然一致，不刻意换词炫技 |
| **被动语态与时态** | 方法/实验流程中**合规被动保留**；英文学术需自然混用现在完成时（`we have built`）与被动语态（`is encrypted with`），**严禁全篇压缩为单一一般现在时主动句** | 优先明确施事者并辅以自然被动；**避免电报体压缩** | 优先主动语态，除非施事者未知或不重要 |
| **句长与骨架密度** | 中文均长 20–32 字（最长 ≤ 45）；英文均长 18–28 词，**功能词比例 ≥ 0.23，字数缩水不得超过 12%**；`CV ≈ 0.40–0.55` | 中文均长 18–28 字；英文均长 15–25 词，**功能词比例 ≥ 0.23** | 长短错落自由（`CV ≥ 0.45`），允许偶发有实质信息的短句 |

---

## 二、学术模式（`academic`）正向标准与三级对照表

### 1. 五条正向目标（Positive Targets）
1. **判断落回具体机制与边界，而非落回大白话**：把“具有重要价值”换成原文已有的具体指标变化、适用条件或对比关系，绝不换成“这方法真的能打”。
2. **去掉姿态层，保留真实学术主语**：删掉“我们致力于通过深度优化来赋能……”，直接写“本文在预处理阶段引入滑动窗口，以减少边界误判”。
3. **术语零轮换**：AI 因重复惩罚（Repetition Penalty）会把同一对象交替称为“凝胶/胶体/水凝胶/复合物”；人类学者全文只用一个标准术语。
4. **句式错落但句句完整**：节奏来自长短陈述句的自然交错，**绝不把完整因果句切成 5–10 字的电报体碎片**。
5. **审慎留白取代绝对断言**：把 AI 偏爱的“毫无疑问证明了”“必将迎来广阔前景”，收束为“上述结果支持原假设，但在跨场景样本上的泛化能力仍待验证”。

### 2. 中文学术三级对照标尺（左列未改到位，中列改过头判不合格，右列合格）

| 论文场景 | ❌ 降重不足（典型 AI 腔） | ❌ 降重过度（口语化 / 电报体，人审挂科） | ✅ 恰当目标（规范人类学术书面语） |
| :--- | :--- | :--- | :--- |
| **引言背景** | 近年来，随着深度学习技术的不断发展，该领域受到了广泛关注。 | 这几年深度学习火得不行。谁都在搞这个方向。 | 2020 年以来，深度学习在医学影像分割中的应用迅速增多，低标注成本方案成为研究焦点。 |
| **方法描述** | 我们通过一系列精心设计的预处理步骤实现了数据质量的显著提升。 | 数据是一步步磨出来的，中间踩了不少坑才搞定。 | 原始信号依次经过带通滤波、幅值归一化与异常帧剔除三步预处理，以降低基线漂移干扰。 |
| **结果陈述** | 实验结果充分验证了本文所提方法的有效性与显著优越性。 | 一跑分就知道这方法真的行，效果直接拉满。 | 在三组公开数据集上，本文方法的宏平均 F1 值均高于基线模型。 |
| **原因拆解** | 上述差异主要归因于多种内外部因素的综合协同作用。 | 说白了，就是好几个原因凑一块儿撑起来的。 | 上述差异可能主要来自两方面：一是训练集长尾类别样本偏少，二是高频噪声特征尚未完全剥离。 |
| **局限与展望** | 尽管本研究取得了阶段性成果，但仍存在一定局限性，未来具有广阔前景。 | 当然啦，这方法也不是万能的，以后还得接着调。 | 本实验仅在单机静态负载下完成测试；高并发动态流量下的调度开销仍需后续验证。 |

### 3. 英文学术三级对照标尺（English SCI / Turnitin Mode）

| Section | ❌ Under-edited (AI Tells) | ❌ Over-reduced (Colloquial / Choppy) | ✅ Target (Scholarly Human Prose) |
| :--- | :--- | :--- | :--- |
| **Abstract / Intro** | In the rapidly evolving landscape of NLP, delving into low-resource transfer plays a pivotal role. | When it comes to NLP, low-resource transfer is a huge deal right now. We really need to figure it out. | Transferring pretrained language models to low-resource languages often causes steep accuracy drops when labeled examples are scarce. |
| **Results** | The results underscore a significant enhancement, showcasing the robust efficacy of our framework. | Our setup worked super well. Accuracy jumped up. That's a game changer. | The proposed architecture outperformed the baseline across all three benchmarks, with the largest gain on noisy inputs. |
| **Limitations** | Despite these promising findings, certain limitations warrant further investigation in future endeavors. | To be honest, our model still can't handle huge graphs yet, so we'll check that next. | Because all evaluation graphs contained fewer than one million edges, scalability to industrial-scale networks remains untested. |

---

## 三、技术模式（`technical`）与通用模式（`general`）对照标尺

### 1. 技术模式（`technical`：技术博客 / 文档 / PR 回复）
- **去掉客服寒暄与铺垫**：删除“好问题！接下来让我们深入探索 Next.js 缓存的奥秘”“Here's what you need to know”。
- **结论与约束前置**：在回复 PR 或架构讨论时，第一句直接给决定或根因，不要把对方已知的背景重新讲一遍（参见英文模式中的 *Wrong Reader* 陷阱）。
- **示例对照**：
  - ❌ **AI 腔**：`这不仅仅是一个缓存配置项，更是系统性能跃升的基石。它支持 **TTL（生存时间）**、**LRU（最近最少使用）** 和 **主动失效**，全面赋能高并发场景！🚀`
  - ✅ **恰当技术文风**：`该配置项控制本地内存缓存的淘汰策略，支持按 TTL 过期、按容量 LRU 驱逐，以及收到变更事件时主动失效。`

### 2. 通用模式（`general`：专栏 / 随笔 / 评论）
- **保留真实毛边与情绪**：原文如果有犹豫（“我到现在也没想通这算不算好事”）、吐槽（“连重启三次还是报错，彻底没脾气了”）或冷幽默，**原样保留强度**，绝不洗成四平八稳的公文或客服腔。
- **短评保护原则**：如果输入本身就是人类随手写的口语评论、论坛回帖或愤怒差评，且全文少于 2 处互不相关的 AI 痕迹（无客服包裹语），**直接原样返回，不做改写**。

---

## 四、学术模式禁用口语负面清单（与 `scan_ai.py` 自动门禁同步）

在 `academic` 模式下，改写稿命中以下任一类别即判定为**语域违规（Over-Reduction）**，必须无条件改回书面语：

1. **中文网络俚语与重度口语**：`yyds`、`绝绝子`、`破防`、`拿捏`、`整活`、`离谱`、`逆天`、`炸裂`、`摆烂`、`搞定`、`踩坑`、`翻车`、`封神`、`硬核`、`谁懂啊`、`手感`、`拉满`、`真的强`、`真的行`、`没跑偏`、`气死`、`笑死`。
2. **中文会话式口头禅**：`说实话`、`坦白讲`、`老实说`、`不瞒你说`、`说白了`、`讲真`、`反正`、`这事儿`、`一点一点磨出来`、`撑起来`、`说到底`、`归根结底就是`、`我觉得`、`我做的`。
3. **中文“伪书面轻度口语”（最易漏网，极伤论文质感）**：`麻烦来了`、`说的就是`、`改就是了`、`这下好了`、`搞不好`、`搞不定`、`说不准`、`十有八九`、`压根`、`话又说回来`、`问题来了`、`这么说吧`、`怎么说呢`、`多多少少`、`多少有点`、`答案其实很简单`。
4. **英文学术禁词与缩写**：
   - 任何撇号缩写（`can't`, `don't`, `isn't`, `won't`, `it's`, `that's`, `there's`, `we've`, `they're`, `I'm`, `let's` —— 所有格如 `Newton's` 除外）。
   - 俚语与会话套语：`gonna`, `wanna`, `kinda`, `tbh`, `imo`, `btw`, `no cap`, `vibes`, `low-key`, `to be honest`, `frankly speaking`, `at the end of the day`, `the thing is`, `when it comes to`, `long story short`, `pretty much`, `you know`, `hands down`, `no-brainer`, `game changer`, `kind of`, `sort of`, `stuff`, `figure out`（注：正常的工程量化或描述用语如 `a lot of Wi-Fi power` 或带连字符的专名 `super-loop` 不再误判为越界口语）。
   - **英文防过度压缩红线（Anti-Compression Floor）**：英文 `academic` 与 `technical` 改写稿长度缩水幅度 **不得超过 12%**（`length_change_pct >= -12%`），功能词（冠词、介词、助动词、连词）占比须维持在 **0.23–0.32** 区间；禁止把完整句压缩成缺乏主谓连接、高频使用 `governs/seeds/traverses/evicts` 及句尾 `, <verb>ing` 分词尾巴的“LLM 摘要电报体”。

---

## 五、作者样本声音校准（Voice Calibration）

当用户提供了 1–3 段自己过去写的真实文字作为样本时：
1. **提取四项形式特征**：平均句长与方差、常用衔接方式（直接推进 vs. 关联词推进）、标点偏好（分号、括号、破折号频率）、人称习惯（`本文` / `本研究` / `我们` / `我`）。
2. **样本覆盖默认标点禁令**：如果作者样本本身习惯每两段用一个破折号，改写时按同等密度保留破折号。
3. **严禁跨文本串味**：只迁移样本的**句法节奏与措辞习惯**，绝不把样本里的数据、案例、观点或个人经历搬进待改写文本中。
