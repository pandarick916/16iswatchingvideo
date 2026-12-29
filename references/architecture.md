# Architecture of 16iswatchingvideo

## One-line model

**Acquire → local speech → local keyframes → plain-text handoff**, with every stage producing auditable local artifacts.

## Stage graph

```text
source
  └─ provider routing / local file
       └─ media + metadata + platform captions
            ├─ speech: subtitle file / platform captions / local faster-whisper / local whisper CLI
            └─ frames: scene + interval candidates -> quality check -> frames/*.jpg
                 └─ multimodal_transcript.md + structured JSONL evidence
```

`scripts/download_video.py` is the composition root. Capabilities live in:

- `scripts/asr.py`: local speech engines and segment normalization.
- `scripts/subtitles.py`: platform/local subtitle parsing and normalization.
- `scripts/providers/`: source routing, shared yt-dlp engine and platform routes.
- `scripts/vision/frame_sampler.py`, `frame_quality.py`, `cache.py`: local keyframe sampling, quality scoring and content-aware cache.
- `scripts/settings.py`: config directory ownership.
- `scripts/doctor.py`: environment contract.
- `scripts/text_renderer.py`: final Markdown projection.
- `scripts/artifact_metadata.py`: portability and redaction.

## Invariants

1. **Evidence is separate from display.** JSONL segment/frame records are canonical; Markdown is a readable projection.
2. **No cloud model calls.** No audio or frames leave the machine via this skill.
3. **Timestamps are never invented.** Missing speech precision is recorded; segment-level timing is not presented as word alignment.
4. **Cache entries are integrity-checked.** Result envelopes carry SHA-256; source fingerprints guard derived artifacts.
5. **Failed stages are explicit.** `pending`, `partial`, `failed`, `skipped` are distinct states.
6. **Local-first by default.** Keyframes are extracted locally unless `--no-frames`; no keys are needed.
7. **Secrets are values, not content.** Plans, metadata, logs and caches omit keys, cookies and signed URLs.
8. **Progressive disclosure.** SKILL.md carries the operating contract; deep details are in references.

## Deliberately not implemented

- Cloud ASR / cloud vision — removed by design.
- Local OCR and OCR-diff indexing for near-static UI screens.
- Perceptual-hash image deduplication.
- Audio diarization and forced alignment.
- Clean-room URL SSRF validation for untrusted automation inputs.

## Verification surface

- Unit/regression: `python -m unittest discover -s tests -v` (26 tests).
- Environment: `python scripts/download_video.py --doctor`.
- Local end-to-end: synthetic video; real speech clip with local faster-whisper.
- Public repo provenance audit: see `docs/ORIGINALITY.md` in the GitHub repository.

No cloud provider calls exist in the test suite or runtime.
