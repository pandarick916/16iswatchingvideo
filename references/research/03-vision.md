# 03 · 视觉：关键帧、场景、OCR 与视频理解开源调研

- **调研日期**：2026-12-29（UTC+8）
- **服务对象**：agent skill `16iswatchingvideo`
- **范围**：关键帧/镜头检测、屏幕文字 OCR、视频理解、时间戳 grounding、自适应采样与片段选择
- **性质**：只读调研；未修改任何技能、脚本或代码
- **来源计数**：**26 个去重 URL**。全部通过 `web_fetch` 直接抓取，主页面或核验页面返回 HTTP 200；正文中 `S01–S26` 对应下方同编号来源。

> **检索说明**：本次 `web_search` 端点返回 HTTP 401，因此改用 `web_fetch` 直连 GitHub 官方仓库/README/LICENSE、arXiv 摘要与全文页、FFmpeg/PaddleOCR/Gemini/OpenAI 官方文档，并用 arXiv 站内搜索核对了 `SCDetector`、`Frame-Voyager`、`Video-RAG` 等条目。未把 404、限流页或无法核验的仓库计入来源；许可证一栏只写页面明确可见的信息，无法确认的代码/数据许可写 `unknown`。

---

## 0. 先说结论

1. **对“看视频”最有价值的不是继续提高场景切分精度，而是把“时间定位、屏幕文字、音频/口播、视觉语义”做成可回查的证据层。** 只做镜头切分，无法回答“第 73 秒屏幕上价格从多少变成多少”；只做整段视频摘要，又无法定位到可验证的秒数。
2. **“原生视频输入”不是魔法。** 截至本次抓取，Gemini 默认仍按 1 fps 取帧，OpenAI 的 `video_read` 也由模型按时间区间、帧率、分辨率请求帧和音频。真正应设计的是 **按问题取证据的 agentic retrieval**，而不是执着于 native video 或 frames 的二元选择（S22、S23）。
3. **对屏幕/UI 内容，必须加一条与视觉相似度独立的 OCR 变化通道。** 页面布局不变、只改一行数字时，pHash 往往认为“几乎一样”；镜头检测也不会触发。这是本任务最容易被漏掉、也最影响结论正确性的变量。
4. **首版工程组合**：FFmpeg `scdet`/PySceneDetect 做粗切 → 质量门 → 原始分辨率 OCR（RapidOCR 默认、PaddleOCR 中文/复杂场景主线）→ 必要时 OmniParser 解析 UI → VLM 只做语义理解和疑难仲裁 → 把结果切段索引，再由查询驱动的 agent 精读。
5. **许可证要按“代码 / 权重 / 数据集”拆开看。** 例如 Surya 代码 Apache-2.0，但权重是 Modified OpenRAIL-M；TimeChat 代码 BSD-3-Clause，README 却把服务限定为非商业研究预览；OmniParser 旧图标检测权重仍可能是 AGPL。不能只看仓库首页徽章。

### 术语校正：`SCDetector`

