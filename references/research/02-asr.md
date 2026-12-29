# 02 · 字幕 / ASR / 语音预处理开源调研

> 项目：16iswatchingvideo
> 检索日期：2026-12-29（Asia/Hong_Kong）
> 性质：只读调研；未修改任何技能或代码。以下“工程建议”与“来源事实”分开标注。

## 0. 先说结论

1. **v1 不要追“最强 ASR”，先保证“证据可信”。** 把 ASR 结果当作可追溯的证据层，而不是最终字幕：原文、时间、来源、引擎、模型、语言、信号与疑点必须一起保存；SRT/VTT 只是它的一种显示投影。
2. **默认通用多语种主引擎选 `faster-whisper`，中文/粤语为主的场景把 `SenseVoiceSmall` 作为优先挑战者。** 两者都用固定验收集对拍后再定 primary；`whisper.cpp` / `sherpa-onnx` 是为无 Python、离线分发或低资源环境准备的替代路径。不要在第一版同时接入四五个引擎。
3. **最大的质量风险不是平均 WER，而是三件事：** 非语音段上的流畅幻觉、重复解码循环、以及专名/数字/否定词在“看起来通顺”的文本里被改错。对应措施是 VAD 预切、关闭跨窗文本条件、异常标记与可复现的黑盒质检；不是自动润色。

本报告共使用 **22 个真实、可访问、主 URL 去重**的来源：14 个代码仓库、3 个官方文档/基准文档、5 篇论文。每一节都给出了页面可见的许可证；许可证与模型权重分开看，README 徽章与 LICENSE 文件不一致时以 LICENSE 文件为准，并建议实现时锁定 commit。

### 检索方法与限制

- `web_search` 本次返回 HTTP 401，无法完成查询；因此全部证据通过 `web_fetch` 直接读取官方 README、LICENSE、源码、官方文档、论文页和模型 API 获取，而不是凭印象写作。
- 仓库 README 是滚动内容；本文记录的是 2026-12-29 抓取到的版本。落地前应把模型、引擎、依赖和许可证文件固定到 commit/tag。
- 文中的“RTF”“RTFx”按 FunASR 文档定义：`RTF = processing_time_seconds / input_audio_seconds`，`RTFx = 1 / RTF`。不同论文和 README 的硬件、batch、计时边界不同，不能混表格排名。

---

## 1. 来源清单与逐项拆解

### 01. faster-whisper

- **主 URL**：https://github.com/SYSTRAN/faster-whisper
- **许可证**：MIT（仓库 `LICENSE`，Copyright 2023 SYSTRAN）。
- **可借鉴机制**：用 CTranslate2 重实现 Whisper，README 宣称同等精度下最高约 4 倍速度；支持 `compute_type="int8"`、`float16`、`BatchedInferencePipeline`（示例 `batch_size=16`）和 `vad_filter=True`。内置 Silero VAD；官方 README 说明默认 VAD 行为较保守，只移除超过 2 秒的静音，可用 `vad_parameters` 调整；`batched` 路径默认启用 VAD。`word_timestamps=True` 返回词级 `words`。
- **对本技能有用**：ASR、时间戳、性能、稳定性。适合做默认的“通用多语种批处理”后端，也是 Windows + Python 环境最容易落地的起点。
- **局限/坑**：官方 benchmark 是自我报告，且 batch 会上升显存：13 分钟音频在 RTX 3070 Ti 上，large-v2 fp16 batch=1 为 63 s / 4525 MB，batch=8 为 17 s / 6090 MB；int8 batch=8 为 16 s / 4500 MB，速度换的是显存。`segments` 是惰性生成器，不迭代就没有真正开始转写。batch 默认开启 VAD 会改变送入模型的内容，必须与单条模式分批评测，不能假设两者文本完全相同。

### 02. whisper.cpp

- **主 URL**：https://github.com/ggml-org/whisper.cpp
- **许可证**：MIT（仓库 `LICENSE`，Copyright 2023–2026 The ggml authors）。
- **可借鉴机制**：纯 C/C++、ggml 格式、整数量化，支持 Metal、CUDA、Vulkan、OpenVINO、CPU-only；`whisper-cli` 可直接做时间戳；`--print-colors` 用颜色标出高/低置信度词；`-ml 1` 可输出实验性的词级时间戳。VAD 支持 Silero，并暴露 `--vad-threshold`、`--vad-min-speech-duration-ms`、`--vad-min-silence-duration-ms`、`--vad-max-speech-duration-s`、`--vad-speech-pad-ms`、`--vad-samples-overlap`；超过最大语音时长会在超过 98 ms 的静音处切分，避免粗暴截断。
- **对本技能有用**：离线/单文件 Windows 分发、性能、稳定性、VAD 切块参数。
- **局限/坑**：README 明确“Inference only”，没有完整转写后处理/质量层；CLI 当前只接受 16-bit WAV，需要先转码；词级时间戳带“experimental”标签，不能当帧级 ground truth。`-ml 1` 的输出可读性差，仅适合做内部对齐或卡拉 OK 类用途。量化模型的速度与精度需按本机复测。

### 03. WhisperX

- **主 URL**：https://github.com/m-bain/whisperX
- **许可证**：BSD-2-Clause（仓库 `LICENSE`，Copyright 2024 Max Bain）。注意依赖的 pyannote 模型另有 CC-BY-4.0 用户协议。
- **可借鉴机制**：faster-whisper 批量解码 + Silero VAD 预切 + wav2vec2 强制音素对齐 + pyannote 说话人分离；VAD 预切后按段批处理，README 宣称可减少幻觉且批处理不降 WER。默认关闭 `condition_on_previous_text` 以减少幻觉。支持 `--interleaved_context` 做跨窗上下文，新版本也提供 `--fast` 的 Numba 加速对齐。Python API 返回 `segments`，并可将说话人标签赋到词。
- **对本技能有用**：时间戳、长音频稳定性、说话人归属、性能验证。
- **局限/坑**：README 自己列出了关键失败模式——数字、货币符号等不在对齐词表的 token（如 “2014.”、“£13.60”）没有词级时间；重叠说话处理不好；diarization 远非完美；需要按语言选择字素/音素模型；语言不在支持清单时要自己找对齐模型。README 宣称 large-v2 70× realtime，而论文摘要只报告 VAD cut-and-merge + batching 带来 12 倍加速，二者不是同一基准，不能当统一 RTF 承诺。词级时间戳精度依赖额外的对齐模型，不应默认全开。

### 04. whisper-timestamped

- **主 URL**：https://github.com/linto-ai/whisper-timestamped
- **许可证**：**AGPL-3.0**（仓库 `LICENSE`），不是 MIT。README 还标注其 DTW 依赖 `dtw-python` 为 GPL v3。
- **可借鉴机制**：对 cross-attention 权重做 DTW 来估计词级时间，输出词/段 `confidence`、`language_probs`；`refine_whisper_precision`（默认 0.5 s，要求是 0.02 s 的倍数）、`min_word_duration`（默认 0.02 s）、`compute_word_confidence`；VAD 支持 Silero、Auditok，可把非语音去掉后再转写；`detect_disfluencies` 会用 `[*]` 标记不流畅词以免把后一个词起点拖到口误处。`trust_whisper_timestamps` / `naive_approach` 等开关允许在速度与精度之间取舍。
- **对本技能有用**：时间戳、置信度信号、VAD 之前去除静音的机制、语言识别。
- **局限/坑**：作者明确写“experimental purposes”，可能显著影响性能；默认解码更偏高效（贪心、无 beam 回退），要精度需显式打开 `beam_size`、`best_of`、temperature fallback 或 CLI `--accurate`。README 也提醒最新 Silero 在某些音频上会误报，因此提供 `silero:v3.1`、`auditok` 作为替代。**AGPL 代码不可在未经合规评估时复制进本技能；更适合拿它的参数与质检设计做参考。**

