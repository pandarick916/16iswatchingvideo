# Local speech, subtitles and timing

## Inputs and priority

`--asr auto` runs locally in this order:

1. `--subtitle-file` supplied by the user (SRT, VTT or ASS).
2. Timed platform captions: human-labelled captions before automatic captions.
3. Local faster-whisper when installed.
4. Local `whisper` CLI when installed.

There is no cloud ASR, no API key path and no remote fallback. If no local backend is available, the stage returns `status: pending`, `action_required: install_local_asr` and exits 3. Install faster-whisper or Whisper CLI, or pass `--asr none`.

## faster-whisper

```bash
python scripts/download_video.py "demo.mp4" --asr faster-whisper --asr-model small --asr-language Chinese
```

- Default model: `small`; any CTranslate2/Whisper model name may be passed.
- Uses Silero VAD (`min_silence_duration_ms=500`, `speech_pad_ms=200`), disables `condition_on_previous_text`, uses beam size 5, temperature fallback and word timestamps.
- Language names such as `Chinese`, `English`, `Japanese` map to codes (`zh`, `en`, `ja`).
- `WATCH16_ASR_DEVICE` defaults to `auto`; if CUDA libraries fail to load during transcription, it retries on `cpu` / `int8`.
- `WATCH16_ASR_COMPUTE_TYPE`, `WATCH16_ASR_MODEL_DIR` and `WATCH16_ASR_LOCAL_ONLY` are optional overrides.
- Output: `transcript.txt`, `transcript.segments.jsonl`, `transcript.faster-whisper.json`. Each segment may carry a `words` array.

## Whisper CLI

- Requires an installed `whisper` executable; writes `transcript.whisper.json`.
- Use `--asr whisper`; `--asr auto` uses it only if faster-whisper is unavailable.
- Same normalized segment writer as the other local backend.

## Subtitle formats

- Platform captions from extractor metadata can be SRT, WebVTT, JSON or JSON3.
- `normalize_timed_text` strips markup, decodes HTML entities and rejects non-positive or non-finite ranges.
- `normalize_ass` reads `[Events]` Dialogue lines, strips override tags and converts `\N` to spaces.
- `import_subtitle_file` writes `local_subtitles.json`; malformed or empty input is a hard error (exit 2 before other work).
- The normalized timeline is `transcript.segments.jsonl`; `transcript.txt` is the convenience projection.

## Caching and invalidation

- Cache identity includes source fingerprint, backend, model, language, prompt, duration limit, local backend availability and schema version.
- Artifact hashes are verified before reuse; missing or corrupted artifacts force reprocessing.
- `--force-reprocess` bypasses the ASR result cache.
- A failed or pending speech track is reported honestly and never labelled complete.

## Quality rules

- Automatic captions and ASR are both error-prone; record the source and precision.
- Do not fabricate word timestamps. If only segment-level text exists, say so in the Markdown and warnings.
- Keep raw engine output for audit; downstream consumers should treat `transcript.segments.jsonl` as canonical.
