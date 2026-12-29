# Local keyframe extraction

Keyframes are extracted entirely on the local machine. No vision model is called.

## Sampling

- `ffprobe` determines the video duration.
- `ffmpeg` finds scene-change timestamps at 320 px / 2 fps and the configured scene threshold.
- Fixed-interval points cover the rest of the timeline.
- Candidates closer than 0.75 seconds are merged; the final set is uniformly capped by `--max-frames`.
- Each selected timestamp is extracted to `frames/kf-0001-<timestamp>.jpg` (max width 1280).

## Quality check

When Pillow and NumPy are available, each frame receives a 0–1 score combining:

- sharpness (Laplacian variance),
- contrast (grayscale standard deviation),
- exposure (distance of mean luminance from mid-gray).

A primary frame scoring below the quality floor triggers two nearby timestamp attempts (`interval / 3`, capped at 2 seconds). A better candidate replaces the image only when its score improves by at least 0.05. The frame record keeps the **actual** timestamp, quality metrics and `refined_for_quality`.

`frames.jsonl` records: `id`, `index`, `timestamp_ms`, `timestamp_seconds`, `path`, `sampling_reason`, `quality`, `refined_for_quality`.

## Flags

```text
--no-frames                 skip keyframe extraction entirely
--frame-interval SECONDS    fallback interval (default 10)
--max-frames N              maximum frames kept (default 24)
--scene-threshold 0.05-0.95 ffmpeg scene threshold (default 0.32)
```

By default a non-metadata run extracts keyframes. Metadata-only runs skip them. Keyframes are regenerated on each normal run; `--force-reprocess` only affects ASR result caches.

## Limits

- Keyframes are sparse coverage, not a shot inventory or frame-by-frame understanding.
- Fast motion, short overlays and tiny screen text can be missed between samples.
- Scene detection is a pixel signal, not semantic importance.
- An optional local OCR pass is on the roadmap; it is not implemented yet.