### 05. stable-ts

- **主 URL**：https://github.com/jianfch/stable-ts
- **许可证**：MIT（仓库 `LICENSE`）。
- **可借鉴机制**：
  - 时间戳稳定化：`suppress_silence=True` 默认在推理后根据检测到的非语音调整词/段时间，`vad_threshold=0.35`、`q_levels=20`、`k_size=5`、`min_word_dur`、`nonspeech_error=0.1` 等参数控制保守程度；`adjust_gaps()` 用检测到的非语音段校正段间边界。
  - 重组与清洗：`regroup=True` 按标点/静音/时长重新分段；`remove_repetition(max_words)` 删除连续重复词；`fill_in_gaps(other_result)` 用另一份转写填补段间空缺，并用重叠词避免重复；支持 `resume` 断点续转。
- **对本技能有用**：字幕分段、时间戳、去重、两个候选转写之间的融合、长任务续跑。
- **局限/坑**：README 顶部明确“development indefinitely paused”；“silence suppression”在 2.x 是后处理启发式，不是真正的声学对齐。自动 `remove_repetition` 可能删掉真实强调（“very very”“研究研究”）；`suppress_ts_tokens` 也被作者提醒“易忽略不流畅与重复”。只适合学习“把疑点标出来/对照 raw”的做法，不适合作为一键清洗规则。对字幕阅读可接受，对精确剪辑或逐字引用不够。

### 06. FunASR

- **主 URL**：https://github.com/modelscope/FunASR
- **许可证**：**工具包代码 MIT**（仓库 `LICENSE`）；**预训练权重单独授权**，每个模型卡为准，部分适用 FunASR Model Open Source License Agreement。README 明说“Model licenses are separate from the toolkit's MIT license”。
- **可借鉴机制**：把 VAD、ASR、标点、说话人、情绪/音频事件拆成可组合模块：`AutoModel(model="paraformer-zh", vad_model="fsmn-vad", punc_model="ct-punc", spk_model="cam++")`；支持 `batch_size_s` 动态按时长批处理、`merge_vad`/`merge_length_s`、`hotword` 热词；SenseVoiceSmall + FSMN-VAD + CAM++ 可输出句级时间与说话人索引（CAM++ 做 embedding 聚类，输出是录音内匿名编号，不是身份识别）；`AutoModelVLLM` 可批量跑多条音频。
- **对本技能有用**：中文/中英混合 ASR 候选、VAD-ASR-标点-说话人串接、GPU 批处理、可配置模块化。
- **局限/坑**：README 强调“一个模型/适配器支持不等于每个 serving backend 都支持”，checkpoint、任务、运行时能力要逐个核对；模型许可证不能跟随代码 MIT 一起假定；带 speaker diarization 会显著增加运行时间（见来源 18 的官方 benchmark）；`batch_size_s`、`merge_vad` 是吞吐/边界的取舍，不能替你做质量验收。

### 07. SenseVoice（FunAudioLLM）

- **主 URL**：https://github.com/FunAudioLLM/SenseVoice
- **许可证**：**代码 MIT**；**SenseVoiceSmall 权重**适用 FunASR Model Open Source License Agreement v1.1，README 明示允许商用及分发原权/转换权重，但需保留模型名并署名来源与作者。不要把“代码 MIT”当成“权重也 MIT”。
- **可借鉴机制**：SenseVoiceSmall 支持中文、粤语、英语、日语、韩语，语言/情绪/音频事件标签；非自回归端到端，README 的对比测试中声称比同等参数 Whisper-Small 快 5 倍、比 Whisper-Large 快 15 倍（仅限其基准，不是通用结论）。`use_itn=True` 同时控制标点与逆文本规范化；`vad_model="fsmn-vad"`、`vad_kwargs={"max_single_segment_time": 30000}`、`merge_vad=True`、`merge_length_s=15`、`batch_size_s=60`。长音频没有 VAD 时提供 `long_audio_no_vad.py`：固定 30 s 窗口 + 2 s overlap，保留每块原始输出，且只对相邻窗口边界上**完全相同**的文本去重；不可合并时不会静默丢内容。
- **对本技能有用**：中文/粤语 ASR、长音频分块、速度、标点/ITN、音频事件标记。
- **局限/坑**：**不是“50+ 语言 checkpoint”**——README 明确研究范围报告 50+ 语言，但发布的 SenseVoiceSmall 只覆盖普通话/粤语/英/日/韩；不要超范围宣传。它本身不输出说话人 ID；直接推断超过 30 秒输入会受限于模型，需 VAD 或分块；README 的 `output_timestamp=True` 词级时间要配合仓库 `model.py` 与 CT-Transformer 标点模型，且返回值 schema 已从旧的 `[token,start,end]` 改为 `[start_ms,end_ms]`，版本敏感。长音频固定切块在边界可能改变识别结果，官方明确说 VAD 切分仍是推荐默认。

### 08. Silero VAD

- **主 URL**：https://github.com/snakers4/silero-vad
- **许可证**：**MIT**（仓库 `LICENSE`；README 明确写 permissive license (MIT)）。注意 README 顶部许可证徽章的 alt 文本出现“CC BY-NC 4.0”与 MIT 冲突，但实际 `LICENSE` 文件是 MIT；实现时固定 commit 并保留该文件。
- **可借鉴机制**：轻量语音活动检测器，JIT 模型约 2 MB，单 CPU 线程处理 30+ ms 音频块耗时 <1 ms（README 指标），支持 8 kHz/16 kHz；使用 `get_speech_timestamps()`，输出语音段列表。源码默认参数是 `threshold=0.5`、`min_speech_duration_ms=250`、`max_speech_duration_s=inf`、`min_silence_duration_ms=100`、`speech_pad_ms=30`、负阈值 `max(threshold-0.15,0.01)`；超过最大时长时优先在最长可用静音处切，`min_silence_at_max_speech=98ms`；16 kHz 下窗口 512 samples。`VADIterator` 保留流式状态。
- **对本技能有用**：音频预处理、长音频切块、静音过滤、性能、稳定性。
- **局限/坑**：官方说阈值最好按数据集调，0.5 只是“lazy”默认；`max_speech_duration_s` 默认无穷大，直接交给 ASR 会产生超长块/内存问题，生产必须显式设上限；按声道/采样率处理不当会报错，模型状态也要在分文件/分块时 reset。它是语音/非语音判断，不是“有没有人声语义”的裁判；音乐、歌声、拟声可能成为边界案例，需要用本域样本做误报/漏报抽检。

### 09. pyannote.audio

