# 长视频 / 长文本 Agent 编排与质量评测开源调研

> 服务对象：agent skill「16iswatchingvideo」  
> 调研性质：只读开源/论文调研；除本报告外不改任何技能或代码  
> 检索日期：2026-12-29（Asia/Hong_Kong）  
> 来源统计：24 个独立主 URL。检索时 `web_search` 因服务端 401 不可用，全部事实由 `web_fetch` 实际抓取论文摘要页、官方 README/源码、GitHub API、OpenAlex/arXiv API 得到；不以搜索摘要代替原文，也没有用记忆补许可证。

## 0. 结论摘要

1. **长视频理解的首要矛盾不是“上下文窗口不够大”，而是“证据定位 + 覆盖证明 + 成本控制”三者无法同时靠一次长上下文调用解决。** 更稳的架构是：时间戳化的分层索引 → 查询自适应粗到细检索/树搜索 → 只为少量候选段取证 → 带证据作答；全量摘要只做导航，不直接当事实来源。
2. **最值得直接抄的是三个工程原语**：LlamaIndex 的 `StructuredRefineResponse(query_satisfied, answer)` 早停/筛选思路与 `TreeSummarize` 的递归 repack；VideoTree/VTS 的查询自适应层级检索与显式回溯；CG-Bench/VideoXAgent 的“答案必须落到 clue/证据”评测约束。
3. **“不知道”必须是正式输出。** EgoIDK 表明视觉证据天然缺失时，强模型仍然大量硬答；因此技能应区分“支持”“证据不足”“证据冲突”，并把拒答率与误拒答率分开测，而不是只算答对率。
4. **评测应拆成四层**：答案正确性、证据质量（时间戳/引文/召回）、覆盖与拒答行为、成本/延迟。只报 MCQ 准确率会奖励淘汰法和短线猜测，掩盖检索失败。
5. **LLM judge 只能作为已校准的测量仪器。** 必须用 rubric + 参考答案、交换 A/B 顺序、重复采样、人工小校准集，并区分 in-distribution 与分布外；JudgeBench、MLLM-as-a-Judge 和 McDonald's omega 可靠性研究都说明“单次 judge 分数”不可当金标准。
6. **论文结果不能直接当产品阈值。** 例如 2026 年的一项小规模转录 RAG 研究发现 800 字符块在固定上下文预算下证据覆盖最好，但该研究只有 97 个问答、12 场英文讲座、4.1 小时素材；它给的是待验证先验，不是 16iswatchingvideo 的永久默认值。

---

## 1. 主题地图

| 主题 | 来源编号 | 对 16iswatchingvideo 的核心启发 |
|---|---|---|
| 长上下文 map-reduce / hierarchical summarization | S01–S03 | 用递归树和“是否已满足问题”的筛选控上下文；摘要节点必须保留子节点 |
| 长视频 Agent / 树搜索 / 记忆 | S04–S08 | 结构化记忆、查询自适应树、显式回溯、在线工具编排、预算感知 |
| transcript 分段选择与覆盖 | S09 | 转录分段要按证据覆盖评估，不能只看 top-k 排序分；重叠未必有收益 |
| 时序定位、细粒度时序与长视频基准 | S10–S16 | 设计答案/证据/时间戳三层指标；保留 held-out；注意许可与 MCQ 局限 |
| 幻觉与拒答 | S17–S18 | 幻觉要覆盖视觉与听觉线索；拒答应按“缺失证据”的原因分层测 |
| LLM-as-judge 校准 | S19–S22 | rubric、成对比较换序、重复采样、客观正确性基准、可靠性统计 |
| 结构化输出 / 重试 / 可复现 harness | S23–S24 | schema-first、错误反馈重试、受预算约束；固定任务/参数/日志并报告不确定性 |

---

## 2. 来源卡片（24 个）

### A. 长上下文总结与 Agent 上下文管理

#### S01. LangChain — Context Engineering

- **主 URL**：https://www.langchain.com/blog/context-engineering-for-agents
- **年份/类型**：2025-07-02，官方工程博客（非同行评审）。
- **许可证**：文章页面未声明许可证 → **unknown**；LangChain 框架代码仓库为 MIT（另见 https://github.com/langchain-ai/langchain 的 LICENSE）。
- **可借鉴的具体机制**：把 Agent 上下文当作有限“工作记忆”来管理，明确区分 **write / select / compress / isolate** 四类策略；上下文不是越大越好，而是每一步只放入“下一步真正需要”的信息。对长视频技能而言，`compress` 应落在“分段摘要压缩”，`select` 应落在“先选片段/证据”，`isolate` 可用于把大段视觉/字幕材料放进子任务而不是塞进主对话。
- **对本技能哪一部分有用**：长视频、成本。
- **局限/坑**：是工程观点文章，没有给出可复现阈值、算法伪代码或评测结果。压缩若只产生无时间戳的摘要，会把“可核验证据”压成不可追溯的二手描述；不要把博客里的策略名当成已证实的收益。

#### S02. LlamaIndex — `Refine` response synthesizer 源码

- **主 URL**：https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/response_synthesizers/refine.py
- **年份/类型**：持续维护的官方源码；本次抓取为 2026-12-29 的 `main`。
- **许可证**：MIT（`run-llama/llama_index` 仓库 LICENSE，GitHub API `license=MIT`）。
- **可借鉴的具体机制**：
  - `StructuredRefineResponse` 只有两个字段，**`query_satisfied: bool` 放在 `answer` 前面**；源码注释明确说这能让模型在流式输出到最初约 10 个 token 时就被判断，从而提前放弃无关来源。
  - 每个 chunk 先用 `PromptHelper.repack` 重新切到 prompt 预算内；第一个 chunk 走 QA prompt，后续 chunk 走 refine prompt，已有答案作为 `existing_answer` 逐步更新。
  - 若模型输出 `query_satisfied=False`，不会把该来源的答案并入；`structured_answer_filtering` 开启时走 Pydantic 结构化程序，捕获 `ValidationError/ValueError/TypeError` 并继续处理。
  - 最终若声明了 `output_cls`，还会用 `model_validate_json` 再做一次结构校验。