本次在 arXiv 全站检索 `"SCDetector"` 只得到 1 条结果，它是代码克隆检测论文中的对比系统，不是视频镜头检测器：[arxiv search](https://arxiv.org/search/?query=%22SCDetector%22&searchtype=all)。截至本次可访问检索，**未找到可信的视频场景检测项目名为 SCDetector**。

因此本报告不把 SCDetector 当视频方案；更可能是把 FFmpeg 的 `scdet` 滤镜名与 GitHub 上的代码克隆工具 `SCDetector` 混淆。后文的 FFmpeg 方案覆盖 `scdet`（S05）与 `select` 的 `scene` 表达式（S07）。

---

## 1. 来源清单（S01–S26）

### S01 · PySceneDetect（官方仓库）

- **主 URL**：https://github.com/Breakthrough/PySceneDetect
- **许可证**：BSD-3-Clause（README 与 LICENSE）。
- **可借鉴的具体机制**：`detect(video, ContentDetector())` 直接返回每段的起止 timecode；`ContentDetector(threshold=27.0)` 为 README 示例默认值；`AdaptiveDetector` 是两遍检测，专门改善快速摇镜造成的误切；`ThresholdDetector` 面向淡入淡出；`split-video` 可按场景切分，`save-images` 可在每段存代表帧。可把 `scene_list` 的起止时间直接写入片段表。
- **对本技能有用**：**场景 / 取帧 / 片段选择**。
- **局限/坑**：检测的是剪辑切点，不是“有信息量的镜头”；阈值 27 不是跨素材常数；切分依赖 ffmpeg/mkvmerge；快摇、闪光、转场会误切。不要把 python API 默认值直接当 CLI 默认值（见 S02）。

### S02 · PySceneDetect Detectors 文档（API 与默认参数）

- **主 URL**：https://www.scenedetect.com/docs/latest/api/detectors.html
- **许可证**：BSD-3-Clause（同项目；页面未另列文档许可）。
- **可借鉴的具体机制**：`ContentDetector` 默认 `threshold=27.0`、`min_scene_len` Python 为 15 帧而 CLI 为 0.6s，权重默认是 hue/sat/lum 各 1.0、edges 0；`AdaptiveDetector` 默认 `adaptive_threshold=3.0`、`min_content_val=15.0`、`window_width=2`；`HashDetector` 用 DCT+中值二值化的 pHash，阈值 0.35、size 8、lowpass 2，阈值是归一化 Hamming 距离，不是 64 位 raw bits；`HistogramDetector` 默认 Y 通道、128 bins、阈值 0.2。
- **对本技能有用**：**场景 / 阈值设计 / 抽帧**。
- **局限/坑**：所有默认值都是启发式，文档也未承诺跨域最优；`min_scene_len` 的 CLI/Python 差异是实际实现坑；哈希检测对颜色/构图变化不敏感，不等于内容理解。

### S03 · TransNetV2（官方仓库 + 论文指针）

- **主 URL**：https://github.com/soCzech/TransNetV2
- **许可证**：MIT（LICENSE，Copyright 2020 Tomáš Souček）。
- **可借鉴的具体机制**：深度镜头边界网络，直接对视频做时序判别；README 的复测结果：ClipShots F1 77.9、BBC Planet Earth 96.2、RAI 93.9；已提供 TensorFlow 与 PyTorch 推理目录，可跳过训练直接用 checkpoint。对需要高召回硬切/渐变的纪录片素材，比纯像素阈值更稳。
- **对本技能有用**：**场景 / 抽帧**。
- **局限/坑**：F1 在 ClipShots 这种难集上只有 77.9，不能假设“深度模型=完美”；镜头边界不等于 UI 状态切换；推理比 OpenCV 像素检测重；需要单独校验权重来源和部署许可。适合作为可选精修器，不适合每帧在线跑。

### S04 · FFmpeg Filters 官方文档

- **主 URL**：https://ffmpeg.org/ffmpeg-filters.html
- **许可证**：FFmpeg 核心为 LGPL-2.1-or-later；具体构建可因启用外部库变为 GPL。文档没有单列开源许可（unknown）。
- **可借鉴的具体机制**：`select` 可按帧号、时间戳、题头类型、`scene` 变量做表达式选帧；`scdet` 输出场景分数；`metadata=print` 可将滤镜元数据写入文件，供后续读取。它是“零额外依赖”的粗筛底座，适合先做秒级候选，再用 OCR/VLM 精读。
- **对本技能有用**：**抽帧 / 场景 / 低成本预扫**。
- **局限/坑**：这些分数是像素/统计信号，不是语义镜头；表达式语法和转义容易写错；整段解码成本不低；不要为追求准确率把滤镜参数在一次运行中固定死。

### S05 · FFmpeg `vf_scdet.c` 源码

- **主 URL**：https://github.com/FFmpeg/FFmpeg/blob/master/libavfilter/vf_scdet.c
- **许可证**：LGPL-2.1-or-later（源码头）。
- **可借鉴的具体机制**：`threshold` 默认 10（范围 0–100）；对每帧算 SAD 归一化得到 `mafd`，场景分数为 `min(mafd, |mafd - prev_mafd|)`，并裁剪到 0–100；输出元数据 `lavfi.scd.mafd`、`lavfi.scd.score`、`lavfi.scd.time`；`sc_pass=1` 只保留触发帧。
- **对本技能有用**：**场景 / 抽帧**。
- **局限/坑**：全局亮度/像素差会让闪光、整屏切换、强运动都高分；分数高不代表语义重要；对分辨率敏感；默认阈值 10 不是通用最优；不能替代 OCR 或视觉理解。

### S06 · FFmpeg `vf_blurdetect.c` 源码

- **主 URL**：https://github.com/FFmpeg/FFmpeg/blob/master/libavfilter/vf_blurdetect.c
- **许可证**：LGPL-2.1-or-later（源码头）。
- **可借鉴的具体机制**：无参考模糊度量，基于边缘宽度；流程是高斯降噪 → Sobel 梯度 → 非极大值抑制 → 双阈值 → 按块求边缘宽度 → 排序后取最清晰的 80% 块（`block_pct=80`）求均值；默认 `low=15/255`、`high=30/255`、`radius=50`；输出 `lavfi.blur`。这是比裸 Laplacian 方差更靠谱的工程指标。
- **对本技能有用**：**质量（模糊）/ 关键帧筛选**。
- **局限/坑**：只取最清晰 80% 块，背景很锐、主体运动模糊时可能漏报；纯色 UI 无边缘会失效；不测曝光、不测遮挡；模糊分数需按素材/分辨率归一化。

### S07 · FFmpeg `f_select.c` 源码（`select` 与场景变量）

- **主 URL**：https://github.com/FFmpeg/FFmpeg/blob/master/libavfilter/f_select.c
- **许可证**：LGPL-2.1-or-later（源码头）。
- **可借鉴的具体机制**：`scene` 变量仅在表达式用到时启用场景检测；`get_scene_score()` 同样基于前一帧的 MAFD 与差值，归一化到 0–1，并写入 `lavfi.scene_score` 元数据；可用 `select='gt(scene,T)'` 选帧；选中帧后保留原始 PTS，可直接记录时间。与 `scdet` 共享同一类像素信号。
- **对本技能有用**：**抽帧 / 场景**。
- **局限/坑**：0–1 分数不是概率；阈值 T 必须按素材校准；与 `scdet` 阈值不同尺度，不能混用；同样会被闪光和快速运动误触发；不是语义“高光”检测。

### S08 · Katna（关键帧抽取与质量排序）

- **主 URL**：https://github.com/keplerlab/katna
- **许可证**：MIT（`LICENSE.txt`）。
- **可借鉴的具体机制**：README 明确列出 5 个选帧准则：① 用 LUV 空间绝对差过滤“与上一帧足够不同”的帧；② 亮度分数过滤；③ 熵/对比度过滤；④ 用图像直方图做 K-Means 聚类；⑤ 每个簇内用 Laplacian 方差选最清晰帧。它不是单纯“场景起点抽帧”，而是 **差异 → 质量 → 聚类 → 清晰度** 的多级漏斗。
- **对本技能有用**：**质量 / 抽帧 / 去冗余**。
- **局限/坑**：启发式组合，没有保证跨域阈值；亮度过滤可能误杀暗调纪录片；Laplacian 方差对噪声、压缩和纯色 UI 不可靠；K-Means 仍可能漏掉短暂但关键的事件；仓库较老，需先做本机回归测试。

### S09 · imagededup（感知哈希/近重复检测）

- **主 URL**：https://github.com/idealo/imagededup
- **许可证**：Apache-2.0（README/LICENSE）。
- **可借鉴的具体机制**：同时提供 pHash、dHash、wHash、aHash 和 CNN 方法；API 可直接 `encode_images` + `find_duplicates`，输出重复映射，适合镜头内去重、海报/屏幕静态段压缩。README 的实践结论：CNN 对带变换的近重复最好，dHash 对“精确或近精确重复”最快；另提供评价框架，可用自有标注测 precision/recall。
- **对本技能有用**：**质量（去重）/ 片段去冗余**。
- **局限/坑**：README 明确提醒 benchmarks 只对 v0.2.2 前有效，后续版本算法变化大；pHash 对“布局相同、文字改一行”的 UI 帧天然不敏感；CNN 更慢且要模型；不应跨镜头直接删除，应加时间窗口、同场景约束和 OCR 差异检查。

### S10 · PaddleOCR（官方仓库）

- **主 URL**：https://github.com/PaddlePaddle/PaddleOCR
- **许可证**：Apache-2.0（README/LICENSE；GitHub API 元数据也显示 Apache-2.0）。
- **可借鉴的具体机制**：PP-OCR 系列是检测+识别的流水线；2025-10-16 条目显示 PP-OCRv5 多语言识别支持 109 种语言，识别模型约 2M 参数；仓库当前（2026-12）已推进到 PP-OCRv6，README 宣称相较 PP-OCRv5 检测 +4.6%、识别 +5.1%、CPU 端到端约 5.2× 加速。除 OCR 外还提供 PP-StructureV3、PP-ChatOCRv4 与 PaddleOCR-VL，可按“只要字”与“要版面/字段”分层使用。
- **对本技能有用**：**OCR / 屏幕文字 / 文档与 UI 结构化**。
- **局限/坑**：版本迭代很快，必须锁版本与模型快照；安装栈比 ONNX 方案重；通用场景 OCR 对低对比、艺术字、强反光/压缩仍会错；VLM 式解析（PaddleOCR-VL）比轻量识别重，不要默认全量上；许可证清楚但模型/训练数据仍需按发布页确认。

### S11 · PaddleOCR PP-OCRv5 官方说明

- **主 URL**：https://www.paddleocr.ai/latest/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5.html
- **许可证**：Apache-2.0（项目；文档未单列）。
- **可借鉴的具体机制**：PP-OCRv5 面向简体中文、拼音、繁体中文、英文、日文五类文本；官方页面给出复杂评测集结果：`PP-OCRv5_server_det` 平均检测 0.827 vs v4 0.662；`server_rec` 加权平均 0.8401 vs 0.5735；`mobile_rec` 0.8015 vs 0.5301；并称内部复杂场景端到端比 PP-OCRv4 提升 13 个百分点。对中文口播截图/字幕/课程录屏，PP-OCRv5 server 应作为精度基线。
- **对本技能有用**：**OCR / 模型选型**。
- **局限/坑**：这些是官方内部评测，不是你的屏幕录制分布；检测指标与识别指标不可直接相加；server 模型更重，移动端更适合持续抽帧；数值可能随版本/硬件/配置变化，落地前要用自有样本复测 CER/召回。

### S12 · RapidOCR（ONNX 推理生态）

- **主 URL**：https://github.com/RapidAI/RapidOCR
- **许可证**：Apache-2.0（源码与工程组件；依赖的 PaddleOCR 模型权重也标注为 Apache-2.0）。
- **可借鉴的具体机制**：把 PaddleOCR 模型转换为 ONNX，基于 ONNX Runtime 做跨平台离线推理，也支持 OpenVINO、MNN、TensorRT、PaddlePaddle、PyTorch 等后端；Python/C++/Java/C# 多语言；`pip install rapidocr onnxruntime` 即可在 CPU 跑。对批处理视频抽帧，**默认用 RapidOCR 做大批量首轮 OCR，再对低置信/复杂页回退 PaddleOCR**，可显著降低“每帧都启动 Paddle”的部署成本。
- **对本技能有用**：**OCR / 边缘与离线批处理**。
- **局限/坑**：默认中英文，其他语言需换模型；模型是上游转换产物，精度受转换版本影响；没有 Surya 的版面/阅读顺序能力；高精度场景（手写、竖排、稀有字）可能不如 PaddleOCR server；版本/模型清单必须固定并测试。

### S13 · Surya OCR（文档 OCR + 版面）

- **主 URL**：https://github.com/datalab-to/surya
- **许可证**：**代码 Apache-2.0；权重 Modified OpenRAIL-M**。README 写明权重对研究、个人、融资/收入低于 500 万美元的初创公司免费，但不能用于与 Datalab API 竞争；超过范围需商业授权。**不能只写“Apache-2.0”**。
- **可借鉴的具体机制**：Surya 2.5 为约 689M 参数的 VLM，单次调用可返回 OCR、版面、阅读顺序和表格；`surya_ocr` 输出按阅读顺序的 blocks（label/bbox/polygon/confidence）；支持全页 OCR 与先版面后逐块 OCR。README 报告 OmniParseBench 85.9、olmOCR-bench 83.7、H100 上 192 DPI 约 4.5 页/秒。适合“课程投屏/文档/UI 软件界面”这类版面密集、需要阅读顺序的场景。
- **对本技能有用**：**OCR / UI 文档理解 / 版面结构化**。
- **局限/坑**：README 明确说目标是文档，不保证照片/自然场景；需要 vLLM 或 llama.cpp 后端，部署重；低 DPI/小字建议 192–300 DPI；**模型许可**是硬约束，商业产品要先过法务；对纯视频帧的 ROI OCR 性价比通常不如 RapidOCR/PaddleOCR。

### S14 · VideoAgent（LLM 作为长视频 agent）

- **主 URL**：https://arxiv.org/abs/2403.10517
- **许可证**：论文页标 arXiv 非独占分发许可；**代码许可 unknown（本次未核验到）**。
- **可借鉴的具体机制**：LLM 作为中心 agent，反复“规划 → 调视觉工具取信息 → 更新记忆/证据 → 再规划”，而不是把长视频一次性塞进上下文；VLMs 是工具。EgoSchema 零样本 54.1、NExT-QA 71.3，平均只使用 8.4 / 8.2 帧。对本技能的关键启发：**先定位问题需要什么，再取少数帧**；一个查询的合理预算可能是十几帧，而不是固定 64 帧。
- **对本技能有用**：**片段选择 / 视觉理解 / 查询规划**。
- **局限/坑**：多轮工具调用带来延迟和费用；错误会累积；没有覆盖全部视频的保证；54.1/71.3 是特定 benchmark；代码许可未确认；不适合要求“完整转录/全量 OCR”的模式。

### S15 · Video-RAG（免训练的视觉对齐检索增强）

- **主 URL**：https://arxiv.org/abs/2411.13093
- **许可证**：论文 CC BY 4.0；**代码许可 unknown**。
- **可借鉴的具体机制**：用开源工具从原视频抽出音频、OCR、目标检测等“视觉对齐辅助文本”，和视频帧、问题一起放入 LVLM，做**单轮检索增强**、无需训练；作者报告在 Video-MME、MLVU、LongVideoBench 上一致提升，并称 72B 模型使用该方法后优于当时的 Gemini-1.5-Pro/GPT-4o。对本技能：同样值得把 ASR、OCR、UI 元素/图标描述作为独立文本通道，与视觉帧拼接，而不是只给 VLM 一串图片。
- **对本技能有用**：**视觉理解 / 片段选择 / 多通道证据**。
- **局限/坑**：辅助文本质量取决于 ASR/OCR/检测器，错误会直接注入；增加输入 token；单轮检索没有多步回溯；2024–25 的模型对比不能外推到 2026 的新模型；“优于某商用模型”是作者自评，需自行复现。

### S16 · 视频帧采样对多模态 RAG 检索的实证比较（2024，Microsoft）

- **主 URL**：https://arxiv.org/abs/2408.03340
- **许可证**：CC BY 4.0。
- **可借鉴的具体机制**：在 MSR-VTT 的 1K 视频上，以 1 fps 为 master frame set，比较均匀间隔（S=1/2/3/5）、4×4 分区的像素似然比、直方图差、SSIM、ResNet/CLIP 余弦相似度、AutoShot 等；并测试按视频内中位数/均值动态算阈值。核心结论：**多种采样方法的 text-to-video / text-to-frame recall@k 可以“接近或超过存每一帧”，同时减少帧量、存储和计算**；动态阈值是可行方向。对本技能：不必默认每帧都入库，关键是选对采样策略并对检索 recall 做验证。
- **对本技能有用**：**近似抽帧 / 片段选择 / RAG 索引**。
- **局限/坑**：MSR-VTT 是 320×240 的短视频，不覆盖长纪录片和 UI 录屏；评测是**检索召回**不是问答正确率；frame-level 标注由 GPT-4o 生成，只人工核验部分视频；1 fps 上限本身会漏掉亚秒事件；结果不直接证明“少帧总能赢”。

### S17 · Frame-Voyager（按问题选帧的 ICLR 2025 方案）

- **主 URL**：https://arxiv.org/abs/2410.03226
- **许可证**：论文 CC BY 4.0；**代码许可 unknown（本次未核验到）**。
- **可借鉴的具体机制**：不让固定采样或文本检索决定帧，而是学习一个 **query-conditioned frame selector**：对给定文本问题，从 M 帧中选 T 帧组合，使 Video-LLM 的预测损失最低；训练数据来自“遍历 T 帧组合 → 用 Video-LLM 按 loss 排序”的自动标注管线；可插到两个不同 Video-LLM 上，在四个 VideoQA benchmark 上均提升。对本技能的启发：如果有自有 QA 数据，可用“小模型检索 + VLM loss/答案质量”蒸馏一个轻量选帧器；在冷启动阶段可先用 CLIP/OCR 相似度近似，不必一开始就训练。
- **对本技能有用**：**片段选择 / 查询自适应采样**。
- **局限/坑**：组合遍历与标注昂贵；selector 与训练时的模型/数据分布耦合；拍脑袋上“学习选帧”会增加训练与部署复杂度；不解决长时 OCR 结构化，只优化下游 QA 的少量帧；代码许可需另行确认。

### S18 · Video-LLaVA（统一图像/视频表示）

- **主 URL**：https://github.com/PKU-YuanGroup/Video-LLaVA
- **许可证**：仓库主体 Apache-2.0，但 README 明确服务为 research preview、**仅限非商业使用**，并受 LLaMA、LLaVA 数据/模型原始许可约束；代码与 checkpoint 不能简单等同为 Apache-2.0。论文为 arXiv 2311.10122。
- **可借鉴的具体机制**：通过 `LanguageBind` 在对齐后再投影，让同一个 LLM 处理图像和视频；Hugging Face/CLI 示例从视频中**均匀取 8 帧**，可把 `LanguageBind/Video-LLaVA-7B-hf` 当快速基线。对本技能：适合作为“最小可用视频描述器”，但要明确其 8 帧设定只是基线，不是充分采样。
- **对本技能有用**：**视觉理解 / 查询摘要**。
- **局限/坑**：8 帧固定采样会漏掉短 UI 文案、瞬时弹窗和精细时间事件；模型来自 2023–24，已被更强方案超越；研究预览/非商业限制；无时间戳 grounding 训练接口；需要 GPU 环境。

### S19 · LLaVA-NeXT / LLaVA-Video

- **主 URL**：https://github.com/LLaVA-VL/LLaVA-NeXT
- **许可证**：**代码 Apache-2.0**（LICENSE）；checkpoint、数据集受原模型/数据许可约束，需逐个看 model card。
- **可借鉴的具体机制**：2024 年 10 月升级为 LLaVA-Video；README 列出 LLaVA-Video-178K 数据集：178,510 条 caption、960,792 条开放问答、196,198 条多选题，并发布 7B/72B 模型，报告在 Video-MME、LongVideoBench、Dream-1K 等有竞争力；通过 `FRAMES_PER_VIDEO` 参数控制帧数。这些“视频指令数据 + 多帧输入”的做法，比只做 caption 更接近我们的取证任务。
- **对本技能有用**：**视觉理解 / 视频指令微调参考**。
- **局限/坑**：训练管线已被官方标记为 legacy，建议迁移到 `lmms-engine`；模型是 2024 代，不是 2026 默认最优；checkpoint 许可不一致；输入帧数仍是外部超参，不能解决我们自己的时间定位和 OCR 需求；大模型推理成本高。

### S20 · Qwen2.5-VL 技术报告

- **主 URL**：https://arxiv.org/abs/2502.13923
- **许可证**：Apache-2.0（QwenLM/Qwen2.5-VL 仓库 LICENSE）。
- **可借鉴的具体机制**：动态分辨率处理、**absolute time encoding**、小时级视频与秒级事件定位；文本中明确说可原生感知时空尺度，不依赖传统归一化；提供 3B/7B/72B；除视频/文档外还支持电脑和手机操作（GUI agent）。对本技能：如果只需要一个开箱即用的“看画面 + 粗时间定位”模型，Qwen2.5-VL-7B 是比旧 Video-LLaVA 更实用的基线；其“绝对时间编码”要求我们在输入时保留秒级时间戳。
- **对本技能有用**：**视觉理解 / 时间戳 grounding / OCR（辅助）**。
- **局限/坑**：72B 资源开销高；原生“秒级定位”是模型能力宣称，仍需用抽帧回查；动态分辨率再强也会被整帧缩放损失小字；OCR 不可替代专用 OCR；模型权重/服务许可以仓库与 model card 为准。

### S21 · Qwen3-VL 官方仓库（含 paper 链接）

- **主 URL**：https://github.com/QwenLM/Qwen3-VL
- **许可证**：Apache-2.0（LICENSE）。
- **可借鉴的具体机制**：官方 README 宣称原生 256K 上下文、可扩到 1M，支持小时级视频“full recall”与秒级索引；架构含 **Interleaved-MRoPE** 与 **Text–Timestamp Alignment**，明确针对视频时间建模；视频可通过 `fps` 或 `num_frames` 采样，**默认 fps=2**，示例 `num_frames=128` 可覆盖 fps；视频 processor 的 `size.longest_edge` 是**所有帧的总像素预算**，建议 `total_pixels` 低于 `24576*32*32`，单段视频视觉 token 可用 256–16384 预算；支持视频 OCR、视频 grounding、GUI agent。
- **对本技能有用**：**视觉理解 / 视频 OCR / 时间戳 / 自适应分辨率**。
- **局限/坑**：默认 2 fps 对快速变化的 UI 仍可能漏帧；总像素预算意味着“帧多就每帧小”，屏幕小字要单独全分辨率 OCR；官方“小时级 full recall”不等同于全量精确转录；大模型部署成本高；使用 vLLM 等推理框架时要注意 `fps`/`do_sample_frames` 的兼容性说明。

### S22 · Gemini 官方 Video Understanding 文档（Gemini platform / Vertex）

- **主 URL**：https://docs.cloud.google.com/gemini/platform/models/capabilities/video-understanding.md
- **许可证**：专有 Google Cloud 服务与文档，未见开源许可。
- **可借鉴的具体机制**：截至本次抓取，**默认视频采样 1 fps，音频 1 Kbps 单声道，每秒插入时间戳**；可在片段处理中给 `start_offset`/`end_offset`/`fps`，并只取 `frames`、`transcript` 等 content layer；超过 1 fps 时，时间戳需用 `MM:SS.sss`（≤1 fps 用 `MM:SS`）；官方推荐单视频在前、文本在后。**static 与 agentic 两种视频处理**：agentic 动态导航、 reportedly 比 static 更少 token 且可提升质量，适合长视频定位；static 适合短片段、要求均匀全量帧分析。部分当前模型上限约 45 分钟含音频 / 1 小时无音频。
- **对本技能有用**：**视觉理解 / 自适应片段读取 / 时间戳协议**。
- **局限/坑**：默认 1 fps 可能漏掉弹窗和瞬时转场；agentic 多轮调用需要正确传递上下文；并非所有模型都支持 agentic；`video_metadata.content_layers` 不能与 agentic 混用；时长、分辨率、token 与费用随模型变化；专有服务，不适合离线/私有部署；“更少 token”也不保证每个问题都更准。

### S23 · OpenAI 官方 Video Understanding 文档

- **主 URL**：https://developers.openai.com/api/docs/guides/tools-video-understanding.md
- **许可证**：专有 OpenAI API/文档，未见开源许可。
- **可借鉴的具体机制**：截至本次抓取，模型通过原生 `video_read` 工具**按需检查视频不同部分**；可将视频传给 Files API，或使用 stateless 的 client-side 模式由本地应用返回帧/音频。模型先生成读取请求，包含起止秒、`fps`、尺寸、modalities（frames/audio）；示例中对 12:29–12:31 以 2 fps 读 4 帧。客户端返回的帧必须带严格递增的 `timestamp_seconds`；音频返回 `start_seconds`。结果要按 `call_id` 匹配，并检查 `video_read_call_output` 的覆盖情况；缺失/诊断字符串应视为覆盖 unknown。费用按模型实际处理的帧+音频计，而不是按原始视频时长。
- **对本技能有用**：**视觉理解 / 时间戳 / 源视频回放**。
- **局限/坑**：文档写明截至抓取仅 GPT-6.3 Astra 支持；hosted 模式要把视频上传，client-side 要实现帧抽取与音频切片；模型可能只返回音频或只返回帧；需要防范路径/解码信息泄露；必须校验 coverage；无法让模型看到未请求的细节；不能假设“原生视频”会逐帧看完全片。

### S24 · TimeChat（时间敏感长视频模型）

- **主 URL**：https://arxiv.org/abs/2312.02051
- **许可证**：**代码 BSD-3-Clause（GitHub LICENSE）**，但 README 的 Term of Use 写明是 research preview、仅非商业使用；checkpoint 还依赖 LLaMA-2/Video-LLaMA 等第三方条款，不能只按 BSD 使用。
- **可借鉴的具体机制**：两个核心组件——**timestamp-aware frame encoder**（把视觉内容与每帧时间绑定）和 **sliding video Q-Former**（按视频时长产生可变长度 token 序列）；TimeIT 数据集含 6 类任务、125K 指令；论文报告在 Charades-STA 上 R@1（IoU=0.5）比当时的 SOTA 视频大模型高 27.5，QVHighlights HIT@1 高 5.8，YouCook2 CIDEr 高 2.8。对本技能：设计索引时应把“时间戳”编码进帧表示/输入，而不是出现在回答文本里才补时间。
- **对本技能有用**：**时间戳 grounding / 片段选择 / 时序定位**。
- **局限/坑**：2024 年的 7B 模型，非 2026 首选；代码许可与使用条款冲突需按更严格者；GPU 需求高；OCR 和 UI 理解不是强项；适合作为 grounding 架构参考，不建议直接接入生产。

### S25 · OmniParser（UI 截图的纯视觉解析）

- **主 URL**：https://github.com/microsoft/OmniParser
- **许可证**：代码仓库 MIT；`icon_detect_v3` 与 caption 模型 MIT；**更早的 Ultralytics 图标检测权重保留 AGPL**（README “Model Weights License” 明确区分），不要混用旧权重。
- **可借鉴的具体机制**：把 UI 截图解析成结构化、可理解元素：YOLO 检测图标/可交互区域、caption 模型描述图标功能、结合 OCR 文本，输出元素框、功能描述和可交互性；README 宣称 V2 在 ScreenSpot-Pro 上 39.5%；提供 OmniTool，可将结构化结果交给视觉模型执行电脑任务。对本技能：屏幕录制不是“普通视频”，应先按时间抽稳定帧，再对 UI 截图做元素解析，记录“元素坐标 + 文本 + 功能 + 是否可交互”。
- **对本技能有用**：**UI 屏幕理解 / OCR 补充 / 证据定位**。
- **局限/坑**：39.5% 的 grounding 成绩并不高，不能当可靠自动点击器；只看单张截图，不理解动作前后因果；小图标/低对比/缩放/滚动会错；旧检测权重 AGPL；UI 截图解析不能替代 OCR 的全量文字；需要 GPU/权重管理。

### S26 · Video-MME（全模态长视频评测）

- **主 URL**：https://arxiv.org/abs/2405.21075
- **许可证**：论文页为 arXiv 默认分发许可；**数据集许可本次未核验（unknown）**。
- **可借鉴的具体机制**：900 个视频、总时长 254 小时、6 个主视觉域/30 个子领域、2,700 道人工标注 QA；视频长度 11 秒到 1 小时；同时包含帧、字幕、音频三种输入模态；评测了 GPT-4 系列、Gemini 1.5 Pro、InternVL-Chat-V1.5、LLaVA-NeXT-Video 等。结论是模型在更长序列和多模态数据上仍明显不足；对本技能：不要把“某模型某榜单第一”直接外推为“能看长课程/看 UI 录屏”；测试集必须含长、短、音频、字幕、屏幕文字。
- **对本技能有用**：**评测设计 / 片段选择 / 视觉理解选型**。
- **局限/坑**：主要是选择题 QA，不等于时间定位或 OCR 准确率；不专测屏幕/UI；2024 年发布，存在数据污染与模型迭代导致分数过时；不能替代自有领域的评测集。

---

## 2. 关键机制提炼：哪些可以真正落地

### 2.1 镜头/场景检测：做“候选段”，不要做“理解”

- **最快路径**：FFmpeg `scdet`（S05）或 `select` 的 `scene`（S07）；都在像素域，成本低、可离线。`scdet` 的分数由 MAFD 与其变化量构成，因此对“画面突然变化”敏感，对“叙事段落”无感。
- **更稳的参数化路径**：PySceneDetect `ContentDetector`（S01–S02）；镜头运动多时换 `AdaptiveDetector`，不要全局固定 27。
- **高难度素材**：TransNetV2（S03）补召回；不要用深度学习模型包办 UI 状态切换。
- **硬切之外**：`ThresholdDetector` 面向淡入淡出；UI 录屏真正的“事件”可能是页面内弹窗/文字替换，不会触发镜头切点，必须靠 OCR diff 与 VLM。

**可以直接写的工程默认**：

| 层 | 起点 | 何时升级 |
|---|---|---|
| 粗切 | FFmpeg `scdet` 默认 `threshold=10` | 素材域变化大时，在 30–60s 样本上画 score 分布再定阈值 |
| 场景 | PySceneDetect `ContentDetector(threshold=27, min_scene_len=0.6s)`；快摇多 → `AdaptiveDetector(adaptive_threshold=3.0)` | 需要高召回硬切才加 TransNetV2 |
| 采样 | 全局 1 fps 基线；热点段 2–4 fps | 出现“文字闪变/短 UI 操作”时按 OCR 变化密度提升 |

注意：以上默认值是开源项目的默认值或官方文档值，**不是本技能已验证过的业务阈值**；上线前要在自有素材上画 Precision/Recall 曲线。

### 2.2 关键帧质量：拆成“可用性”与“代表性”两个问题

- **可用性（能不能读）**：
  - 模糊：FFmpeg `blurdetect` 的 `lavfi.blur`（S06）比 Laplacian 方差稳健；用同一场景/同一分辨率的相对分位数，不做跨素材全局阈值。
  - 曝光：`signalstats` 的 `YAVG`、`YLOW`、`YHIGH`，或 `blackframe` 的 `pblack`；检查平均亮度与两端截断比例，而不是只看均值。
  - 过于死寂：`freezedetect` 只适合“完全静止”的提示，不应作为删帧规则（静态 PPT 也完全静止，但可能是关键帧）。
  - 工程起点（**建议值，需标定**）：`YAVG` 过低/过高拒收、`YMIN/YMAX` 截断比例异常拒收、`lavfi.blur` 位于同段后 20% 时进入备选而不是直接永久删除；对暗调纪录片保留人工回看通道。
- **代表性（值不值得留）**：Katna 的 5 步思路（S08）可借：差异、亮度、熵/对比度、聚类、簇内清晰度。但不要照抄它的固定阈值；对屏幕内容还要加 OCR 信息量（新增/变化的文本行数），对纪录片要保留审美性的暗部/失焦镜头。

**关键校正**：不要把“最清晰帧”当“最佳帧”。一个清晰但无字幕/无信息量的空镜，可能是最差的证据帧；反过来，略糊但包含唯一价格数字的帧，必须保留并记录质量为低置信。

### 2.3 OCR：首轮用全文，疑难才用 VLM

建议的 **路由**：

1. **默认分辨率全量**：对候选帧在原始分辨率做 OCR；不要先用 VLM 的 448px/缩略图读文字。屏幕文字小，先缩图再识别会系统性丢字。
2. **ROI 优先**：字幕条、KPI 卡片、价格、URL、弹窗、表格等 ROI 单独裁切；UI 页面可先做布局/元素检测，再对文本区域 OCR（S13、S25）。
3. **模型顺序**：
   - 中文/多语言、精度优先：PaddleOCR PP-OCRv5（S10–S11）。
   - CPU/离线/大批量、首轮：RapidOCR（S12）。
   - 文档/投屏/软件界面强依赖阅读顺序：Surya（S13），先过权重许可。
   - VLM OCR（Qwen2.5-VL/Qwen3-VL，S20–S21）：仅用于 OCR 低置信、复杂排版/图形化文本、交叉校验；不能把 VLM 的“背诵式读取”当原始 OCR 证据。
4. **统一输出**：每行至少 `frame_pts, bbox, text, confidence, engine, version`；同一行跨帧用 OCR 文本相似度 + 时间连续性合并，而不是逐帧独立记录。
5. **硬规则**：**“没识别到” ≠ “画面没有”。** 低置信、ROI 内零文本、VLM 与 OCR 不一致，都应进入人工复核/二次采样，而不是静默丢弃。

### 2.4 UI 屏幕理解：把“画面”变成“状态迁移”

- 对录屏，抽帧时优先找**稳定 UI 状态**：动作前、动作后、弹窗出现时、加载完成时、滚动停止时；对连续动画段，不只是取最清晰帧，而要取“状态变化端点”。
- 用 OmniParser（S25）得到元素框、文本、图标功能、可交互性；对于 UI grounding，这些坐标应保存为归一化坐标并附原图尺寸，否则后续复现会偏移。
- 将每个事件建模为 `(t_before, action, t_after, before_state, after_state)`；单帧只能证明“截图内容”，不能证明“点击动作”“因果顺序”。“纪录片/教程类”还需把口播时间与屏幕动作对齐（ASR + OCR + 帧），因为画面上的高光可能比解说词晚几秒。

### 2.5 自适应采样：全局均匀 + 局部加密 + 查询驱动

综合 S14、S16、S17、S21、S22、S23：

- **离线第一层**：1 fps 粗索引（Gemini 默认阈值也说明它是个现实基线），每帧只存轻量特征和 OCR/ASR 文本；不把每一帧都高分辨率入库。
- **第二层（信息密度）**：对 OCR 变化、场景分数高、口语关键词命中、UI 状态变化的窗口，加密到 2–4 fps；静态讲授画面保持 1 fps 或更低，避免浪费。
- **第三层（查询驱动）**：给定问题，先检索相关段（文本、OCR、字幕、视觉特征），再对该段用 VLM 精读；如果证据不足，回溯相邻段/扩大时间窗。VideoAgent 只用平均约 8 帧给了一个“预算上限”参照；Frame-Voyager 说明“按问题选帧”是研究方向，但不必首版就上训练。
- **不要在整段视频上“均匀铺 64 帧然后一次提问”**：这是把“覆盖”误当“理解”。应把帧预算集中到证据密度高的位置，并用时间戳回查。

### 2.6 Native video vs frames：官方实现告诉我们的结论

- **Gemini**（S22）：默认 1 fps、每秒时间戳；agentic 模式动态导航，官方称相较 static 使用更少 token、可提升质量；static 适合短片段与要求均匀覆盖的任务。本质仍是模型决定看哪些秒/帧。
- **OpenAI**（S23）：`video_read` 是由模型提出“读 12:29–12:31、2 fps、哪些模态”的工具调用，随后由服务端或客户端返回帧/音频；模型不是一次“看完整个文件”。
- **Qwen**（S20–S21）：原生长上下文 + 绝对时间/时间戳对齐，仍通过 `fps`、`num_frames` 与总像素预算做采样。
- **启示**：没有免费的“原生视觉”。合理的混合是：**用 native API 做首次语义定位/复杂推理；用本地高分辨率帧+OCR 做精确证据；用时间戳闭环校验；二者共享同一份索引与评测集。** 只比较“native vs frames”而不控制分辨率、帧率和任务类型，结论会失真。

---

## 3. 可直接落地的数据协议（建议）

```json
{
  "video_id": "vid_001",
  "t_start": 72.4,
  "t_end": 75.9,
  "frame_pts": 72.833,
  "frame_index": 2185,
  "kind": "ocr|asr|scene|caption|ui",
  "model": "rapidocr-onnx@x.y",
  "text": "月费 ¥29",
  "bbox": [0.71, 0.42, 0.23, 0.08],
  "confidence": 0.91,
  "content_hash": "pHash:...",
  "source_frame_path": "frames/0002185.png",
  "verification": "read-back|none"
}
```

- `t_start/t_end` 用秒（保留毫秒），不要只存 `MM:SS`；同时存 frame PTS/序号，便于重新解码。
- `kind` 分层存储，便于检索时可加权，不要把 OCR 文本和 VLM 描述混为同一字段。
- `verification` 至少支持 `read-back`，VLM 生成时间戳后必须回读对应秒帧再确认。
- 对 UI 事件额外存 `before_state`/`after_state`/`action_window`；对 OCR 存 `engine` 与 `model version`，便于换模型后重建。
- 检索默认**段优先、帧回查**：段用于“这段在讲什么”，帧用于“具体证据在哪一秒”。

### 建议的评测集与验收指标

不用等大规模评测；先建一个 30–50 条的小型“验收集”：

- **视频类型**：口播/课程、软件录屏、纪录片/访谈、带硬字幕的视频、纯静态 PPT 视频。
- **标注**：镜头边界（容差 0.5s）、关键证据时间戳（±1s）、屏幕文本（人工转录）、3–5 个问答/事实。
- **指标**：
  - 场景：boundary F1（0.5s 容差）。
  - OCR：字符错误率 CER / 关键词召回，分别按“全帧/ROI/原始分辨率/缩略图”报告。
  - Grounding：时间戳 R@1（IoU≥0.5 或 ±1s 命中）。
  - 片段选择：证据段召回、引用精确率、无效帧比例。
  - 成本：平均帧数、VLM 调用数、时延、费用。
- **A/B 必跑**：1 fps 均匀 vs 1 fps+热点加密；只用 OCR vs OCR+VLM；native API vs 本地帧+OCR；pHash 去重 vs OCR-aware 去重。不要只报“平均分提升”，要按视频类型拆开。

---

## 4. Top 8 可直接落地的设计决定

1. **采用“粗切 → 质量门 → 多通道证据 → 段索引 → 查询精读”的两阶段流水线**，不要做单次整段摘要。依据：S01–S07、S14–S17、S22–S23 全都指向“先定位/筛选，再让模型精读”。
2. **把“关键帧”改名为“证据帧/代表帧”，按时间戳存，不按 I-frame 存。** 每个索引项至少带 `t_start/t_end/frame_pts/frame_index`；I-frame 只是编码随机访问点，不等于内容代表帧（S05、S07、S24）。
3. **默认 1 fps 建轻量全局索引，场景边界/OCR 变化/查询命中处加密到 2–4 fps。** 参照 Gemini 默认 1 fps、Qwen3-VL 默认 2 fps、VideoAgent 平均约 8 帧；变化剧烈处才提高密度。
4. **质量门用多指标而不是单一清晰度**：曝光（luma 均值与截断比例）、模糊（FFmpeg `blurdetect` `lavfi.blur`）、去重（pHASH + OCR 文本差异），拒绝转场过渡帧，保留低置信证据并标记，不做静默删除。依据：S06、S08、S09。
5. **OCR 先跑全分辨率/ROI，再考虑 VLM**：RapidOCR 负责默认批量，PaddleOCR PP-OCRv5 负责精度与中文，Surya 只在文档/软件界面且许可允许时使用；VLM OCR 只做仲裁与补齐。依据：S10–S13、S20–S21。
6. **对录屏建立 UI 事件层**：OmniParser 解析元素/可交互性，事件记录为“动作前状态 → 动作区间 → 动作后状态”，同时保留坐标与截图；不要把单帧 OCR 当成操作因果。依据：S25 以及 UI 场景的常识性缺口。
7. **检索“段优先、帧回查”，对时间戳做 grounding 闭环**：回答中的时间要由相邻帧回读验证；VLM 说 12:29–12:31，就回读该窗口的帧/OCR/音频，而不是直接引用模型输出。依据：S14、S22–S24。
8. **原生视频/Gemini/OpenAI 只作为查询驱动的语义层，不作为唯一事实源**：长视频首轮定位可走 native/agentic，精确 OCR、字幕、UI 坐标和最终引用必须回到本地原始帧/OCR/ASR；所有来源记录覆盖范围与未读区间。依据：S22、S23 的 `video_read`/agentic 设计。

---

## 5. 不要照搬的 3 个反模式

1. **“整段视频均匀取 8/16 帧 + 一次 VLM 总结”当作全量理解。** Video-LLaVA 的官方示例是均匀 8 帧；这在 2023–24 是合理 baseline，但会漏掉短 UI 弹窗、价格数字变化、字幕停顿和亚秒动作。它也没有给出可验证的时间定位，不能支撑“视频里到底发生了什么”的取证式结论。
2. **“场景起点/I-frame = 最佳关键帧”，再用 pHash 全局去重。** 场景开头常常是转场/运动模糊；I-frame 是编码结构。更糟的是，UI 页面布局不变只改一行文字时，pHash 会把这两帧当近重复——这恰恰是信息增量最大的时刻。正确做法是保留“场景 + 变化点 + 质量 + 语义”多路候选，并用 OCR 文本差分防止误删（S02、S06、S08、S09）。
3. **把 VLM 生成的字幕/时间戳/OCR 文本直接当成“原文”与“事实”。** VLM 可能读错小字、把相邻画面时间写错、把常识补进画面；OCR/ASR/检索排名也都可能出错。没有 `engine/model/bbox/timestamp/confidence` 与回读验证时，“证据”只是猜测。必须保留原始帧路径与可复现的 OCR/ASR 结果（S13、S20–S24）。

---

## 6. 许可与采用建议（只读结论，不构成法律意见）

- **可以直接当默认底座**：PySceneDetect（BSD-3-Clause）、FFmpeg 滤镜（LGPL-2.1-or-later，注意构建许可）、TransNetV2（MIT）、Katna（MIT）、imagededup（Apache-2.0）、RapidOCR（Apache-2.0）、PaddleOCR（Apache-2.0）、OmniParser 新版权重（MIT；旧 Ultralytics 权重 AGPL）。
- **需要额外决策**：Surya 权重 Modified OpenRAIL-M（商业与收入/竞争限制）；TimeChat 服务条款为非商业研究预览（与 BSD 代码许可分开看）；Video-LLaVA 研究预览、非商业；LLaVA-NeXT 的 checkpoint/数据集按各自许可证；PaddleOCR 与 RapidOCR 的模型清单需锁版本。
- **专有服务**：Gemini、OpenAI 是 API 服务与文档，不是开源软件；成本和数据保留/上传政策必须单独评估。
- **只写 unknown 的项目**：VideoAgent、Video-RAG、Frame-Voyager 的代码许可本次未在对应页面确认；Video-MME 数据集许可未核验。采用前应打开仓库根部的 LICENSE 与模型/数据 card 再定。

---

## 7. 最后一个专家会盯、但需求里没写的变量

**近静态画面的“文本变化”**：镜头检测看像素大变化，pHash 看去重相似度，质量门看模糊/曝光；三者都可能让“版式不变、只改一行字”的帧同时通过或同时被删。对 16iswatchingvideo，必须把 **OCR 页内差分 / 文本行级 diff** 作为一等信号，而不是后处理装饰；否则最关键的“价格从 ¥29 变 ¥39”“按钮文案从开始变完成”会静默消失。**验证方式**：专门做 20 个“版式相同、只改文本”的片段，断言 OCR-aware 采样召回 100%，pHash-only 组作为对照。

---

*报告结束。共 26 个来源，均在本文件内给出主 URL；无需联网即可从这些链接复核关键事实。*