- **主 URL**：https://github.com/pyannote/pyannote-audio
- **许可证**：**代码 MIT**（仓库 `LICENSE`，Copyright 2020 CNRS）；**社区模型 `pyannote/speaker-diarization-community-1` 为 CC-BY-4.0，且需要 Hugging Face 访问令牌并接受用户条款**（Hugging Face 模型 API 的 `cardData.license` 与 README 均确认）。
- **可借鉴机制**：`Pipeline.from_pretrained("pyannote/speaker-diarization-community-1")` 本地推理，输出 `speaker_diarization` 的 `(turn, speaker)`；支持传入 `num_speakers` / `min_speakers` / `max_speakers` 约束；README 用 DER（越低越好）标出多数据集结果，例如 AliMeeting channel 1 的 community-1 为 20.3，AISHELL-4 为 11.7；与 3.1 相比 community-1 改善了说话人数估计与归属。可选匿名 telemetry 可用 `PYANNOTE_METRICS_ENABLED=0` 关闭。
- **对本技能有用**：多说话人视频的说话人归属、需要按人引用/拆段时的辅助层；不是单人口播的默认步骤。
- **局限/坑**：模型需要 HF 令牌、接受条款和网络下载；仓库代码 MIT 不代表权重无附加义务（社区模型是 CC-BY-4.0）。DER 数字说明它仍不是完美标签，重叠说话尤其难（WhisperX README 也指出这一点）；不要据此直接声称“谁说哪句话”已确定。多进程/多片时要处理显存与说话人 ID 跨片一致性问题；如果视频没有 speaker-aware 需求，第一版应直接关闭，减少下载与失败面。

### 10. sherpa-onnx

- **主 URL**：https://github.com/k2-fsa/sherpa-onnx
- **许可证**：Apache-2.0（仓库 `LICENSE`）。各预训练模型另有各自许可证，需逐个看模型卡。
- **可借鉴机制**：纯 ONNX 本地推理，覆盖流式/非流式 ASR、VAD、说话人分离、强制对齐（给定音频与文本求词级时间）、标点、关键词唤醒等；支持 C/C++/Python/JS/Java/C#/Go/Rust/Dart 等绑定，Windows/macOS/Linux/Android/iOS/WASM 等平台；提供中英混合 Zipformer、Paraformer/SenseVoice、Whisper tiny 等模型示例。README 对 forced alignment 明确是“Given audio and transcript”，这比让 ASR 猜时间戳更可控。
- **对本技能有用**：无需 Python 的桌面/服务分发、离线隐私、Windows 兼容、低资源设备、强制对齐。
- **局限/坑**：功能支持不等于每个模型/每个绑定都完整；模型压缩、窗口、语言与许可证差异很大；API/模型目录很长，带来兼容性与打包测试成本。它更像“少依赖部署路线”，不是默认替换 Python 方案的理由。README 中的支持矩阵应以目标 release 的模型表为准。

### 11. Subtitle Edit（主仓库）

- **主 URL**：https://github.com/SubtitleEdit/subtitleedit
- **许可证**：MIT（仓库 `LICENSE`，Copyright 2026 Nikolaj Olsson）；第三方组件可能有单独许可，发行时再看 `docs/third-party-components`。
- **可借鉴机制**：成熟的字幕编辑/修复工具，功能面可作为 QA 和人工修复的参照：Common Errors 修复（重叠、过短/过长显示、短 gap、空行、断行、标点等）、List Errors 规则引擎、Netflix 错误检查、按文本/时间码合并、双字幕比较、点同步、波形/音频可视化、语音转文字、批处理和命令行 `seconv`。README 强调离线、不收集字幕/媒体内容。
- **对本技能有用**：字幕规范化、质量验收的规则目录、人工应急入口。适合做“规则库参考实现”，不是自动转写引擎。
- **局限/坑**：主要是 GUI 编辑器（跨平台版本可用），不要把它当无头批处理核心；自动修复需要逐项 review，不能对证据层做无记录改写；字幕可读性规则应按交付平台/语言配置，不应从工具示例值直接当通用阈值。

### 12. Subtitle Edit · List Errors 文档

- **主 URL**：https://subtitleedit.github.io/subtitleedit/features/list-errors.html
- **许可证**：文档站点未单独标注；所属主仓库为 MIT（见来源 11）。
- **可借鉴机制**：把字幕质量拆成可枚举规则并导出：行数过多、阅读速度超限（字符/秒）、时长过短/过长、单行过长、像素宽度过宽、重叠、gap 过短、gap 在指定范围、自定义规则；检查项来自 activity profile，可按文件列出并导出 CSV/XLSX/HTML。README 风格说明指出阅读速度/时长/gap 错误常用 `Fix Common Errors`、`Apply Duration Limits`、`Apply Minimum Gap` 批量修复，但修复前可审阅。
- **对本技能有用**：质量验收、字幕规范化；非常适合直接映射为“软错误”清单。
- **局限/坑**：这是字幕观看体验规则，不是内容正确性规则；一个语法正确的“错误事实”不会触发它。阈值是 profile 相关；字符/秒与字符宽度对中文、日文、阿拉伯文、中英混排不可照搬英文默认；工具会提示人工 review，不能把“自动修复 0 errors”当成 ASR 准确。像素宽检查依赖字体和渲染分辨率，证据层不需要这个约束。

### 13. whisper_streaming

- **主 URL**：https://github.com/ufal/whisper_streaming
- **许可证**：MIT（仓库 `LICENSE`，Copyright 2023 ÚFAL）。
- **可借鉴机制**：用 **LocalAgreement-2** 稳定流式输出：连续两次更新对某个前缀达成一致才提交（confirmed），再滚动处理缓冲区；带 VAC（voice activity controller）、`--min-chunk-size`、`--buffer_trimming {sentence,segment}`、可配置 `--buffer_trimming_sec`。README 报告在非分割长语音测试集上约 3.3 秒延迟；支持 faster-whisper 等后端，早期使用 `condition_on_previous_text` 与初始 prompt 衔接。
- **对本技能有用**：只有做直播/实时字幕时才相关；离线 VOD 可用它的“同意后才提交”思想处理局部冲突，但不应为了“看起来实时”牺牲全文回顾。
- **局限/坑**：README 顶部注明 2025 年起逐渐过时，由 SimulStreaming 取代；没有 `condition_on_previous_text` 的稳定上下文、重复解码、延迟与成本都不是离线场景最优；固定 chunk 切词问题仍在。不要把流式延迟指标与离线批量吞吐混用。

### 14. SageAttention

- **主 URL**：https://github.com/thu-ml/SageAttention
- **许可证**：Apache-2.0（仓库 `LICENSE`）。
- **可借鉴机制**：为 QK^T/PV 使用 INT8/FP8 的注意力 kernel（SageAttention / SageAttention2 / 3），面向 Ampere / Ada / Hopper GPU；可替换 `scaled_dot_product_attention`，提供 `sageattn`、`sageattn_varlen` 等 API；包含 kernel benchmark 和 End-to-End 精度/速度图。核心想法是“注意力量化 + 平滑 + 两级累加”，不是语音算法。
- **对本技能有用**：仅作为未来 GPU 推理优化的候选；当前对 ASR 主链路无直接现成插件。
- **局限/坑**：README 明确并非所有模型都能直接替换 SDPA，应修改目标模型的 Attention Class；它依赖特定 GPU 架构和 CUDA/Triton 版本；示例是视频生成（CogVideoX），不是 Whisper/SenseVoice；CTranslate2、GGML、ONNX Runtime 本就不是 PyTorch SDPA 路径，因此不能“装个包就提速”。kernel TOPS 不等于端到端 RTF，更不能推断 CER 不变。**不要放进 v1 依赖，除非目标引擎自己支持且用同类 ASR 基准证明精度无损。**