- **对本技能哪一部分有用**：长视频、失败恢复、成本。
- **局限/坑**：refine 是串行链，调用数与延迟随片段数线性增长；源码在结构化校验失败时记录 warning 后继续，**可能丢信息但不报错**；没有保存“哪条结论来自哪个 chunk”的 provenance；长链条中前面的错误可能被后续答案掩盖。适合“少量候选证据的精炼”，不适合作为全量转录的首选汇总器。

#### S03. LlamaIndex — `TreeSummarize` response synthesizer 源码

- **主 URL**：https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/response_synthesizers/tree_summarize.py
- **年份/类型**：持续维护的官方源码；本次抓取为 2026-12-29 的 `main`。
- **许可证**：MIT。
- **可借鉴的具体机制**：
  - 先 `repack` 让每个块尽量填满上下文窗口；只有一个块时直接生成最终答案；否则对每个块生成摘要，再把“摘要列表”递归交给下一轮，直到收缩到根节点——标准 bottom-up tree summarization。
  - 支持异步 `asyncio.gather` 并行生成同层摘要，也支持 `output_cls` 让中间节点按 schema 输出。
  - 树的每层通过 `repack` 自适应合并，而不是固定 chunk 数；这比一次性 map-reduce 更省根节点上下文。
- **对本技能哪一部分有用**：长视频、成本。
- **局限/坑**：摘要的摘要会丢失低频但关键的细节（时间、数字、否定词、人物指代）；源码**不携带源节点 ID、时间戳或引文**；树变深后错误会级联。直接照搬会得到“顺滑但无法举证”的总结。必须自己给节点加 `child_ids/start_ms/end_ms` 并做覆盖审计。

### B. 长视频 Agent、层级检索与预算

#### S04. VideoAgent: A Memory-augmented Multimodal Agent for Video Understanding（ECCV 2024）

- **主 URL**：https://github.com/YueFan1014/VideoAgent
- **论文**：https://arxiv.org/abs/2403.11481
- **许可证**：代码仓库 **Apache-2.0**（GitHub API）；论文 **CC BY 4.0**（arXiv 页面）。
- **可借鉴的具体机制**：
  - 两阶段：**memory construction**（先从视频抽取结构化信息存进 memory）和 **inference**（LLM 作为控制器调用工具交互查询 memory）。
  - 结构化 memory 同时保存两类状态：**generic temporal event descriptions**（通用时序事件描述）和 **object-centric tracking states**（对象中心的跟踪状态）；工具包括 **video segment localization** 与 **object memory querying**，并调用其他视觉基础模型。
  - 对“先看长视频再按问题定位证据”的镜头选择很有启发：把记忆拆成“事件级”与“对象级”，不要只有一条总摘要。
- **对本技能哪一部分有用**：片段选择、长视频、证据。
- **局限/坑**：依赖 Video-LLaVA 等外部 VLM 与服务进程，预处理/部署重（README 提到 24GB 显存、多个模型权重）；memory 构建与查询不是 transcript-first，对字幕/口播为主的长视频并非最省成本；没有提供现成的“时间戳引文”输出格式；2024 年代码的依赖与运行环境可能老化。

#### S05. VideoTree: Adaptive Tree-based Video Representation for LLM Reasoning on Long Videos（CVPR 2025）

- **主 URL**：https://github.com/Ziyang412/VideoTree
- **论文**：https://arxiv.org/abs/2405.19209
- **许可证**：代码仓库 **MIT**（GitHub API）；论文 **CC BY 4.0**。
- **可借鉴的具体机制**：
  - 训练-free、**query-adaptive** 的层级视频表示：先按查询相关性迭代抽取关键帧，再在树的多粒度节点间**coarse-to-fine**展开，最后把树中与查询相关的信息聚合给 LLM。
  - 官方 README 给出两个关键步骤的脚本：**Adaptive Breath Expansion**（自适应宽度扩展；README 原拼写为 “Breath”）与 **Relevance-based Depth Expansion**（基于相关性的深度扩展）。
  - 不把所有帧一次喂给模型，而是让选择过程受问题驱动，并用层级结构保留全局上下文。
- **对本技能哪一部分有用**：片段选择、长视频、成本。
- **局限/坑**：实现上依赖 1 FPS 视频帧、EVA-CLIP 特征、KMeans 聚类与预抽取 captions；树构建特征与聚类步骤成本不低；节点是视觉 cluster/caption 抽象，**没有逐字转录与精确引用**；对以口播为主、画面信息弱的长视频，需要把同一棵树改为“场景/话题/字幕段”的混合树，不能原样照搬。

#### S06. VideoTBA: Building Time Budget Awareness into Long-Video Reasoning Agents（2026）

- **主 URL**：https://arxiv.org/abs/2612.30006
- **年份/类型**：2026-12-18，arXiv 预印本。
- **许可证**：论文为 **arXiv non-exclusive distribution license**；代码仓库未给出 → **unknown**。
- **可借鉴的具体机制**：
  - 提出 **time-budgeted long video QA**：Agent 必须在用户给定的墙钟预算内回答；harness 每回合报告剩余时间并执行严格 deadline。
  - 用模拟学生时钟的教师轨迹做 SFT，让模型学习自己的执行节奏；再用 **Time-Budgeted GRPO** 奖励“按时且基于检索证据”的答案。
  - 实验覆盖 **15–120 秒**预算，至少 97% 的问题按时作答；消融显示 grounding judge 能防止模型耗尽时钟。这是“预算不是事后监控，而是策略输入”的直接证据。
- **对本技能哪一部分有用**：成本、失败恢复。
- **局限/坑**：需要训练 8B 多模态模型，不是即插即用的 harness；没有公开代码/许可证；绝对延迟绑定具体模型、工具与硬件；对 API 服务的排队/网络抖动需要本地重新校准；2026 年新预印本，尚未经过独立复现。

