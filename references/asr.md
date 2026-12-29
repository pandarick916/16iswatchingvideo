# Speech, subtitles, and timing

## Inputs and priority

`--asr auto` chooses:

1. `--subtitle-file` supplied by the user (SRT/VTT/ASS; local parse).
2. Timed platform captions: human-labelled `subtitles` before `automatic_captions`; language matching avoids unrelated substitutions.
3. SiliconFlow when `SILICONFLOW_API_KEY` is present.
4. Only if `--allow-local-asr-fallback` is explicitly passed: local faster-whisper (preferred when installed), then local `whisper` CLI.

If no backend is available, the CLI returns `status: pending`, `action_required: choose_asr_backend`, and exits 3. The agent must ask the user to choose a SiliconFlow key, local faster-whisper, or local Whisper CLI, then resume with the same output directory.

## Backends

### faster-whisper

```bash
python scripts/download_video.py "demo.mp4" --asr faster-whisper --asr-model small --asr-language Chinese
```

- Default model: `small`; any CTranslate2/Whisper model name may be passed.
- Uses Silero VAD (`min_silence_duration_ms=500`, `speech_pad_ms=200`), disables `condition_on_previous_text`, uses beam size 5, temperature fallback, and word timestamps.
- Language names such as `Chinese`, `English`, `Japanese` are mapped to codes (`zh`, `en`, `ja`).
- `WATCH16_ASR_DEVICE` defaults to `auto`; if CUDA libraries fail to load during transcription, it retries on `cpu` / `int8`.
- `WATCH16_ASR_COMPUTE_TYPE`, `WATCH16_ASR_MODEL_DIR`, and `WATCH16_ASR_LOCAL_ONLY` are optional overrides.
- Output: `transcript.txt`, `transcript.segments.jsonl`, `transcript.faster-whisper.json`. Each segment may carry a `words` array.

### SiliconFlow

- Model alias `base`/`auto` maps to `FunAudioLLM/SenseVoiceSmall`.
- Default chunk size is 60 seconds; chunks are cut near detected silences where possible. All audio time is preserved; failures do not silently drop time.
- Up to four concurrent requests; results are merged in source order.
- Cloud responses provide text, so parallel chunks are labelled `timestamp_precision: chunk`. A chunk range is not sentence-level alignment and must not be presented as word timing.
- Successful chunks are checkpointed; reruns reuse them.

Persistent key file:

```text
~/.config/16iswatchingvideo/env
```

`WATCH16_CONFIG_DIR` overrides the config base. The file must be readable only by the owner where POSIX permissions apply. The loader reads only a literal `SILICONFLOW_API_KEY=...` assignment; it never sources shell code. Do not copy this file into the skill, logs, or repository.

### Whisper CLI

- Requires an installed `whisper` executable; writes `transcript.whisper.json`.
- No implicit local fallback: pass `--asr whisper` or `--allow-local-asr-fallback`.
- Long audio uses the same extraction and normalized segment writer as other backends.

## Subtitle formats

- Platform captions from yt-dlp metadata can be SRT, WebVTT, JSON, or JSON3.
- `normalize_timed_text` strips markup, decodes HTML entities, and rejects non-positive or non-finite ranges.
- `normalize_ass` reads `[Events]` Dialogue lines, strips override tags, and converts `\N` to spaces.
- `import_subtitle_file` writes `local_subtitles.json`; malformed or empty input is a hard error (exit 2 before cloud work).
- The normalized timeline is `transcript.segments.jsonl`; it is the evidence layer. `transcript.txt` is the convenience projection.

## Caching and invalidation

- Cache identity includes source fingerprint, backend, model, language, prompt, duration limit, cloud availability, local backend availability, chunk settings, and schema version.
- Artifact hashes are verified before reuse; missing or corrupted artifacts force reprocessing.
- `--force-reprocess` bypasses these result caches.
- A failed or pending speech track is reported honestly and is never labelled complete.

## Quality rules

- Automatic captions and ASR are both error-prone; record the source and precision.
- Do not fabricate word timestamps. If only chunk-level text exists, say so in the Markdown and warnings.
- Keep raw engine output for audit; downstream consumers should treat `transcript.segments.jsonl` as canonical.