### 15. OpenAI Whisper

- **主 URL**：https://github.com/openai/whisper
- **许可证**：MIT，README 明确 **code and model weights** 都是 MIT（仓库 `LICENSE`）。
- **可借鉴机制**：原始参考实现及默认值很值得当作“风险仪表盘”：30 秒窗口、`condition_on_previous_text=True`（仅用于演示，若关闭可降低重复循环/时间戳漂移但可能牺牲跨窗一致性）；`compression_ratio_threshold=2.4`、`logprob_threshold=-1.0`、`no_speech_threshold=0.6`、temperature fallback；`hallucination_silence_threshold` 仅在 `word_timestamps=True` 时，通过“低概率/极短/过长词”的异常分数检测可能幻觉段并跳过静音；语言识别默认取前 30 秒。`turbo` 不适用于翻译任务（README 特别提示），英语专用 `.en` 模型不应硬用于中文。
- **对本技能有用**：ASR 基线、解码参数、幻觉防护的语义、置信度信号的正确解释。
- **局限/坑**：生成式解码会产出“通顺但不存在”的句子；默认 `word_timestamps` 是 experimental，时间精度有限；官方 README 指出性能随语言差异大；`turbo` 仅转录、不做多语翻译。模型/参数示例不是质量保证，必须记录实际使用的 engine 与参数。

### 16. 论文：WhisperX: Time-Accurate Speech Transcription of Long-Form Audio

- **主 URL**：https://arxiv.org/abs/2303.00747（INTERSPEECH 2023；arXiv 页面标注 CC BY 4.0）。
- **许可证**：论文 CC BY 4.0（arXiv 页面）；代码另见来源 03，BSD-2-Clause。
- **可借鉴机制**：论文摘要直接点明长音频滑动窗会 **drifting、hallucination、repetition**，并且 Whisper 顺序解码难批处理；提出 VAD **Cut & Merge** 预切语音，再批处理，摘要报告相对基线带来 12 倍转录加速；词级时间用强制音素对齐而非只依赖 cross-attention。论文为“为什么先 VAD 切块再批处理”提供了直接依据。
- **对本技能有用**：长音频预处理的动机、质量/速度权衡、批处理设计。
- **局限/坑**：论文结果绑定期模型、数据集、实现版本；12 倍是“相对其基线的加速”，不是对所有硬件的 RTF 承诺；强制对齐依赖语言模型，跨语言/混合语言仍要检查。不能只引用 README 的 70× 而忽略论文的 12× 边界。

### 17. 论文：Careless Whisper: Speech-to-Text Hallucination Harms

- **主 URL**：https://arxiv.org/abs/2402.08021（FAccT 2024；arXiv 页面标注 CC BY-NC-ND 4.0）。
- **许可证**：论文 CC BY-NC-ND 4.0（arXiv 页面）；研究涉及第三方数据，复用时还要看数据条款。
- **可借鉴机制**：评估 Whisper 的转写结果，发现约 **1%** 出现完整的、在音频中不存在的幻觉短语/句子；这些幻觉中 **38%** 包含显式伤害（暴力、错误关联、虚假权威等）。研究还发现非语音时长占比较高的说话者（如失语症群体）幻觉率更高，说明“没有好好说话”的静音/停顿/非语音区本身就是高风险输入。
- **对本技能有用**：质量验收、样本设计、风险说明。可作为“为什么不能按平均 WER 放行”的直接证据，也解释了为什么音频段/静音段要单独抽检。
- **局限/坑**：研究针对 2023 年 Whisper 服务/版本，不是 2026 年所有 Whisper 变体的当前错误率；不要拿 1% 直接承诺你的系统错误率，也不要忽略它统计的是整句幻觉而非所有错字。论文许可为 NC-ND，不要整段复制其文本进商业宣传材料。

### 18. 文档：FunASR Benchmark RTF and Reproducibility Notes

- **主 URL**：https://github.com/modelscope/FunASR/blob/main/docs/benchmark/rtf_reproducibility.md
- **许可证**：仓库文档，MIT（与 FunASR 仓库一致）。
- **可借鉴机制**：给除了明确的 RTF/RTFx 定义和一个可复现清单：数据（文件数、总时长、语言/领域、采样率、声道、是否公开）、模型（ID、revision、语言、热词、文本归一化）、运行时、硬件、软件版本、pipeline（VAD、标点、diarization、ITN、timestamps）、batching/concurrency、计时边界、质量指标；建议 warmup 后计时至少 3 次，报 median + min/max。其公开的 vLLM 表披露：184 个长音频文件、11,541 秒，H100 80GB，Fun-ASR-Nano vLLM 的 RTFx 340 / CER 8.20%，PyTorch baseline RTFx 21 / CER 8.06%；离线服务无 diarization RTFx 102，带 diarization RTFx 46。
- **对本技能有用**：性能验收、benchmark 元数据字段、避免“模型 benchmark 好看但端到端慢”。
- **局限/坑**：这些数字仅适用于其数据、模型、硬件和计时范围；是离线吞吐，不是流式首 token 或端到端产品延迟。vLLM 340× 与 PyTorch 21× 不是“同一精度的免费提速”，CER 也略有差异。带说话人分离的性能代价明显，是否开启要按产品价值决定。

### 19. 文档：FFmpeg Filters（silencedetect / silenceremove）

- **主 URL**：https://ffmpeg.org/ffmpeg-filters.html
- **许可证**：FFmpeg 项目代码为 LGPL-2.1-or-later；启用 GPL 组成部分时整体受 GPLv2-or-later（官方 https://ffmpeg.org/legal.html）。本过滤器官网文档页自身未单列文档许可证，按 **unknown** 记录，只引用其行为说明。
- **可借鉴机制**：`silencedetect` 按噪声电平阈值和最短持续时间检测静音区间，`silenceremove` 可按参数移除静音；适合作为“能量法静音”的诊断/预处理参考，尤其是纯静音、片头片尾、明显停顿。
- **对本技能有用**：音频预处理、时间轴诊断、与 VAD 结果交叉检查。可用于确认“这段到底是没有声音，还是 VAD 认为没有说话”。
- **局限/坑**：能量阈值检测无法可靠区分“安静语音”和“背景音乐/噪声”；音乐、环境声、压缩/降噪后的电平变化会让阈值失真；它没有语言或语义。不要用它作为唯一的切块/去幻觉依据，也不要在音乐 BGM 视频上用静音阈值决定是否转写。

### 20. 论文：Gender and Dialect Bias in YouTube's Automatic Captions