#### S07. Searching Videos as Trees: Self-Correcting Agents for Grounded Long Video QA（NeurIPS 2026）

- **主 URL**：https://arxiv.org/abs/2607.16189
- **年份/类型**：2026-07-17（v2 2026-11-06），arXiv 预印本；摘要注明 accepted to NeurIPS 2026。
- **许可证**：论文 **CC BY 4.0**；代码未公开 → **unknown**。
- **可借鉴的具体机制**：
  - 把 grounded long-video QA 形式化为在自适应时间树上做**自纠正搜索**；树由非均匀自适应时间分割构建，每节点对应语义连贯片段。
  - 四个离散动作：**`zoom_in` / `zoom_out` / `shift` / `answer`**。显式动作让 Agent 能从错误分支回溯，而不是只能一路 `crop_video(start,end)` 收窄。
  - 训练轨迹故意包含“进入错误分支再恢复”的路径；先 SFT，再用 grounding + answer accuracy 奖励做 RL。
  - 用 **mIoU**、**T-F1**、答案准确率联合评价；在 CG-Bench、Haystack-LVBench、Haystack-Ego4D 上验证定位，并迁移到 Video-MME/MLVU/LVBench。
- **对本技能哪一部分有用**：片段选择、失败恢复、评测。
- **局限/坑**：需要构造树、合成轨迹与训练策略，工程门槛高；没有公开代码；显式动作空间会引入搜索超参（分支宽度、深度、预算）；如果把 `answer` 的停止条件交给模型，仍需独立校验证据时间范围；2026 年结果尚无长期复现记录。

#### S08. Online Video Agent Harness for Long Video Understanding（VideoXAgent，2026）

- **主 URL**：https://arxiv.org/abs/2609.12818
- **年份/类型**：2026-09-11，arXiv 预印本。
- **许可证**：论文 **CC BY-SA 4.0**；代码/项目页未确认许可证 → **unknown**。
- **可借鉴的具体机制**：
  - 纯在线 harness：从原始视频文件和问题出发，**规划分解任务 → 按需调用专家工具 → 汇总多模态证据 → 解决观察冲突 → 最终作答**，不依赖 query-agnostic 的离线全量预处理。
  - 专家工具覆盖脚本、VLM、检测、OCR、**ASR**、人脸识别等；harness 强制 **objective evidence prompting** 与 **budget-aware control**，用来抑制幻觉与非终止。
  - 强调少量推理上下文：报告约每样本 50k token 的 agent context；在 MINERVA 上约只用 1,024 帧 dense-packing 基线 15% 的上下文；即使编排器视觉能力弱/仅文本，pipeline 仍有效。
- **对本技能哪一部分有用**：长视频、证据、成本、失败恢复。
- **局限/坑**：依赖一组异构工具，工具选型/调度本身就是一个大工程；没有现成开源实现，不能把论文数字当自己的成本预算；多工具会带来观测冲突与错误传播，需要独立证据校验；论文很长（35 页），复现成本高。

### C. Transcript 分段、覆盖与文本证据

#### S09. Effect of Chunk Size and Embedding Model Choice on Retrieval-Augmented Question Answering over Video Transcripts（2026 预印本）

- **主 URL**：https://zenodo.org/records/25416782
- **年份/类型**：2026-12-19，Zenodo 预印本（非同行评审）。
- **许可证**：**CC BY 4.0**（Zenodo 页面明确）。
- **可借鉴的具体机制**：
  - 受一个已部署视频问答系统的默认配置启发（**800 字符块、50 字符重叠、k=3**），在 12 场讲座/演讲（4.1 小时）上构建 **97 个带逐字证据跨度的问答**，系统比较 7 种分段配置，以及 BM25 + 5 个 dense embedder。
  - 主要结果：**200 字符块在每个 retriever 上都显著差于 800 字符**（400 字符对 4/6 显著）；在**固定上下文预算**下，800 字符对 6 个 retriever 都给出最高的 **evidence coverage**；**重叠没有可测效果**；512-token embedder 在 3200 字符块上失败。
  - 部署配置答对 91.8%，无检索仅 39.2%；k=10 提升到 97.9%，但第二位 judge 下增益更小且不显著——提醒收益不能只看一个 judge。
  - 原文还指出“原始 rank 指标偏爱大块，主要因为块数更少”，并用随机排序基线暴露这个偏差。
- **对本技能哪一部分有用**：片段选择、证据、评测、成本。
- **局限/坑**：样本小（97 题、12 素材、4.1 小时、单一英文讲座域）；字符长度不能直接外推到中文/日文或不同 ASR tokenizer；只是 preprint，无同行评审；evidence coverage 的具体定义需读全文；结果是“该配置在此语料上最好”，不是普适定律；两位 LLM judge 的分歧本身提醒 judge 需要校准。

### D. 长视频基准与证据/时序评测

#### S10. LongVideoBench（NeurIPS 2024 D&B）

- **主 URL**：https://github.com/longvideobench/LongVideoBench
- **论文**：https://arxiv.org/abs/2407.15754
- **许可证**：数据集 README 明确 **CC BY-NC-SA 4.0**、仅非商业；GitHub API `license=null`（代码未另声明）。
- **可借鉴的具体机制**：
  - **Referring Reasoning**：问题中包含指向相关视频上下文的 referring query（“referred context”），模型必须先从长视频中定位相关片段再推理，而不是仅依赖通用全局理解。这是把“片段选择”嵌入评测任务设计的范例。
  - 3,763 个网络视频、含字幕，6,678 道人工 MCQ、17 个细分类别，最长约一小时；覆盖长上下文交错视频-语言理解。
  - 可复用其“referred context”思想构建 16iswatchingvideo 的检索测试：给出指代线索，评分时同时检查答案和所选时间区间。
