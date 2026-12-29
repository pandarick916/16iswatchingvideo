# CLI, artifacts, states, and verification

## Environment check

```bash
python scripts/download_video.py --doctor
```

Returns JSON with Python version, ffmpeg/ffprobe/yt-dlp/whisper-cli paths and versions, optional package versions, boolean key presence (never values), config directory, and platform. Exit 0 means the core workflow prerequisites are present.

## Important flags

```text
--output-dir DIR
--download-quality 1080p|720p|480p|best
--metadata-only
--force-redownload
--force-reprocess
--subtitle-file PATH
--no-platform-subtitles
--asr auto|siliconflow|faster-whisper|whisper|none
--asr-model NAME
--asr-language NAME
--asr-prompt TEXT
--asr-max-seconds SECONDS
--asr-chunk-seconds SECONDS
--asr-concurrency 1-4
--allow-local-asr-fallback
--vision auto|doubao|longcat|none
--vision-mode keyframes|full-video|agent-clips
--vision-plan-only
--confirm-cloud-upload
--confirm-public-upload
--vision-model NAME
--vision-video-model NAME
--vision-video-fps 0.2-5
--vision-thinking disabled|auto|enabled
--profile knowledge|tech|vlog|mv|short-video
--vision-frame-interval SECONDS
--vision-max-frames N
--vision-scene-threshold 0.05-0.95
--vision-batch-size N
--vision-prompt TEXT
--vision-max-clips N
--vision-max-clip-seconds SECONDS
--vision-max-total-clip-seconds SECONDS
--vision-concurrency 1-4
--vision-clip-padding-seconds SECONDS
--ratio QUALITY
--no-yt-dlp-fallback
--local-caption TEXT
--local-author TEXT
--doctor
```

## Artifact map

| File | Meaning |
|---|---|
| `video.mp4` | Downloaded media, if applicable |
| `post_caption.txt` | Platform title/description or user-supplied local caption |
| `metadata.json` | Normalized, sanitized metadata, stage statuses, media probe |
| `audio.mp3` / `audio.m4a` | Extracted 16 kHz mono audio with manifest |
| `transcript.txt` | Plain text projection |
| `transcript.segments.jsonl` | Canonical timed evidence; optional `words` array |
| `platform_subtitles.json` / `local_subtitles.json` | Normalized timed captions |
| `transcript.faster-whisper.json` / `.whisper.json` / `.siliconflow.json` | Raw engine output |
| `frames.jsonl` + `frames/` | Keyframe metadata including quality and refinement |
| `visual_notes.jsonl` | Normalized visible observations |
| `vision_plan.json` | Exact upload plan and status |
| `vision_selection_plan.json` | First-stage Agent selection plan |
| `clip_selection.json` | Validated clips, reasons, warnings |
| `vision/*.manifest.json` | Source fingerprint + encoding identity for safe reuse |
| `timings.json` | Wall-clock stage timings |
| `multimodal_transcript.md` | Final handoff text |

## Status and exit code

- `done`: requested stage completed.
- `planned`: local artifacts/upload plan created; no provider request.
- `partial`: useful artifacts exist, but a backend or batch was unavailable.
- `failed`: a requested stage could not produce usable output.
- `skipped`: disabled or not applicable.
- Overall status is failed if any requested stage failed; partial if any stage is partial/pending; planned if any planned; skipped if only skipped; otherwise done.

Exit codes:

- `0`: done, planned, or skipped.
- `1`: a requested stage failed.
- `2`: invalid arguments, missing/invalid local input, or interaction failure.
- `3`: partial/pending requested processing.

## Tests

```bash
cd <skill-directory>
python -m unittest discover -s tests -v
```

The suite is offline by default except for local ffmpeg processing. It covers:

- cache integrity and tamper detection;
- SRT/VTT/ASS parsing and local subtitle ingestion;
- range validation, padding, merging, splitting, budget, hierarchy;
- ASR model defaults and word normalization;
- renderer intervals and gap reporting;
- public-hosting consent gate;
- metadata redaction and config paths;
- retry floor/cap behavior and frame quality scoring;
- provider registry precedence;
- CLI/doctor contract;
- local end-to-end runs for `--asr none --vision none`, `--subtitle-file`, and `--vision-plan-only`.

## Operational troubleshooting

- **Subtitle file rejected**: only `.srt`, `.vtt`, `.ass`; must contain at least one valid timed cue.
- **LongCat video refuses to start**: pass `--confirm-public-upload` in addition to `--confirm-cloud-upload` in automation.
- **faster-whisper CUDA error**: default `auto` retries CPU/int8; to force it, set `WATCH16_ASR_DEVICE=cpu` and `WATCH16_ASR_COMPUTE_TYPE=int8`.
- **No local ASR silently selected**: expected. Use explicit `--asr` or `--allow-local-asr-fallback`.
- **Long transcript latency**: hierarchical selection increases API calls; inspect `selection_method` and `vision_selection_plan.json`.
- **Stale cache**: use `--force-reprocess`; compare `timings.json` and `metadata.json` status.
- **Duplicate skill ids**: remove the legacy copy from the provider root so only `16iswatchingvideo` is discovered.