- **主 URL**：https://aclanthology.org/W17-1606/（ACL Workshop EthNLP 2017；ACL Anthology 页面标注 CC BY 4.0）。
- **许可证**：论文 CC BY 4.0。
- **可借鉴机制**：以 “accent tag challenge” 视频为控制样本，发现 YouTube 自动字幕在性别和方言群体上存在稳健的准确率差异，女性与苏格兰口音说话者更低；结论是需要按社会语言身份分层验证系统。这直接反对“平台自动字幕就是可用 ground truth”。
- **对本技能有用**：平台字幕 vs ASR 的质量判断、抽样分层、偏见风险披露。
- **局限/坑**：这是 2017 年的 YouTube 自动字幕研究，不应直接推断当前系统的错误率或单条视频质量；不是 Whisper 与 YouTube 的横向比较，也不是平台字幕一定比 ASR 差的结论。正确的设计结论是“不要默认平台字幕均匀可靠，按语言/口音/来源分层抽检”。

### 21. 论文：Comparison of accuracy of machine-generated or human-generated captions of Zoom live lectures...

- **主 URL**：https://clinicaltheriogenology.net/index.php/CT/article/view/9596
- **许可证**：CC BY-NC 4.0（期刊文章页）。
- **可借鉴机制**：对比 Zoom、Kaltura、YouTube 三类自动字幕与人工字幕的准确率。摘要报告 YouTube 是三个自动系统中准确率最高的，但 Zoom/Kaltura 有大量错误且有些显著改变语义，错误来自转写系统而非讲者；建议教师回看 Transcript 以免误导学生。可用于设计“平台凭据不能一概而论”的风险模型。
- **对本技能有用**：平台字幕融合、跨平台的质量分层、人工 review 机制。
- **局限/坑**：样本是特定课程讲座，不是短视频、中文或音乐场景；研究时间在 2023 年，且摘要没有给出完整 WER 数字；不能据此宣称 YouTube 自动字幕在所有内容上比现代 Whisper 好。只引用“平台自动字幕质量随系统/内容变化，需抽检”这一点。

### 22. 论文：YouTube's automatic subtitles in the ESL/ESP classroom

- **主 URL**：https://e-journall.org/index.php/ejall/article/view/3176
- **许可证**：CC BY 4.0（文章页）。
- **可借鉴机制**：文章指出 YouTube 自动字幕由 ASR 生成并与语音同步，自动跨语言字幕再接入机器翻译；自动字幕“可能无法准确传达信息”，会产生级联错误，进而让机器翻译误译或影响整体准确性。为“平台自动字幕 + 翻译层”不能无条件信任提供了机制解释。
- **对本技能有用**：平台字幕 vs ASR 的来源标签、误译传播、不要把翻译字幕当源语言证据。
- **局限/坑**：这是教学实践研究，不是大规模 WER 基准或 2026 年系统评测；无法推出具体模型排名。它的价值在提醒：**自动字幕、自动翻译、ASR 是不同误差源，必须分开标记和验收。**

---

## 2. 综合：16iswatchingvideo 可以采用的成熟流程

### 2.1 两层产物：证据层与显示层

建议从第一版起强制分开：

1. **证据层 `transcript.json`（或等价内部结构）**：以语音时间为主键保存。每段至少包含 `segment_id`、`start_ms`、`end_ms`、`raw_text`、`source`（manual caption / auto caption / ASR / translated caption）、`engine`、`model`、`model_license`、`language`、`is_translation`、可用的 `signals`（如 `avg_logprob`、`compression_ratio`、`no_speech_prob`、VAD 概率/区间）和 `flags`（疑似幻觉、疑似重复、来源冲突、VAD 未覆盖等）。如需词级时间，单独保留 `words`，不要用它覆盖段级文本。
2. **显示层 `captions.srt` / `.vtt`**：从证据层派生，只做不影响语义的行宽/行数、分行、阅读速度、最小间隔、时间吸附。任何自动修复都写成 diff/操作日志，不能只保留修好的文本。

理由：Subtitle Edit 的 List Errors 说明可读性规则可以批量修复，但这些规则不能判断事实正确性；ASR/模型输出的文本在润色、标点、重复删除后，就失去了“原始证据”的属性。对 16iswatchingvideo 的后续引用、摘要、剪辑，证据层可信比字幕漂亮重要。

### 2.2 平台字幕与 ASR：候选评分，而不是“二选一”

从来源 20–22 可得到的保守结论：

- “平台字幕”不是一个单一年源：可能有手动/社区/自动生成、可能有翻译、可能被编辑过。只保留提取器能确认的元数据，不能确认就记 `unknown`。
- 自动字幕的准确率会随系统、口音、说话人群体和内容变化；自动跨语言字幕还多了一层机器翻译误差。不是“平台字幕天然准”，也不是“ASR 天然准”。
- **翻译字幕必须标 `is_translation=true`**，绝不能与同语言的 ASR 文本逐字融合，也不能用来证明关键词的原文写法。若需要原文引用，只接受 `task=transcribe` 的源语言候选，或做反向翻译的显式人工核对。

一个足够简单、可解释的融合规则（工程建议）：

1. 先按时间把候选对齐到同一组 speech windows（如 VAD 语音段/2–4 秒窗口）。
2. 每个窗口分别判断：有没有文字、时间是否可解释、与另一候选的规范化 token 相似度、是否落在非语音/VAD 边界外、是否语言/翻译标记不符。
3. **手动字幕**可作为高优先级候选，但仍需通过覆盖率、最大阅读速度异常、时间单调性检查；不能因来源是“manual”就免检。
4. **自动平台字幕**和 **ASR** 同权竞争：以内容完整度、与语音区间的一致性、内部可疑信号和跨源一致度选择，不以“看起来更自然”选。若平台字幕只有几行漂亮文字但漏掉大量 VAD 语音，应判为覆盖不足。
5. 不一致窗口保留两个候选，输出 `alternative_hypotheses` 并标 `source_conflict`，不要强行合并成一段新句子。最终正文若必须选一个，按来源优先级和评分选，但把另一候选留在审计记录里。
6. 一段文本在 VAD 判定为长静音/非语音的区间却有大量文字时，不自动删除所有平台字幕（歌词、画外音、VAD 漏检都可能发生），但要打上 `speech_mismatch` 并进入人工复核队列。

这套规则的关键不是“算法多复杂”，而是**每个决定可解释、每条被丢弃的候选能找回**。Tatman 的口音分层研究还说明：对多说话人、多口音、中英混合内容，宁可提高人工抽样比例，也不要用一个全局置信度掩盖群体差异。

### 2.3 VAD 与长音频切块：Cut & Merge 是第一默认

来自 WhisperX 论文、WhisperX README、SenseVoice 长音频实现、Silero 默认值的共识是：