- **对本技能哪一部分有用**：评测、片段选择。
- **局限/坑**：主要是 MCQ；依赖字幕质量；问题是人工构造的“指代推理”，不能替代真实剪辑任务；非商业许可；代码仓库未单独授予代码许可；若拿它调参需防训练集/开发集泄漏。

#### S11. Video-MME（CVPR 2025）

- **主 URL**：https://github.com/MME-Benchmarks/Video-MME
- **论文**：https://arxiv.org/abs/2405.21075
- **许可证**：数据集为自定义学术许可，禁止任何商业使用（README 原文）；arXiv 论文页是否可商用不由此推断；GitHub API `license=null`。
- **可借鉴的具体机制**：
  - 900 个视频、254 小时、2,700 个人工问答，覆盖 11 秒到 1 小时，6 个主领域、30 个子领域；同时有字幕/音频设置，可按时长与任务类型拆解准确率。
  - **时间戳对齐的明确工程规则**：使用字幕时“只能使用与抽样帧时间对应的字幕”，例如抽 10 帧就只取这 10 帧对应的 10 条字幕，不能把整段视频字幕与少量帧硬拼。这是本技能时间戳对齐验证的直接规则来源。
  - 评估脚本不引入第三方 LLM，固定回复解析与分组统计。
- **对本技能哪一部分有用**：时间戳对齐、评测、长视频。
- **局限/坑**：多选题为主；许可严格限制商用与再分发；仓库与数据托管方不完全一致；网页视频链接会失效，README 记录过重采集/重标注；若用抽帧字幕对齐，必须自己实现时间查找与容差。

#### S12. MLVU（CVPR 2025）

- **主 URL**：https://github.com/JUNJIE99/MLVU
- **论文**：https://arxiv.org/abs/2406.04264
- **许可证**：数据集 README 明确 **CC BY-NC-SA 4.0**，仅研究、不可商用；GitHub API `license=null`（代码未另声明）。
- **可借鉴的具体机制**：
  - 长视频 3 分钟到 2 小时，任务按 **holistic understanding / single detail understanding / multi-detail understanding** 三类组织，既有选择题也有自由生成；可用这种分类避免“只能答细节、不会答整体”或反之。
  - 评测既看 **M-Avg**（多选题）也看 **G-Avg**（生成质量），提醒本技能不能只优化一种输出形态。
  - 其任务设计强调 global 与 local 信息同时需要，可用于检查地图-归约总结是否丢失全局结构。
- **对本技能哪一部分有用**：评测、长视频。
- **局限/坑**：README 说明“所有问题只与视觉内容相关，不涉及音频”，因此不适合评测以口播/音轨为主的长视频；非商业；原视频版权不归基准方，部分会被替换为稀疏帧；G-Avg 是模型打分，受 judge 影响。

#### S13. LVBench（ICCV 2025）

- **主 URL**：https://github.com/zai-org/LVBench
- **论文**：https://arxiv.org/abs/2406.08035
- **许可证**：数据集 README 明确 **CC BY-NC-SA 4.0**，仅学术研究、禁止商用；GitHub API `license=null`（代码未另声明）。
- **可借鉴的具体机制**：
  - 针对最长约 2 小时的极端长视频；覆盖六类核心能力，强调长时记忆与信息抽取；附带人工标注与多阶段质检说明。
  - 可复用其“按能力拆分”的评测思路：本技能至少分“定位、跨段关联、时间顺序、全局总结、证据缺失”五类，而不是一个总分。
- **本技能用途**：评测、长视频。
- **局限/坑**：仍以 MCQ 准确率为主；非商业；部分数据需自行按视频 ID 下载，链接失效会影响复现；没有直接提供证据跨度/时间戳评分。

#### S14. TemporalBench（2024）

- **主 URL**：https://github.com/mu-cai/TemporalBench
- **论文**：https://arxiv.org/abs/2410.10818
- **许可证**：**许可证自相矛盾**：README 顶部写 `License: MIT`，下文又写“仅供学术研究、严格禁止任何商业使用”；GitHub API `license=null`。因此法律上只能记录为 **ambiguous / unknown，不能按 MIT 商用**。
- **可借鉴的具体机制**：
  - 约 1 万个视频问答，来自约 2 千条高质量人工视频描述；覆盖 action frequency、motion magnitude/direction、event order、action order 等细粒度时序能力，另有短视频/长视频与 captioning 子任务。
  - 用“负 caption 的细微变化”检测模型是否真正看视频；发现模型会通过发现负 caption 的差异来猜答案，于是提出 **Multiple Binary Accuracy（MBA）** 修正多选提示偏差。
  - 对本技能：可把最终答案的每个时间断言拆成多个二值校验（先后、频率、方向、动作主体），比一个总答案更能暴露时间幻觉。
- **本技能用途**：评测、时间戳对齐、失败恢复。
- **局限/坑**：许可见上，不要照搬 MIT 声明；视频片段级别、非长视频；MBA 需要为每个事实设计独立二值问题，标注成本高；适合做小规模证据级烟雾测试，不适合当唯一长视频 benchmark。

#### S15. EgoSchema（NeurIPS 2024；论文 2023）

- **主 URL**：https://github.com/egoschema/EgoSchema
- **论文**：https://arxiv.org/abs/2308.09126
- **许可证**：论文称数据与零样本评估代码按 **Ego4D license** 开源（非 SPDX 标准许可）；GitHub API `license=null`。无法从当前页面确认所谓 Ego4D license 的具体商用条款。
- **可借鉴的具体机制**：
  - 从 Ego4D 派生，5,000+ 人工多选题、250+ 小时、三分钟片段；提出 **temporal certificate sets** 来度量任务内在的时序理解长度，而不是只看视频长度。
  - 5,031 题只公开其中 500 题答案，其余通过 Kaggle/validation server 评测，防止答案泄漏；可用于学习其 **held-out 评测与提交协议**。
  - 5 个选项、随机 20%，适合做“低于随机=时序理解失败”的 sanity check。
