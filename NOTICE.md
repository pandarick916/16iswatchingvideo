# Notices and attribution

## Upstream base

This repository is a derivative work based on the `video-downloader` skill in
[kangarooking/kangarooking-skills](https://github.com/kangarooking/kangarooking-skills),
at commit `34a403ed2040c5977f17fbaee9e6249b70d954bc` (2026-11-17).

- Upstream author: kangarooking
- Upstream license: MIT, as declared in the upstream repository README
  (“Except where a skill states otherwise, original content in this repository is
  open-sourced under the MIT License”).
- The snapshot compared during this audit matched all 30 files of the upstream
  `video-downloader/` directory byte for byte.

Portions of the code and design remain derived from that MIT-licensed base. The
upstream MIT license terms and attribution apply to those portions. The full MIT
text is in `LICENSE`, with copyright notices for both the upstream base and this
project's contributions retained.

The public distribution excludes the upstream experimental access-controlled-platform
adapter and the files specific to it.

## Original contributions in this repository

- Original documentation, research synthesis, README, diagrams and rendering source
- Original test suite
- New stand-alone modules: environment doctor, generic yt-dlp fallback, retry helpers,
  config path ownership, keyframe quality scoring
- Integration work: local faster-whisper backend, hierarchical long-transcript
  selection, explicit public-upload consent gate, local subtitle ingestion, Windows
  subprocess encoding fixes, and redaction tests

See [`docs/ORIGINALITY.md`](docs/ORIGINALITY.md) for the measured provenance audit.
