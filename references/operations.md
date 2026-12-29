# CLI, artifacts, states, and verification

## Environment check

```bash
python scripts/download_video.py --doctor
```

Returns JSON with Python version, ffmpeg/ffprobe/yt-dlp/whisper-cli paths and versions, optional package versions, config directory and platform. Exit 0 means the core local workflow prerequisites are present. It prints no credentials.

## Flags

```text
--output-dir DIR
--download-quality 1080p|720p|480p|best
--metadata-only
--force-redownload
--force-reprocess
--subtitle-file PATH
--no-platform-subtitles
--asr auto|faster-whisper|whisper|none
--asr-model NAME
--asr-language NAME
--asr-prompt TEXT
--asr-max-seconds SECONDS
--no-frames
--frame-interval SECONDS
--max-frames N
--scene-threshold 0.05-0.95
--ratio QUALITY
--no-yt-dlp-fallback
--local-caption TEXT
--local-author TEXT
--doctor
```

There are no cloud-provider flags, no upload-confirmation flags and no API-key options.

## Artifact map

| File | Meaning |
|---|---|
| `video.mp4` | Downloaded media, if applicable |
| `post_caption.txt` | Platform title/description or user-supplied local caption |
| `metadata.json` | Normalized, sanitized metadata, stage statuses, media probe |
| `audio.m4a` | Extracted 16 kHz mono audio with manifest |
| `transcript.txt` | Plain text projection |
| `transcript.segments.jsonl` | Canonical timed speech evidence; optional `words` array |
| `platform_subtitles.json` / `local_subtitles.json` | Normalized timed captions |
| `transcript.faster-whisper.json` / `transcript.whisper.json` | Raw local engine output |
| `frames.jsonl` + `frames/` | Keyframe metadata including quality and refinement |
| `timings.json` | Wall-clock stage timings |
| `multimodal_transcript.md` | Final local handoff text |

## Status and exit code

- `done`: requested stage completed.
- `partial`: useful artifacts exist, but a requested stage is pending or incomplete.
- `failed`: a requested stage could not produce usable output.
- `skipped`: disabled or not applicable.
- `pending`: a local prerequisite is missing (for example no ASR backend installed).

Exit codes:

- `0`: done, skipped, or metadata-only.
- `1`: a requested stage failed.
- `2`: invalid arguments, missing/invalid local input.
- `3`: partial or pending requested processing.

## Tests

```bash
cd <skill-directory>
python -m unittest discover -s tests -v
```

The suite covers cache integrity, SRT/VTT/ASS parsing, local ASR normalization, frame quality scoring, metadata redaction, config paths, provider registry, CLI/doctor and local end-to-end runs with real ffmpeg. It uses no cloud calls.

## Troubleshooting

- **Subtitle file rejected**: only `.srt`, `.vtt`, `.ass`; must contain at least one valid timed cue.
- **ASR pending `install_local_asr`**: install `faster-whisper` or the `whisper` CLI, or use `--asr none`.
- **faster-whisper CUDA error**: default `auto` retries CPU/int8; to force it, set `WATCH16_ASR_DEVICE=cpu` and `WATCH16_ASR_COMPUTE_TYPE=int8`.
- **No keyframes**: check `--no-frames` was not passed; inspect `frames.status` and errors.
- **Stale ASR cache**: use `--force-reprocess`.