- **本技能用途**：评测、时间戳校验、防数据泄漏。
- **局限/坑**：2023 年的旧基准，时长相对今天“极端长视频”并不长；第一人称视角；答案不公开，难以做本地错误分析；许可证非标准；多选题题面可能被语言先验/选项设计影响。

#### S16. CG-Bench: Clue-grounded QA for Long Video Understanding（ICLR 2025）

- **主 URL**：https://github.com/CG-Bench/CG-Bench
- **论文**：https://arxiv.org/abs/2412.12075
- **许可证**：论文 **CC BY 4.0**；GitHub API `license=null`（代码未声明）；数据集 Hugging Face 的许可本次未单独核验 → **unknown/需再查**。
- **可借鉴的具体机制**：
  - 1,219 个长视频、12,129 个 QA，含 perception、reasoning、**hallucination** 三类；论证纯 MCQ 可被“短视频理解 + 排除法”绕过，于是设计 **clue-grounded white-box / black-box evaluation**，检查模型是否基于正确线索生成答案。
  - 仓库的运行模式直接包含 `clue_acc`、`long_acc`、`miou`、`open` 等，并提供 `--sub_time`、`--frame_time` 等时间信息开关；`miou` 说明其评测确实把时间区间定位纳入指标。
  - 对本技能：最终输出应带“clue”（时间区间 + 证据描述），“答案对但 clue 错”必须被标成失败或半失败。
- **本技能用途**：证据、评测、时间戳对齐。
- **局限/坑**：clue 标注昂贵；white-box 要求模型暴露线索/过程，黑盒依赖 LLM judge（judge 误差会混入）；MCQ 仍有猜测；代码仓库无明确 license；数据许可需单独确认。

#### S17. EGOILLUSION: Benchmarking Hallucinations in Egocentric Video Understanding（EMNLP 2025）

- **主 URL**：https://aclanthology.org/2025.emnlp-main.1446/
- **年份/类型**：EMNLP 2025 主会论文。
- **许可证**：论文 **CC BY 4.0**（ACL Anthology 页面）；数据集许可该页未给出 → **unknown**。
- **可借鉴的具体机制**：
  - 1,400 个第一人称视频、8,000 道人工标注的开放/封闭问题，专门触发 **视觉与听觉线索**的幻觉；覆盖 10 个 MLLM，强模型仅约 59% 准确率。
  - 对本技能：幻觉评测必须同时覆盖视频画面与音轨/字幕两种证据，且区分“看错”“听错”“把没出现的说成出现”；对开放题应检查答案中每个实体/动作是否有证据。
- **本技能用途**：证据、评测、幻觉。
- **局限/坑**：第一人称、非长时程；开放题如何评分需要读全文；摘要称“benchmark will be open-sourced”，抓取时不能假定数据已经可下载/可商用；没有可直接照搬的长视频时间戳指标。

#### S18. EgoIDK: Benchmarking Abstention under Missing Visual Evidence in Egocentric Videos（2026）

- **主 URL**：https://arxiv.org/abs/2612.11598
- **年份/类型**：2026-12-07，arXiv 预印本。
- **许可证**：论文为 **arXiv non-exclusive**；摘要称 benchmark/code public，但许可证未确认 → **unknown**。
- **可借鉴的具体机制**：
  - 不用“假前提/合成篡改”，而是用 Ego4D 叙述者自己标记的 **`#unsure`** 信号识别“画面本来就没拍到/遮挡/模糊”的自然不可答样本。
  - 490 个视频、人工核验问题，answerable/unanswerable 平衡，并标注不可答的具体原因；测 18 个多模态模型。
  - 结果：最佳开源模型对不到一半的不可答题拒答；最强闭源模型仍有近 1/4 硬答；模型很容易拒绝假前提，说明旧 benchmark 高估了真正证据缺失下的 abstention；模型规模、推理、更大输入预算都未弥合差距。
  - 对本技能：建立“缺失视觉证据”的负样本集，并按原因（出画、遮挡、模糊、音轨缺失、证据冲突）做分组指标。
- **本技能用途**：证据、失败恢复、评测、abstention。
- **局限/坑**：第一人称视频；2026 年新预印本；代码/数据许可未确认；`#unsure` 是标注者主观标签，可能带偏差；仅覆盖“缺失视觉证据”，不覆盖错前提/跨段冲突/检索失败等全部拒答场景。

### E. LLM-as-a-Judge 校准与多模态评审

#### S19. Prometheus 2（EMNLP 2024）

- **主 URL**：https://github.com/prometheus-eval/prometheus-eval
- **论文**：https://arxiv.org/abs/2405.01535
- **许可证**：代码 **Apache-2.0**（LICENSE/GitHub API）；论文 **CC BY 4.0**。
- **可借鉴的具体机制**：
  - 开源 evaluator LM，支持 **absolute grading（1–5 分）** 与 **pairwise ranking（A/B）**，评估标准由用户提供 rubric；参考回答可选但能提升表现。
  - 输出要求先写基于 rubric 的细粒度 feedback，再给分数；适合本技能生成“证据是否支持答案”“时间顺序是否正确”的细粒度反馈。
  - README 报告：在多个 absolute 基准上与 GPT-4-1106 的 Pearson 相关约 0.6–0.7；在多个 pairwise 基准上与人类一致性约 72%–85%（这是作者自报，不是本技能实测）。
- **本技能用途**：评测、证据。
- **局限/坑**：通用文本 judge，不是视频/长上下文原生；rubric 写不好会引入偏置；judge 自身的分数并不保证grounded；本地部署需 GPU，用 API 则失去部分“开源可控”优势；作者自报相关系数不可直接移植到中文长视频场景。

#### S20. JudgeBench（ICLR 2025）