- **解码准备**：ASR 输入统一为 16 kHz 单声道；保留一份与原始媒体的采样/帧位置映射。不要把“转 16 kHz”与“时间缩放”混在一起。
- **VAD**：第一版从 Silero VAD 的源码默认值起步：`threshold=0.5`、`min_speech_duration_ms=250`、`min_silence_duration_ms=100`、`speech_pad_ms=30`；负阈值用 `max(threshold-0.15, 0.01)`。这些只是起点，绝不是所有视频的最优值。
- **必须加 `max_speech_duration_s` 上限**：Silero 默认无穷大，不设上限会把长段语音直接送去模型；常用 ASR 窗口是 30 秒，把 chunk 上限设为 **25–28 秒**一类小于 30 秒的值，再在可用静音处切。多长合适要用自己内容的边界测试（采访、快语速、连读、音乐）决定。
- **Cut & Merge，而非每句话都单独送**：先切出语音，再合并相邻语音段，目标是让每个 ASR 任务包含完整句子/语义单元且不超 30 秒。切点附近留 1–2 秒重叠（工程初值），把新 chunk 时间加回原时间，再用精确重叠对齐去重；重叠是为了防止切掉首尾音，不是为了用模糊匹配乱删文本。
- **显式保存 chunk manifest**：`chunk_id, source_start_ms, source_end_ms, vad_regions[], overlap_ms, raw_model_output`。SenseVoice 的 `long_audio_no_vad.py` 值得借鉴：即使没有 VAD，也保留每块原始输出和窗口偏移，不把非匹配结果静默吞掉。WhisperX 论文和 SenseVoice 都说明固定边界/切块可能改变识别，所以“原始块输出”是回溯依据。
- **FFmpeg `silencedetect` 是诊断而非主判据**：它看的是能量阈值，适合查片头片尾/长空白或和 VAD 结果对照；音乐、噪声、降噪后轻声说话会让它失真。Silero VAD 也不是语义裁判，仍要抽检音乐/笑声/掌声/静音段落。

### 2.4 词级时间戳与强制对齐：能用，但别承诺“帧级准确”

- Whisper 原始输出是段级时间；词级时间来自 cross-attention + DTW（OpenAI `word_timestamps`、whisper-timestamped、stable-ts 等），或额外模型强制对齐（WhisperX 的 wav2vec2、sherpa-onnx 的 given-audio-and-transcript 对齐）。两者精度与失败模式不同，文档中没有“天然 20 ms 精度”的承诺。
- Stable-ts 文档说明字幕通常在原始时间 ±200 ms 左右还可用，但精确音频剪辑/逐字卡拉 OK 不够；Whisper-timestamped 文档也提醒基于 timestamp token 的启发式方法在音乐段可能严重失步。**因此：正文引用用段级时间；精确剪辑/卡拉 OK 才要求词级，并经过对齐验证。**
- 强制对齐的限制是俄语/中文等需要对应语言的声学/对齐模型；数字、货币、标点、外来词等可能不在对齐词表，WhisperX README 明确这些 token 拿不到时间。中英混合还要处理中文分词/字符级与英文 subword 的差异，不能直接沿用英文空格词边界。
- `confidence`/`avg_logprob` 是模型信号，不是“正确率”。Whisper-timestamped 提供词级 confidence，Whisper 提供 `avg_logprob`、`compression_ratio`、`no_speech_prob`；这些可用于**排序/筛选复核**，但页面没有提供校准证明，不能写成“0.9 = 90% 正确”。本技能若要显示置信度，最好用“高/中/低风险 + 原因”而不是虚假精确百分数。

### 2.5 长音频幻觉与重复循环：先防，再检，不自动编故事

来源 15–17 给出了最直接的证据：

- Whisper 的 `condition_on_previous_text=True` 会把上一次输出作为下一次 prompt；OpenAI 自己说明关闭可能降低“重复循环、时间戳漂移”但会造成跨窗不一致。WhisperX 的默认 `condition_on_previous_text=False` 和 Stable-ts 文档都指向同一类失败模式。
- `compression_ratio_threshold=2.4`（过高说明重复）、`logprob_threshold=-1.0`（平均对数概率过低）、`no_speech_threshold=0.6`（且 logprob 也低才跳过）是 OpenAI 的默认 fallback 信号，**不是正确性裁判**。`hallucination_silence_threshold` 只在 `word_timestamps=True` 时工作，靠低概率/极短/过长词组成的异常分数跳过可疑静音区；实现时需确认引擎/版本真的支持该参数。
- 论文 17 显示：整句幻觉在评估中约 1%，且非语音占比较高的人群更容易出现；因此“低 WER + 少量 fluent hallucination”是最危险的组合，因为它可读、可引用、难被发现。

**工程建议**：

1. 先 VAD 切块，长录音按 chunk 独立处理；对需要稳定的离线转写，默认 `condition_on_previous_text=False`，把上下文带来的“文风一致”让位给可重复与可审计。如果某一场景实测开启更好，再按内容类型开启并记录。
2. 每块保留 raw 输出与上述信号；对“无语音却出文本”“压缩比过高”“词级概率极低/极短/异常长”“文本长度与语音时长严重不匹配”“同一 n-gram 在窗口内反复出现”的块打 `suspect_hallucination` 或 `suspect_repetition`。
3. 对可疑块的处理顺序：先用同一 chunk 独立重解（关闭跨窗条件，必要时重新 VAD），比较两次输出；仍可疑则保留 raw，标注并进入人工复核。**只有在时间对齐和来源上能证明是窗口边界重复时，才自动去掉重复；对内容中的连续重复词默认只标记，不删除。**这条比“调用 remove_repetition”保守，但避免把“非常非常”“谢谢谢谢”或演讲复述吃掉。
4. 单独审计非语音/音乐/片尾：VAD 判为非语音的地方不应凭空出现整段话语；这里也是平台字幕中歌词/环境音字幕需要单独处理的地方。

### 2.6 去重、重叠窗口与跨源融合：按边界与时间，不按“看着重复”

建议把去重拆成四类，默认策略不同：

| 类型 | 例子 | 自动动作 |
|---|---|---|
| **窗口边界重叠** | 相邻 30 s chunk 重叠 1–2 s，同句被识别两遍 | 允许自动去重；用规范化 token 的**精确最长后缀–前缀匹配** + 时间重叠约束；保留 raw_out 和删除记录 |
| **同源内部复读** | “我们我们我们……”，模型循环输出 | 打 `suspect_repetition`、重解该 chunk；不自动删，避免误伤真实强调/口吃 |
| **跨源同时间重复** | 平台字幕和 ASR 同一句都出现 | 不是文本重复错误，而是候选对齐；选一个来源，另一个存入 alternative，不要拼接两遍 |
| **跨源语义近似但文字不同** | 平台字幕更“顺”，ASR 更接近逐字 | 文本相似度只用于触发复核/标记，不自动合成“更好版本” |

Stable-ts 的 `fill_in_gaps` 提供了有用范例：用另一份结果填补时间空缺时，按重叠词去掉边界重复，而不是直接把两个结果全文相加。SenseVoice 的 `long_audio_no_vad.py` 则示范了最保守的边界去重：只在相邻窗口边界去掉**精确相同的重复文本**，未匹配的原始输出照样保留。这正是 16iswatchingvideo 应对“平台字幕润色过”与“ASR 逐字但可能有幻觉”的共同原则：**不强求把两份文本融合成新文本；把每个时间窗口的事实主张、来源和备选都留下。**

### 2.7 质量验收：三层闸门 + 抽样，而不是单看 WER

参考 Subtitle Edit 的规则库与来源 17–18、22，把验收拆为三层：

**A. 硬性结构闸门（必须过，阻断交付）**

