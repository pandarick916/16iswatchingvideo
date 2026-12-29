# Architecture of 16iswatchingvideo

## One-line model

**Acquisition → timed evidence → optional visual evidence → plain-text handoff**, with every stage producing auditable artifacts and every cloud boundary gated by an explicit plan.

## Stage graph

```text
source
  └─ provider detection / local file
       └─ media + metadata + platform captions
            ├─ subtitle file / platform captions / ASR (local or cloud)
            ├─ scene scan (parallel with speech when possible)
            └─ vision mode
                 ├─ keyframes: quality-checked frames
                 ├─ full-video: proxy -> chunks
                 └─ agent-clips: transcript -> selection -> clips -> chunks
                      └─ provider analysis (cached, bounded concurrency)
                           └─ visual_notes.jsonl
                                └─ multimodal_transcript.md
```

`scripts/download_video.py` is the composition root. Independent capabilities live in:

- `scripts/asr.py`, `asr_chunks.py`, `asr_config.py`: speech.
- `scripts/subtitles.py`: platform/local caption normalization.
- `scripts/providers/`: acquisition registry and platform adapters.
- `scripts/vision/`: frame sampling, quality scoring, planning, selection, clipping, provider clients, orchestration.
- `scripts/settings.py`: one owner for private config paths.
- `scripts/retry_utils.py`: Retry-After-aware bounded backoff.
- `scripts/doctor.py`: environment contract.
- `scripts/text_renderer.py`: final Markdown projection.
- `scripts/artifact_metadata.py`: portability and redaction.

## Invariants

1. **Evidence is separate from display.** JSONL segment records and visual notes are canonical; Markdown is a readable projection.
2. **No silent cloud transfer.** A plan with exact payload metadata precedes provider requests. LongCat public hosting has its own consent flag.
3. **Untrusted ranges stay untrusted.** All model-returned ranges are clamped, validated, padded, merged, split, and budgeted deterministically.
4. **Timestamps are never invented.** Missing speech precision is recorded; chunk-level ASR is not presented as word alignment.
5. **Cache entries are integrity-checked.** Result envelopes include SHA-256; source fingerprints guard derived artifacts.
6. **Failed stages are explicit.** `pending`, `partial`, `failed`, `planned`, `skipped` are distinct states.
7. **Local-first by default.** Cloud ASR needs a configured key or explicit local fallback; vision needs an explicit mode and confirmation.
8. **Secrets are values, not content.** Plans, metadata, logs, and caches omit keys, cookies, and signed URLs.
9. **Progressive disclosure.** SKILL.md carries the operating contract; deep provider/API details are in references.

## Deltas from the legacy version

- Renamed and relocated as the standalone skill `16iswatchingvideo`; private config now lives under its own directory.
- Added local faster-whisper with VAD, word timestamps, language aliases, and CPU fallback.
- Added user subtitle ingestion (SRT/VTT/ASS).
- Added generic yt-dlp fallback for other HTTP(S) platforms.
- Added hierarchical selection for long transcripts (bounded prompts, deterministic merge).
- Added a separate public-upload consent gate for LongCat video.
- Added keyframe quality scoring and nearby-frame refinement.
- Added bounded retry backoff respecting Retry-After.
- Added `--doctor`, structural tests, tamper tests, and local end-to-end tests.
- Added large redaction/tests for metadata and errors.

## Deliberately not yet implemented

These are high-value ceiling items from the 120-source research but were not added in this pass because they need dedicated evaluation or heavier dependencies:

- local OCR channel (RapidOCR/PaddleOCR) and OCR-diff event indexing for near-static UI screens;
- image deduplication via perceptual hashes constrained by scene/time;
- audio diarization and forced alignment;
- query-driven evidence retrieval/agentic re-asking (a downstream consumer concern);
- content-addressed download archive with ETag/If-Range verification independent of yt-dlp;
- URL allowlist/SSRF-safe resolver for untrusted automation inputs;
- full JSON Schema validation via a dependency-backed validator.

See `research.md` for the evidence and acceptance ideas behind these.

## Verification surface

- Unit/regression: `python -m unittest discover -s tests -v` (42 tests).
- Environment: `python scripts/download_video.py --doctor`.
- Manual integration already run on this machine:
  - synthetic local video → `--asr none --vision none` → `status: done`;
  - short Chinese speech clip → `--asr faster-whisper --asr-model small` → transcript and word-level timestamps produced;
  - subtitle-file path and keyframe plan-only path covered by tests.

Live Doubao/LongCat/SiliconFlow calls are not exercised by default tests; they need credentials and explicit consent.