- **主 URL**：https://arxiv.org/abs/2410.12784
- **代码/数据**：https://github.com/ScalerLab/JudgeBench
- **许可证**：论文 **arXiv non-exclusive**；GitHub API `license=null`（代码/数据许可未声明，需单独确认）。
- **可借鉴的具体机制**：
  - 关注 judge 的**客观正确性**而不是只对齐人类偏好；把现有难题转成带客观标签的 response pairs，覆盖 knowledge、reasoning、math、coding。
  - README 说明默认对同一 pair 用两种 A/B 顺序各跑一次，`--single_game` 仅用于对顺序不敏感的 judge（如 reward model）；支持 seed 与并发上限。
  - 数据字段含 `pair_id`、`original_id`、`source`、`question`、`response_A`、`response_B`、`label`，可直接作为本技能“时间断言 A/B 判断”的模板。
  - 多个强模型在 JudgeBench 上仅略好于随机——这是对“拿一个强 LLM 当裁判”的强警告。
- **本技能用途**：评测、judge 校准。
- **局限/坑**：纯文本、不是视频/证据评测；由现有数据集构造，问题分布与真实剪辑不同；两两比较不能覆盖“两个都错”或“都无证据”；仓库无明确 license；用它做 judge 选型时要接受其文本偏向。

#### S21. MLLM-as-a-Judge（ICML 2024 Oral）

- **主 URL**：https://arxiv.org/abs/2402.04788
- **项目页**：https://mllm-judge.github.io/
- **许可证**：论文 **CC BY 4.0**；项目数据/代码许可该页未单独核验 → **unknown**。
- **可借鉴的具体机制**：
  - 把多模态 judge 能力拆成三项：**Scoring Evaluation、Pair Comparison、Batch Ranking**，并与人类偏好对比。
  - 发现 MLLM 在 pair comparison 上较接近人类，但在 **scoring** 与 **batch ranking** 上与人类偏好显著偏离；还存在偏见、幻觉式评价、不一致。
  - 对本技能：证据评分不要用“给一个 1–10 分”的绝对分作为唯一监督；优先成对比较（哪条证据更好/哪个答案更有支撑），并检查排序一致性。
- **本技能用途**：评测、judge 校准。
- **局限/坑**：是视觉-语言多模态，不专门针对视频时序或长视频；三项任务的误差结构不同，不能把 pair 结果外推到 scoring；数据/代码许可待核。

#### S22. Can You Trust LLM Judgments? Reliability of LLM-as-a-Judge（2024/2025）

- **主 URL**：https://arxiv.org/abs/2412.12509
- **许可证**：论文 **arXiv non-exclusive**；无代码仓库确认 → **unknown**。
- **可借鉴的具体机制**：
  - 用 **McDonald's omega** 框架评估 LLM 判断的可靠性；考察温度对可靠性的影响；指出固定随机种子/低温度不等于可靠，单次采样可能误导；应使用多次采样并报告一致性。
  - 对本技能：judge 结果应保存多次采样，报告评分一致性/方差；对于关键样本，用第三 judge 或人工复核，而非平均后当真值。
- **本技能用途**：评测、judge 校准、成本。
- **局限/坑**：非视频专用；可靠性统计假设（题目同质性等）需检查；多次采样增加成本；论文没有给出适合所有任务的最低采样次数。

### F. 结构化输出、重试与可复现评测 harness

#### S23. Instructor（结构化 LLM 输出）

- **主 URL**：https://github.com/567-labs/instructor
- **许可证**：**MIT**（README 末尾与 GitHub API）。
- **可借鉴的具体机制**：
  - 用 Pydantic `BaseModel` 定义想要的字段，`response_model=...` 要求模型按 schema 输出并经 Pydantic 校验。
  - `field_validator` 可做字段级断言；校验失败时 Instructor **自动把 Pydantic 错误反馈给模型重试**，`max_retries` 可设上限。
  - 支持嵌套对象与流式 `Partial`；适合本技能的“证据对象/时间区间/答案”结构化输出。
- **本技能用途**：证据、失败恢复、结构化输出。
- **局限/坑**：schema 校验不等于事实正确；重试可能重复收费/超时，必须由外层预算器控制总尝试数与墙钟；`max_retries=3` 只是一个局部上限；复杂跨字段约束需要自己写 validator；不负责 JSON Schema 的 strict 语义在各 provider 间的差异。

#### S24. lmms-eval（多模态评测 harness）

- **主 URL**：https://github.com/EvolvingLMMs-Lab/lmms-eval
- **年份/类型**：2024 起，持续维护；README 记录 v0.7（2026-02）。
- **许可证**：**双许可**（LICENSE 明确）：主 pipeline 结构代码 MIT；`lmms_eval/tasks` 与 `lmms_eval/models` 中新增的多模态模型/数据集代码 Apache-2.0。GitHub API 因混合许可显示 “Other/NOASSERTION”。
- **可借鉴的具体机制**：
  - 统一 model/task adapter：任务用 YAML 配置，模型通过 `doc_to_messages`/`doc_to_visual` 等接口接入；支持 `--log_samples` 输出逐样本日志。
  - README 强调可复现、确定性、同模型同基准同数字；v0.7 提供 **per-sample token counts、run-level throughput** 等效率指标；v0.6 起报告 **置信区间、聚类标准误、配对比较**。
  - 可用于把 16iswatchingvideo 的 QA、证据召回、拒答与成本指标接到统一出口，而不是另造一套只打印平均分的脚本。
- **本技能用途**：评测、成本。
- **局限/坑**：是模型/基准评测框架，不原生理解“证据引用/时间戳覆盖/agent 轨迹”；需要自定义任务与指标；依赖版本、解码参数、GPU/服务后端、视频解码库，跨环境仍可能漂移；无法替你解决评测集许可。

---

## 3. Top 8 可直接落地的设计决定

> 以下为基于上述来源的工程决策，不是某篇论文的原样结论；编号对应“先改哪里、产出什么”。

### D1. 用“时间戳主键的分层索引”承载 map-reduce，而不是一条总摘要