- 字段完整；时间有限、非负、`end > start`，默认单调且不重叠（多轨/多说话人重叠明确允许的除外）。
- 媒体时长、chunk 偏移映射一致；段/词的时间反算回原始媒体误差在容差内（建议毫秒整数存储，避免累积浮点误差）。
- 去重后保留的操作日志/来源可追溯；任何自动删除的边界重复有原始 chunk 可恢复。
- 源语言候选和翻译候选没有被错误混写。

**B. 字幕可读性闸门（软错误，按交付 profile 执行）**

- 可直接映射 Subtitle Edit List Errors 的类别：阅读速度（字符/秒）、时长过短/过长、行数过多、单行过长、像素宽度过宽、重叠、gap 过短/在限制范围；导出为 review 列表。
- 这些规则只作用于显示层；中文/日文/韩文/中英混排要分别设字符与像素宽度阈值，不要把英文字符数阈值照搬。
- 规则命中不等于内容错；由人决定是否改字、改时间还是只断行。Subtitle Edit 的 Fix Common Errors 页面明确显示修复项可逐条勾选和应用到日志，这种“建议—审阅—应用”的交互值得照搬。

**C. 证据可信闸门（风险标记，不自动改内容）**

- 语音覆盖率：VAD 语音区间中没有任何文字的连续空白（如超过 1.5–2 秒，阈值需调）进入 `missing_speech` 队列；VAD 为非语音但出现大量文本的区间进入 `speech_mismatch` 队列。两者都需人工看源音频，不能自动删。
- 幻觉/重复信号：`no_speech_prob` 与文本共存、`compression_ratio` 高、`avg_logprob` 低、词级概率低且时长异常、窗口内 n-gram 反复、跨源冲突、可疑语言/转写标记。
- 可比对性：同语言的两个候选在关键时间窗的一致性；跨源一致并不保证正确（两个模型可能同一专名错），只降低风险。
- 抽样人工复核：**按内容分层**（纯静音/音乐、快语速、多人重叠、口音、中英混合、数字/专名密集），每批至少覆盖这些 strata；同时保留随机样本以估整体质量。来源 20 的口音/性别差异说明只抽“清晰普通话/英语”会系统性漏掉高风险样本。

**D. 验收指标建议**

- 不能只看 WER/CER：WER 用错误总数平均，可能把“改名、改数字、丢否定、虚构一句”稀释掉。对 16iswatchingvideo 更合适的是 **关键事实召回/精确率**：人名、机构、数字、金额、日期、否定词、引语、结论句各自抽样核对，再报总体 CER/WER 作背景。
- 双源一致性用于定位冲突窗口，不作为 ground truth。若预算允许，第二遍只复跑被标记的窗口，而不是整片双倍计算。
- 每次交付附 `quality_report`：数据/模型/参数、硬错误数、软错误数、各风险计数、人工抽检的样本与结论、未解决冲突清单。

### 2.8 性能与并发：先量 RTF，再谈“加速”

官方证据中可对比的几组数据（仅用于说明量级，不用于跨硬件排名）：

| 来源与场景 | 原始数据 | 换算/结论 |
|---|---|---|
| faster-whisper README，13 分钟音频，large-v2，RTX 3070 Ti，beam 5 | fp16 batch=1：63 s，4525 MB；batch=8：17 s，6090 MB；int8 batch=8：16 s，4500 MB | RTF 约 0.081 → 0.022；批处理显著提速但显存上升 |
| faster-whisper README，同音频，i7-12700K，8 threads | int8 batch=1：102 s，1477 MB；int8 batch=8：51 s，3608 MB | CPU 也能接近 15× realtime（约 RTF 0.065），但内存翻倍以上 |
| WhisperX README/论文 | README 宣称 large-v2 70× realtime；论文摘要报告 batched 相对基线 12 倍加速 | 两个基准/基线不同；不能直接与上表比 |
| FunASR RTF 文档，184 文件 / 11,541 s / H100 80GB | Fun-ASR-Nano vLLM RTFx 340、CER 8.20%；PyTorch baseline RTFx 21、CER 8.06%；离线服务无 diarization RTFx 102，带 diarization RTFx 46 | 批处理引擎带来数量级吞吐差异；开 diarization 有明显代价；不是流式延迟 |

工程结论：

- **RTF 是按“处理时间 ÷ 输入音频时长”算，不是速度倍数的同义词。** 报告必须写清是否含模型加载、解码、重采样、VAD、标点、diarization、导出、重试；FunASR 文档给了很好的字段清单。
- 先 warmup 再测，至少 3 次报 median + min/max；同时保留 transcript、失败文件清单、timing JSON/CSV（FunASR 建议）。对长音频，除中位数外还要看最慢文件/最坏 chunk，避免尾部延迟。
- **优先单进程批处理，而非盲目多进程并发。** faster-whisper 的 batch 已明显提升吞吐但占用更多显存；GPU 上 N 个 worker 争用同一张卡通常不会线性加速，CPU 上 worker 数乘线程数还可能超过物理核导致抖动。批尺寸/并发上限应以显存和吞吐曲线实测为准。
- `SageAttention` 作为 PyTorch 注意力 kernel，和 CTranslate2/GGML/ONNX 的推理路径不匹配；且要求特定 GPU/CUDA 世代，README 自己说不是所有模型都能直接替换。**不纳入 v1**；只有当选定引擎官方支持对应 attention backend、且用同域 ASR 数据证明 CER 不降、端到端 RTF 有收益时，才另开实验。
- `whisper.cpp` / `sherpa-onnx` 的选择标准不是“多一个选项更保险”，而是目标机器能否不装 Python、是否有可用模型/算子、许可是否适配；否则维护两条运行栈的成本大于收益。

### 2.9 多语言与中英混合的具体建议

- 语言识别在 Whisper 中默认只看前 30 秒；整段对话语言发生切换时，不要用一次 LID 锁死全片。可以按 chunk 记录 `language + language_probability`，对切换点用双模型或人工检查；Whisper-timestamped 的 `language_probs` 可用于看置信度，但同样不是校准后的概率。
- **SenseVoiceSmall 的覆盖边界要写在技能文档：** 普通话、粤语、英语、日语、韩语，不等于“50 语言”；适合这些语言的短视频和短句，不适合宣称全球语言通吃。非英语/中文场景应回到 Whisper / FunASR 其他 checkpoint，而不是强行用 auto。
- 中文文本要区分“识别字符”和“词”：中文没有空格，字幕断行/关键词引用以字符级索引更稳；若用词级时间戳，确认分词器与时间对齐的单位，不要把 Latin word count、WER 的默认空格切词直接套到中文/中英混排。
- `use_itn=True` 对标点、数字等有实际影响；对于 16iswatchingvideo 的事实抽取，建议同时保留模型原文与 ITN 后文本（如果引擎提供），至少记录 `use_itn` 开关，因为“50”与“五十”、日期格式、货币符号会影响引用和检索。不要把 ITN 后的文本伪装成逐字原话。

### 2.10 许可证落地表（实现时逐项核对）

