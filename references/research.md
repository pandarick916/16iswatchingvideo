# Research basis

On 2026-12-29, five parallel open-source research tracks examined the existing media workflow. They produced **120 unique primary URLs** (122 primary entries before cross-report deduplication) across:

- acquisition and platform adapters (18 sources);
- subtitles, ASR, and speech preprocessing (22);
- keyframes, scenes, OCR, and visual understanding (26);
- long-video orchestration and evaluation (24);
- reliability, security, licensing, and skill architecture (30).

The full reports are under `references/research/`:

- `01-acquire.md`
- `02-asr.md`
- `03-vision.md`
- `04-orchestrate.md`
- `05-robust.md`

The reports list URLs, licenses when verifiable, concrete mechanisms worth borrowing, applicability, and limitations. `web_search` returned 401 during the research session, so the researchers used direct `web_fetch` reads of official pages; each card records that boundary rather than pretending to have used search ranking.

## Adopted in this pass

| Research signal | Implementation |
|---|---|
| faster-whisper as local default candidate; VAD and word timing reduce hallucination and improve precision | New `faster-whisper` backend with VAD, temperature fallback, word timestamps, CPU fallback |
| Keep evidence layer separate from display | JSON/Segments/JSONL remain canonical; Markdown is a projection |
| Retry must respect Retry-After and use bounded jitter | `retry_utils.py` integrated into provider clients and ASR chunk retries |
| Long context should be split and reduced deterministically | Hierarchical Agent selection above 30k prompt chars |
| Uploads are separate recipients and must be explicitly consented | Separate `--confirm-public-upload` for LongCat/Uguu video |
| Progressive disclosure for skills | Slim SKILL.md + focused references |
| Quality gates before spending vision tokens | Keyframe sharpness/contrast/exposure scoring with nearby-frame refinement |
| Preserve provenance per source and precision | Model, language, backend, chunk/word precision, artifact hashes |
| Fail closed and label incomplete states | `pending/partial/failed/planned` statuses + exit codes |

## Researched but not adopted in this pass

- **Local OCR / OCR-diff indexing** (RapidOCR/PaddleOCR): the highest-value next addition for screen recordings where layout stays constant but a number changes; requires a model/runtime choice and a text-difference benchmark.
- **TransNetV2 / PySceneDetect adaptive scene detection**: stronger hard-cut detection than ffmpeg heuristics, but adds model/runtime weight; current ffmpeg baseline is retained.
- **Perceptual-hash dedup** for keyframes: useful only when bounded by scene/time and paired with OCR difference; otherwise it can delete meaningful near-identical UI states.
- **Diarization / word-level forced alignment**: speaker labels are not part of the current output contract; faster-whisper word timing covers many cases without extra gated models.
- **Tree/agentic video retrieval**: a downstream query-time concern; this skill currently produces the evidence substrate.
- **Full download archive with ETag/If-Range**: yt-dlp's `.part` continuation remains the primary path; a skill-owned download manifest is a larger change.
- **Strict URL SSRF validation**: the CLI generally receives a local user's URL, but untrusted automation input should add parse-then-IP checks before this is exposed as a service.

## License cautions recorded

- faster-whisper code: MIT; Whisper weights have their own upstream terms.
- whisper.cpp: MIT.
- WhisperX: BSD-2-Clause; pyannote models carry separate terms.
- whisper-timestamped: AGPL-3.0; not copied into this skill.
- SenseVoice: code MIT; model weights have a separate FunASR model license and attribution conditions.
- Surya: code Apache-2.0 but weights Modified OpenRAIL-M; not adopted.
- Some video-understanding projects are research-only or non-commercial; not copied.

This is engineering research, not legal advice.