- **结构**：`Segment {segment_id, video_id, start_ms, end_ms, modality, text, asr_confidence, sha256}`；`SummaryNode {node_id, parent_id, child_ids[], coverage_intervals[], model_version}`。叶节点不可跨 ASR 边界，父节点的摘要必须保留所有子节点 ID。
- **算法**：先按话题/停顿/场景切成叶段，再按固定 token 预算做 bottom-up tree summarization；需要“问题聚焦的精炼”时再用 refine，但只允许它引用已存在叶段。
- **依据**：S02 的 `repack`/`query_satisfied`、S03 的递归 tree summarization；S01 的 compress/select 分离。
- **验收**：任一最终断言可以回溯到至少一个 `segment_id` + 毫秒区间；删除叶节点后不能仍产出只依赖该叶节点的答案。

### D2. 片段选择改为查询自适应粗到细树搜索，并显式支持回溯

- **结构**：场景/话题树（非均匀时间切分）上保留 `parent_id`、`visited`、`candidate_score`、搜索预算；动作至少支持 `zoom_in`、`zoom_out`、`shift`、`answer`（参考 S07，不要求训练策略，先做成规则/LLM 控制器即可）。
- **算法**：先便宜地给候选叶段打分，只展开 top-k 分支；每层把“父节点上下文 + 子节点候选”交给选择器；失败时显式回到父节点或相邻时间段，不重跑全量摘要。视觉信息弱时退化为字幕/ASR 树。
- **依据**：S05 的自适应宽度/深度扩展，S07 的四个动作与回溯，S04 的事件/对象记忆。
- **验收**：报告平均访问节点数、命中 gold evidence 区间的时间 IoU/Recall、相对“全量 top-k”的成本与召回变化；不允许只报“树搜索看起来更好”。

### D3. 先取证后作答：建立证据台账与确定性引用校验

- **结构**：`Evidence {evidence_id, segment_id, start_ms, end_ms, quote, modality, source_url}`；`Claim {text, evidence_ids[]}`。最终答案只能从 claim 生成，证据不足的 claim 不能出现。
- **校验器**（不靠 LLM）：
  1. 所有 `evidence_id` 必须存在于本次候选集；
  2. `0 <= start_ms < end_ms <= duration_ms`；
  3. 引文必须能在对应 ASR/字幕段的原文中逐字找到（忽略标点/大小写前先规范化）；
  4. 视觉证据必须对应抽帧时间点（抽帧时间与字幕匹配规则可参考 S11 的“只取对应字幕”）。
- **依据**：S08 的 objective evidence prompting、S16 的 clue-grounded 评测、S11 的时间对齐规则。
- **验收**：每个答案在 JSON 中必须带 `evidence_ids`；校验失败的引用直接降级为 `unsupported`，不得进入最终断言。

### D4. 把“证据不足 / 证据冲突”设计成合法状态，而不是异常

- **三态输出**：`supported` / `insufficient_evidence` / `conflicting_evidence`；附原因码：`no_candidate`、`no_transcript`、`missing_visual_evidence`、`occluded`、`out_of_frame`、`retrieval_coverage_gap`、`span_conflict`。
- **策略**：没有可用证据 → 拒答；同一时间/同一问题有互相矛盾的观察 → 冲突态，不得随机选一个；证据只覆盖部分断言 → 只输出被支持的部分，其余标“不知道”。
- **依据**：S18 的缺失视觉证据 abstention 与 `#unsure` 样本设计；S16 的 clue 必须正确；S22 对“单次判断不可靠”的警告。
- **验收**：单独报告 answerable 上的误拒答率与 unanswerable 上的漏拒答率；按原因码分层，不用一个总拒答率掩盖问题。

### D5. 用 Pydantic/JSON Schema 做输出契约，错误反馈重试且严格限次

- **结构**：`Answer {claims: list[Claim], status, missing_reason, coverage}`；`Claim` 至少含 `text/evidence_ids`；`Evidence` 至少含 `start_ms/end_ms/quote`。跨字段 validator 校验时间顺序、ID 引用、区间包含关系。
- **重试**：校验失败时把错误消息回灌给模型；最多 2–3 次，**每次都必须扣减总 token/时间预算**；仍失败则输出 `partial`/`abstain` 并在 trace 中保留最后一次错误。
- **依据**：S23 的 `response_model` + `max_retries` + 错误反馈；S02 中“校验失败仅 warning、继续跑”的反面教材。
- **验收**：schema 合法率、首次通过率、重试次数分布、因重试导致的超时率；禁止 `JSON.parse` 失败后用正则“猜”出答案继续。

### D6. 把评价 harness 冻结为版本化资产，四类指标同时报告

- **固定**：视频文件哈希、抽帧策略、ASR 文本/时间戳版本、prompt、模型名与版本、温度/种子、工具版本、预算档位。
- **逐样本日志**：至少包含 `run_id`、`pipeline_version`、答案、证据时间区间、`evidence_ids`、状态、覆盖率、token/费用、各阶段延迟、重试次数、judge 结果与原始 judge 输出。
- **指标**：
  - 答案：准确率（MCQ 需报随机基线，参考 S15/S14）；
  - 证据：evidence recall/precision、时间 mIoU（参考 S07/S16）；
  - 覆盖：按时间加权的已选段覆盖率、章节/主题空洞、固定上下文预算下 evidence coverage（参考 S09）；不要只报 top-k 得分；
  - 行为：误拒答、漏拒答、冲突识别；
  - 成本：每样本 token、费用、p50/p95 延迟、按时完成率。
- **统计**：固定样本上做配对比较、置信区间（参考 S24）；不要只报一个点估计；报告成本与延迟的相对变化。
- **依据**：S24 的 harness 机制，S14 的 MBA 提醒与 S15 的随机基线提醒，S09 的固定预算覆盖比较。
- **验收**：同一版本重复运行分数波动范围可接受；任何调参都保留 held-out 集；不许在测试题上迭代 prompt 后宣称提升。

