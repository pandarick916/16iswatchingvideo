# Visual evidence and clip selection

## Modes

| Mode | Upload payload | Notes |
|---|---|---|
| `keyframes` | JPEG frames at scene/interval candidates | Cheapest; quality-checked; may miss motion |
| `full-video` | 720p H.264 proxy, continuous chunks up to 10 minutes | Full coverage; more tokens; compression can hide tiny text |
| `agent-clips` | First a timed transcript/caption/scene index, then bounded clips | Recommended; requires two consent stages interactively |

In an interactive terminal, omitting `--vision-mode` shows the three choices and recommends `agent-clips`. In automation, specify it or exit 2. `--metadata-only` and `--vision none` are exempt.

## Keyframes

- Scene candidates come from `ffmpeg` scene scores at 384 px / 4 fps; interval candidates fill coverage gaps.
- Nearby timestamps are merged; the final set is uniformly capped by `--vision-max-frames`.
- If Pillow/NumPy are available, each chosen frame gets a no-reference score combining sharpness, contrast, and exposure. A poor primary is compared with two nearby timestamps; a better alternative replaces it and the real timestamp is recorded.
- Low-quality frames are not silently dropped; metrics and `refined_for_quality` are stored in `frames.jsonl`.
- Keyframe image analysis is currently not checkpointed; `--force-reprocess` affects other stages.

## Agent clips

1. The selection stage receives timestamped transcript JSON, caption, duration, and scene timestamps.
2. Transcript segments are serialized with numeric milliseconds so the model does not convert formatted clocks.
3. The model returns JSON clips with `start_ms`, `end_ms`, `reason`, `evidence`, `priority`.
4. Invalid, non-finite, out-of-range, or empty ranges are rejected or clamped; padding, minimum duration, merging, splitting, candidate cap, and optional total-duration budget are deterministic.
5. Candidate intervals are capped before splitting; execution chunks are not dropped merely because a long interval splits.
6. Opening/ending sentinels do not consume ordinary candidate slots.
7. If the full selection prompt exceeds 30,000 characters, the transcript is split into bounded windows (about 12,000 characters of text per window), selected separately, clamped to each window, then merged by the same deterministic rules. The method is recorded as `agent-hierarchical`.
8. When timestamped speech is absent, local scene changes plus opening/ending sentinels provide the fallback; it is recorded as `scene-fallback` and never presented as model selection.

Selected clips keep AAC audio when the source has audio. Prepared clip size and duration are written to `vision_plan.json` before the second cloud confirmation.

## Native video

- `full-video`: a short source uses `vision/full-video-proxy.mp4` (at most 1280×720, 12 encoded fps, H.264/AAC); a long source is cut into continuous chunks up to `--vision-max-clip-seconds` (default 600 s).
- `agent-clips`: only selected ranges are cut; then chunks are processed with bounded concurrency (CLI default 4).
- Local safety cap for a complete-video proxy is 480 MB. Provider limits are checked separately: Doubao Files API 512 MB; LongCat 100 MB per video and under 3600 s.
- Doubao provider-side sampling is controlled by `--vision-video-fps` (default 0.5). LongCat chooses its own sampling; this flag does not apply.
- Native-video results are checkpointed per chunk; output is merged in source order.
- A completed response with invalid timestamps is re-observed at most once using the same uploaded file and explicit relative bounds; timestamps are never clamped into a fake success.

## Providers

### Doubao / Volcano Ark

- Responses endpoint: `https://ark.cn-beijing.volces.com/api/v3/responses`; Files endpoint: `https://ark.cn-beijing.volces.com/api/v3/files`.
- Credential: `ARK_API_KEY`.
- Image/text model default: `doubao-seed-evolving`; native-video model default: the same, overridable with `--vision-video-model` or `DOUBAO_VIDEO_MODEL`.
- Files upload uses `purpose=user_data`, waits for `active`, then sends `input_video + file_id`; cleanup is attempted in `finally`.
- The file ID and credential never enter cached normalized results.

### LongCat

- OpenAI-compatible endpoint: `https://api.longcat.ai/openai/v1/chat/completions`; credential `LONGCAT_API_KEY`.
- Images are Base64 data URLs; default four images per request.
- Video input requires a reachable HTTPS URL. Prepared MP4 clips are uploaded to `https://uguu.se/upload` and sent as `video_url`.
- Uguu is public temporary hosting: anyone with the link can access it until automatic deletion (about 3 hours); early deletion is not available. Do not use this path for confidential, private, personal, unpublished, or access-controlled material.
- In non-interactive runs, require both `--confirm-cloud-upload` and `--confirm-public-upload` for LongCat video modes.

## Prompts and profiles

Profiles: `knowledge`, `tech`, `vlog`, `mv`, `short-video`.

- Native-video prompts ask for operation/shot-level evidence: buttons, parameters, filenames, visible commands, before/after states.
- Speech alone is not presented as visible fact; unreadable text must not be guessed.
- `--vision-prompt` adds extra focus; it is included in the upload plan.
- `--vision-thinking disabled|auto|enabled` controls Doubao reasoning for selection/native video. It does not change keyframe image requests. LongCat ignores it.

## Costs and failure states

- Per-chunk cost is visible in progress output and checkpoints; no exact price is hard-coded.
- Ten minutes is a configurable processing ceiling, not a proven accuracy threshold. Dense recordings may need smaller chunks.
- `done` means the requested stage produced usable output; `partial` means some useful output exists but a backend/batch failed; `planned` means local artifacts and a plan exist with no provider request; `skipped` means disabled by the user or not applicable; `failed` means no usable output.
- Never infer success from file presence alone.