| 项目 | 代码/工具许可 | 模型/权重许可提醒 |
|---|---|---|
| faster-whisper | MIT | 搭配的 Whisper 权重 MIT（来源 15） |
| whisper.cpp | MIT | 各 ggml 模型分别核对来源与条款 |
| WhisperX | BSD-2-Clause | pyannote community-1 为 CC-BY-4.0 且 gated；wav2vec2 对齐模型也要查模型卡 |
| whisper-timestamped | **AGPL-3.0** | 还使用 GPL v3 的 dtw-python；避免不明合规时复制 |
| stable-ts | MIT | 依赖模型另行核对；项目开发已暂停 |
| FunASR | MIT | README 明示预训练权重单独授权，不能默认 MIT |
| SenseVoice | MIT（代码） | SenseVoiceSmall 权重：FunASR Model OSS License v1.1，有商用与署名条件 |
| Silero VAD | MIT（LICENSE；README 徽章 alt 文字有冲突） | 固定 commit/模型文件并保留许可文件 |
| pyannote.audio | MIT | community-1 权重 CC-BY-4.0、HF gated |
| sherpa-onnx | Apache-2.0 | 各 ONNX 模型单独核对；模型卡常是不同上游许可 |
| Subtitle Edit | MIT（主仓库 LICENSE） | 第三方组件另查；GUI 工具不进自动证据层 |
| whisper_streaming | MIT | 已进入维护/替代阶段；迁移 SimulStreaming 时要重核许可 |
| SageAttention | Apache-2.0 | 无模型权重；硬件/运行栈限制是主要风险 |
| OpenAI Whisper | MIT（代码与模型权重） | 这是最省心的一组，但仍要记录版本与语言设置 |
| FFmpeg | LGPL-2.1+；启用 GPL 部件时 GPLv2+ | 发行二进制/动态链接与源代码义务按官方 legal 页核对；文档页无单独许可 |

> 许可证不是质量结论，也不构成法律意见。若本技能要公开发布，建议技能正文只写“调用哪个命令/接口”，不要复制 AGPL 源码；所有模型下载都保留模型名、版本、来源和 LICENSE。

---

## 3. Top 7 可直接落地的设计决定

1. **把“证据层”定为主产物，字幕只是投影。** 先产出可审计的 `transcript.json`（段级原文+源+时间+引擎/模型+语言+异常信号），再由它派生 SRT/VTT；字幕规则只改显示层，所有自动修复留 diff/log。这是防“润色改事实”的最低成本保险。
2. **平台字幕与 ASR 都是带来源的候选，不是主/备关系。** 未知来源一律按低可信处理；自动字幕、手动字幕、翻译字幕分别记录。按语音窗口比较覆盖率、时间合理性和证据一致性，冲突保留两个候选；绝不从未知来源自动选“更顺”的那份。
3. **通用多语种默认 faster-whisper，中文/粤语/中英混合把 SenseVoiceSmall 作为优先挑战者。** `faster-whisper` 负责最广语言覆盖、词级时间和批处理；`SenseVoiceSmall` 用 FSMN-VAD、批处理与 `use_itn` 做中文场景对照。以自建验收集（含口音、音乐、数字、专名）决定 primary，不按 README 宣传切换。无 Python / 单文件部署才升级 `whisper.cpp` 或 `sherpa-onnx` 为主路径。
4. **VAD Cut & Merge 取代固定切块与纯静音阈值。** 16 kHz mono；Silero 默认 `0.5/250 ms/100 ms/30 ms` 仅作为初值；强制设置 `max_speech_duration_s`（初值 25–28 s，小于模型 30 s 窗口），在静音处优先切，加 1–2 s overlap 并用边界精确重叠去重；保留 chunk 映射和 raw 输出。FFmpeg `silencedetect` 只用于诊断，不负责语义切分。
5. **离线长音频默认关闭 `condition_on_previous_text`，原始信号全部留存。** 对 chunk 独立解码，记录 `avg_logprob`、`compression_ratio`、`no_speech_prob`、VAD、语言、词级异常；可疑块重解并标记，不自动替模型补句或删句。仅“时间上相邻、规范化 token 精确后缀–前缀匹配”的窗口重叠允许自动去重；真正的重复强调、口吃和演讲复述只标记并复核。
6. **质量验收采用“硬结构 + 软可读性 + 证据可信”三层闸门，并做分层人工抽检。** 硬错误（时间/顺序/字段/来源混写）阻断；可读性错误默认 warning；VAD 未覆盖、静音出文本、n-gram 复读、跨源冲突、低信号词全部进入复核队列。验收指标除 CER/WER 外，必须有人名/数字/日期/否定词/引用的关键事实召回抽样；至少覆盖静音音乐、快语速、口音、多人重叠和中英混合层。
7. **性能只认可复现的端到端 RTF，先优化批处理再考虑并发。** 记录 warmup、模型 revision、硬件、线程、batch、VAD/标点/diarization/ITN 开关、计时边界，3 次取 median；faster-whisper 的 batch 速度提升伴随显存上升，CPU 上的多 worker 往往互相争核。SageAttention 不进入 v1；不把 70×/340× 等不同基准宣传数写进本技能承诺。

---

## 4. 不要照搬的 3 个反模式

### 反模式 1：把平均 WER 低、置信度高当成“事实正确”

WER/CER 会稀释少数但致命的错误：人名拼错、金额/日期/否定被改、整句幻觉。Careless Whisper 的 1% 整句幻觉以及非语音占比高人群的风险说明，平均指标无法揭示“可读却不存在”的句子；Subtitle Edit 的规则也只检查格式/可读性，不检查事实。**反模式做法**：全片跑一次 ASR，看没有“低置信度”就发布。**可落地替代**：分层人工抽检，按关键事实逐项核对；对静音/音乐、专名/数字、跨源冲突单列风险队列；任何自动统计只作排序信号，不作真实性证明。

### 反模式 2：把字幕“清洗”当成文本后处理，自动删重复、自动补句、自动润色

stable-ts 的 `remove_repetition`、`fill_in_gaps` 是方便的工具，但适合“人审后的剪辑”，不适合默认的无监督证据管道：连续重复可能是强调，填空可能是另一来源的改写，自动标点/ITN 会改变引语形式。反模式是“先删到干净，再分析”。**可落地替代**：保留 raw；只自动处理窗口边界的精确重叠；段内复读、低概率、静音出文本全部只标记并重跑该块；字幕层拆分/合并不改证据文本，并为每次变更记日志。

### 反模式 3：为了“最快最准”堆开箱即用的大杂烩

把 WhisperX + whisper-timestamped + pyannote + SenseVoice + SageAttention 全部拼进 v1，看起来每个都强，实际却是：许可证相互牵连（AGPL/GPL、gated 模型），依赖和显存/硬件要求叠加，部分功能并非 ASR 路径可直接替换（SageAttention 与 CTranslate2/GGML/ONNX 不同栈），还引入过多失败点。**可落地替代**：v1 只接一个默认主引擎 + 一个挑战者，VAD 只接一条已验证链路；说话人分离和强制对齐按需开启；引擎替换用统一适配层和契约测试；性能改进先用批处理/量化/线程，只有在同域 benchmark 证明端到端收益后才引入注意力内核或额外运行时。

---

## 5. 一句话的“专家盲区”

真正该盯的是**非语音区/音乐/片尾 BGM 上的假字幕**，而不是平均 WER：这些片段里没有对话，VAD 与 ASR 的失误都可能产生“最像人写的句子”，还容易被平台自动字幕的歌词/翻译污染。把它们单独切片抽听，通常比再加一个模型更快发现系统性问题。