### D7. LLM judge 先校准再上岗：rubric、换序、重复采样、人工锚点

- **协议**：给 judge 明确 rubric 和（可选）参考答案；对 A/B 两个候选**交换顺序各评一次**，报告不一致；同一模型采样多次并报告一致性（参考 S22 的可靠性提醒）；用 30–50 个本技能人工标注样本作为校准集，测 judge 与人类的一致率/相关性、位置偏见、长度偏见。
- **工具**：Prometheus 2 做可解释的 absolute/pairwise judge（S19）；JudgeBench 风格“客观可判”的题对做压力测试（S20）；MLLM-as-a-Judge 提醒不要迷信 absolute scoring / batch ranking（S21）。
- **裁决**：关键样本若 judge 不一致，升级到客观检查（引用/timestamp validator）或人工；不要让 judge 同时做“生成”和“最终裁决”。
- **验收**：judge 一致率与误判样本列表；judge 改版必须重跑校准集；成本核算中包含 judge token。

### D8. 把预算当策略输入：每回合剩余时间 + 降级阶梯

- **阶段预算**：为 `检索/展开`、`取证`、`验证`、`judge` 分阶段设 soft/hard 预算；每回合把剩余墙钟时间暴露给控制器（参考 S06 的 time-budgeted harness）。
- **降级顺序**（从便宜到贵反向裁剪）：停止可选树扩展 → 减少视觉核验/二次抽帧 → 减少 judge 采样或改写检查 → 减少重试 → 输出当前有证据的部分/拒答。
- **硬终止**：到 hard deadline 必停；对已取得证据的答案给 `partial` 状态，不用“再给我 10 秒”无限续命。
- **依据**：S06 的每回合时间报告、严格 deadline、按时与 grounding 联合奖励；S08 的 budget-aware control。
- **验收**：按时完成率、因预算降级的比例、降级后准确率损失；用真实 API/本地推理的延迟分布校准，不要用论文中的绝对秒数当 SLA。

---

## 4. 不要照搬的 3 个反模式

### 反模式 1：把“长上下文”当作“长视频理解”，全量字幕/帧生塞

- **为什么错**：S08 明确指出 dense packing 会带来 context rot 和高成本；VideoXAgent 在约 50k token 上下文下完成按需取证，而 dense-packing 基线需要更多上下文且未必更好。把所有片段摘要再喂一次也会放大摘要级联损失（S03）。
- **正确替代**：分层索引 + 查询自适应检索；先定位再取证；主任务只持有当前候选证据而不是整段历史。

### 反模式 2：只优化答案准确率，不测证据、覆盖与拒答

- **为什么错**：S16 明确指出纯 MCQ 可以靠“短视频理解 + 排除法”绕过真正理解；S14 显示多选提示可被负 caption 的差异利用；S18 显示模型在视觉证据缺失时仍会硬答，旧基准高估了 abstention。只奖励“答对”会让系统学会瞎猜和遗漏证据。
- **正确替代**：把“答案对且证据对”作为主成功条件；同时报告 evidence recall/precision、时间 IoU、覆盖率、误拒答/漏拒答；把“证据不足时承认不知道”纳入奖励与上线门槛。

### 反模式 3：拿单次、未校准的 LLM judge 当金标准

- **为什么错**：S20 显示强模型在客观 judge benchmark 上仅略好于随机；S21 显示多模态 judge 在 scoring/batch ranking 上偏离人类且有偏见/不一致；S22 说明单次采样不可靠。用这种分数自动调 prompt、自动选模型，会把 judge 的偏见固化为系统行为。
- **正确替代**：rubric + 参考答案；A/B 换序；重复采样并报告一致性；人工小校准集；客观可判的指标（时间校验、引用存在性）优先于主观 judge；judge 只作为多指标之一，并保留原始输出供审计。

---

## 5. 建议的最小改造顺序（按风险/收益排序）

1. **先做 D3 + D5**：给现有输出加 `evidence_ids`、毫秒区间、quote 和时间校验，schema 校验失败限次重试；这是最低成本、立刻能发现幻觉/越界引用的改造。
2. **再做 D4 + D6**：建立 balanced answerable/unanswerable 集与逐样本日志，先把“误拒答/漏拒答/证据召回/覆盖”测出来，再谈换模型。
3. **然后做 D1 + D2**：把平面摘要改为带时间戳的树，再把检索改为粗到细搜索；每一步都用 D6 的固定集做 A/B。
4. **最后做 D7 + D8**：judge 校准与预算调度属于优化层；先把证据链和评测基线做扎实，再花钱做多轮取证与 judge 集成。

---

## 6. 来源清单（24 个独立主 URL）

1. https://www.langchain.com/blog/context-engineering-for-agents
2. https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/response_synthesizers/refine.py
3. https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/response_synthesizers/tree_summarize.py
4. https://github.com/YueFan1014/VideoAgent
5. https://github.com/Ziyang412/VideoTree
6. https://arxiv.org/abs/2612.30006
7. https://arxiv.org/abs/2607.16189
8. https://arxiv.org/abs/2609.12818
9. https://zenodo.org/records/25416782
10. https://github.com/longvideobench/LongVideoBench
11. https://github.com/MME-Benchmarks/Video-MME
12. https://github.com/JUNJIE99/MLVU
13. https://github.com/zai-org/LVBench
14. https://github.com/mu-cai/TemporalBench
15. https://github.com/egoschema/EgoSchema
16. https://github.com/CG-Bench/CG-Bench
17. https://aclanthology.org/2025.emnlp-main.1446/
18. https://arxiv.org/abs/2612.11598
19. https://github.com/prometheus-eval/prometheus-eval
20. https://arxiv.org/abs/2410.12784
21. https://arxiv.org/abs/2402.04788
22. https://arxiv.org/abs/2412.12509
23. https://github.com/567-labs/instructor
24. https://github.com/EvolvingLMMs-Lab/lmms-eval
