# Research background

The original survey behind this project covered 120 primary sources in five tracks:

- acquisition and platform adapters (18 sources);
- subtitles, ASR and speech preprocessing (22);
- keyframes, scenes, OCR and visual understanding (26);
- long-video orchestration and evaluation (24);
- reliability, security, licensing and skill architecture (30).

The full reports remain in `references/research/` as historical research. The project itself has since been simplified to a **local-only** pipeline: cloud ASR and cloud vision were removed, along with their SDK clients, consent gates and plans. Retained ideas from the research include:

- faster-whisper with VAD and word timing;
- evidence tracks separate from the Markdown projection;
- content-hashed cache envelopes;
- keyframe quality scoring and nearby-frame refinement;
- progressive disclosure for agent skills.

Ideas that remain future local enhancements include local OCR difference indexing, perceptual-hash deduplication, diarization and forced alignment. Cloud provider integrations are intentionally out of scope.

## License notes from the survey

- faster-whisper: MIT; Whisper weights have separate upstream terms.
- whisper.cpp: MIT.
- WhisperX: BSD-2-Clause; pyannote models have separate terms.
- whisper-timestamped: AGPL-3.0 (not used here).
- SenseVoice: code MIT; weights have separate terms (not used here).
- Surya: code Apache-2.0; weights Modified OpenRAIL-M (not used here).

This is engineering background, not legal advice.
