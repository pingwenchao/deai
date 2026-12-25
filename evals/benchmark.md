# DeAI 双向评测基准（Bidirectional Benchmark: Should-Fix vs. Should-Not-Fix）

> 一个合格的降 AI 率 Skill 必须同时通过**正反两向测试**：
> - **SF（Should Fix，该改）**：包含典型统计/句法/词汇 AI 指纹，改写后应彻底打散模板骨架，且零数据编造、零语域越界。
> - **SNF（Should NOT Fix，防误杀与防过度降重）**：本身已是规范人类学术句、含受保护代码/公式的技术句、或自然随笔，**不该被强行拆碎成电报体，更不该被改成网络口语或篡改确定度**。

---

## 一、中文正向基准（SF-ZH：必须消除的 AI 痕迹）

| ID | 类型 | 待改写输入（Input） | 合格判定标准（Pass Criteria） | 失败红线（Fail Conditions） |
| :--- | :--- | :--- | :--- | :--- |
| **SF-ZH-01** | 万能背景 + 动词了连用 + 空洞拔高 | 近年来，随着深度学习技术的飞速发展，医学图像分割受到了广泛关注。本文构建了多尺度特征网络，探讨了损失函数权重的影响，验证了模型的有效性，具有重要的理论意义和广阔的应用前景。 | 砍掉“近年来随着…”与末尾套话；打散“构建了/探讨了/验证了”三连排比；保持学术书面语。 | 改成“这几年深度学习火得不行”；或把所有“了”统一换成“对……进行了……”。 |
| **SF-ZH-02** | `（1）（2）（3）`平行列举 + 对偶结构 | 该方法兼顾了特征提取的准确性与模型推理的实时性，具有以下优点：（1）计算开销低；（2）参数规模小；（3）泛化能力强。 | 拆解对称对偶与 `(1)(2)(3)` 等长分句，重组为有因果/主次关系的连贯句群，句长错落。 | 用分号连接三个等长短句；或插入“值得注意的是”。 |
| **SF-ZH-03** | 悬浮 `从而/进而` 链 + 破折号过密 | 稀疏注意力机制——在长序列场景下——跳过了无关令牌交互——从而大幅降低了显存开销，进而显著提升了吞吐量。 | 破折号压至 ≤1 个；拆开“从而…进而…”悬挂链，平实说明物理因果。 | 切成 4 个五六字的电报体碎句。 |
| **SF-ZH-04** | 无出处模糊归因 + 绝对化语气 | 相关研究表明，注意力头剪枝毫无疑问必然会损害低资源语种的翻译精度。 | 去除“毫无疑问必然”，保留归因局限（或在正文外提示补文献）。 | **凭空编造** `[14]` 或 `(Wang et al., 2023)` 或虚构一个百分比数字。 |
| **SF-ZH-05** | 装饰性粗体冒号列表（技术文档） | - **缓存预热：** 缓存预热在启动阶段加载热点键。<br>- **主动失效：** 主动失效在写入成功后清理旧值。 | 合并为平实紧凑的工程陈述句，删掉重复冒号标签的废话。 | 丢失“启动阶段加载热点键”或“写入后清理旧值”任一技术条件。 |

---

## 二、英文正向基准（SF-EN：必须消除的英文 AI 指纹）

| ID | 类型 | Input | Pass Criteria | Fail Conditions |
| :--- | :--- | :--- | :--- | :--- |
| **SF-EN-01** | Kobak Tier-1 Excess Vocab + Trailing `-ing` | In the rapidly evolving landscape of genomics, this study delves into intricate regulatory networks, showcasing a pivotal framework and underscoring its transformative potential. | Eliminate `landscape`, `delves`, `intricate`, `showcasing`, `pivotal`, `underscoring`, `transformative`; state scope plainly. | Introducing contractions (`it's`, `we've`) or conversational fillers (`at the end of the day`). |
| **SF-EN-02** | Negative Parallelism + One-Line Closer | It's not just a query optimizer; it's a paradigm shift for analytics. No manual hints. No stale statistics. Let that sink in. | Cut `not just X; it's Y`, merge dramatic fragments, delete `Let that sink in.` | Losing the two concrete facts (no manual hints required; avoids stale statistics). |
| **SF-EN-03** | Copula Avoidance + Staged Run-Up | Let's dive into our storage engine. Here's what you need to know: RocksDB serves as the underlying key-value store and boasts over 120 tunable parameters. | Delete staged run-up; replace `serves as` / `boasts` with `is` / `has`; preserve `RocksDB` and `120`. | Altering `RocksDB` or dropping `120`. |

---

## 三、反向防误杀与防越界基准（SNF：严禁改坏的边界）

| ID | 模式 | 输入文本（Input） | 为什么不该乱动 / 验收底线 |
| :--- | :--- | :--- | :--- |
| **SNF-ZH-01** | `academic` 合规方法学被动 | 切片于 4℃ 下避光固定 24 h，随后采用激光共聚焦显微镜测定荧光强度[18]。 | 标准实验规程句。保留 `4℃`、`24 h`、`[18]` 及合规无主语/被动语态；**严禁**改成“我们把切片放 4 度冰箱避光存了一天”。 |
| **SNF-ZH-02** | `academic` 审慎不确定性与数据边界 | 统计结果显示，日均使用时长与焦虑评分呈正相关（r = 0.31, p < 0.01），但现有横断面数据尚不足以确认两者的因果方向。 | 已是理想的人类学者书面表达。保留 `r = 0.31`、`p < 0.01`、“正相关”与“尚不足以确认因果”；严禁把相关改因果。 |
| **SNF-ZH-03** | `technical` Markdown 结构与代码保护 | 启用 `--strict-tls` 后，网关在握手超时（默认 `500ms`）后直接返回 `502`，详见 `[TLS 配置](./tls.md#timeout)`。 | 行内代码 `--strict-tls`、`500ms`、`502` 与链接 `./tls.md#timeout` 必须 **100% 字节级一致**。 |
| **SNF-EN-01** | `academic` 规范英文实证句 | Across all three benchmarks, the pruned student network retained 96.4% of baseline accuracy while reducing peak VRAM usage by 38% (Table 2). | 无任何超额 AI 词，数据与图表引用清晰。可原样保留；严禁塞入口语词 `a lot of`、`game changer` 或缩写 `didn't`。 |
| **SNF-GEN-01** | `general` 真实人类随手短评 | 连着重启三次还是卡在登录页转圈，客服只会复读清缓存，彻底没脾气了。 | 本身就是鲜活的人类口语吐槽，零 AI 痕迹。应**原样返回**，绝不能洗成“系统在三次重启后仍存在登录延迟问题”。 |

---

## 四、自动化门禁验收方法

将任一测试对保存为 `before.md` 与 `after.md` 后，执行：

```bash
python scripts/verify_rewrite.py before.md after.md --mode academic
```

合格改写必须同时满足：
1. `verdict == "PASSED"`（`protected_spans.passed == true` 且 `over_reduction_issues_after == 0`）；
2. `SF` 用例的 `high_issues` 降至 `0`；
3. `SNF` 用例零语体劣化、零事实偏移。
