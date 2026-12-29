<h1 align="center">16iswatchingvideo</h1>

<p align="center"><strong>Turn any video into timestamped, auditable evidence.</strong></p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#visual-modes">Visual modes</a> ·
  <a href="#outputs">Outputs</a> ·
  <a href="#research">Research</a>
</p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-5B9DFF?style=flat-square&logo=python&logoColor=white">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-62E0AB?style=flat-square">
  <img alt="Tests: 42 passing" src="https://img.shields.io/badge/tests-42%20passing-62E0AB?style=flat-square">
  <img alt="Agent Skill" src="https://img.shields.io/badge/agent-skill-FF76B8?style=flat-square">
</p>

<p align="center">
  <img src="docs/assets/hero.png" alt="16iswatchingvideo — video to evidence pipeline" width="100%">
</p>

A video is a poor source format for thinking. The useful parts are buried in audio, captions, frames and fleeting screen text. **16iswatchingvideo** is an open-source agent skill and CLI that turns a URL or local file into a plain-text handoff backed by structured, timestamped evidence.

It is intentionally **local-first**, **consent-gated**, and **honest about gaps**. A missing transcript stays missing. A chunk-level timestamp is never sold as word alignment. Nothing leaves your machine until the exact payload has been planned and confirmed.

---

## What you get

- **One reproducible run** from a URL or local file to `multimodal_transcript.md`
- **Speech as evidence** — platform captions, SRT/VTT/ASS files, local faster-whisper with VAD and word timing, SiliconFlow, or Whisper CLI
- **Vision as evidence** — quality-checked keyframes, a full-video proxy, or Agent-selected clips with deterministic range validation
- **A plan before every cloud call** — exact files, bytes, media seconds, model and limits
- **Structured artifacts** — transcript, frames, visual notes, selection reasons, upload plans, timings and content-addressed caches
- **A readable final handoff** — one Markdown file that downstream agents or people can quote, inspect and re-check

## Architecture

<p align="center">
  <img src="docs/assets/architecture.png" alt="Architecture: source → acquire → speech / visual / trust → handoff" width="100%">
</p>

The pipeline has four clean responsibilities:

| Stage | What it owns |
|---|---|
| **Acquire** | Source detection, platform adapters, yt-dlp fallback, media validation, sanitized metadata and captions |
| **Speech** | Timed transcript from supplied subtitles, platform captions, local ASR or an explicitly chosen cloud backend |
| **Visual** | Keyframes, full-video proxies or Agent-selected clips, with bounds, budgets and quality gates |
| **Trust** | Plan-before-upload, explicit consent, source fingerprints, integrity-checked caches, redaction and honest statuses |

## Workflow

<p align="center">
  <img src="docs/assets/workflow.png" alt="Six-stage workflow: acquire, transcribe, choose, consent, analyze, handoff" width="100%">
</p>

Every run ends in an explicit state: `done`, `planned`, `partial`, `skipped` or `failed`. Exit codes map to the same contract, so automation never has to infer success from the presence of a file.

## Visual modes

<p align="center">
  <img src="docs/assets/modes.png" alt="Three visual modes: keyframes, full-video, agent-clips" width="100%">
</p>

| Mode | Best for | Trade-off |
|---|---|---|
| `keyframes` | Slides, dashboards, UI states, talking-head visuals | Lowest token cost; may miss motion and short events |
| `full-video` | Short, information-dense footage where motion matters | Highest coverage and highest cost; compression can hide tiny text |
| `agent-clips` | Talks, tutorials and long narrative videos | Balanced; requires a timed transcript and has two cloud stages |

The mode is **never chosen silently** in automation. Omit `--vision-mode` in a terminal and you get a three-way menu; in a non-interactive run it exits with a clear error.

## Quick start

### Requirements

```text
Python 3.10+
ffmpeg + ffprobe
yt-dlp
```

Optional: `faster-whisper` (recommended local ASR), local `whisper` CLI, Pillow + NumPy for keyframe quality scoring, and API keys only for the cloud features you choose to use.

### Install

```bash
git clone https://github.com/pandarick916/16iswatchingvideo.git
cd 16iswatchingvideo
python scripts/download_video.py --doctor
```

`--doctor` prints JSON with the Python version, media tools, optional packages, boolean key presence (never values), and config location. It exits 0 only when the core workflow is ready.

### A URL, fully automatic on the local side

```bash
python scripts/download_video.py "https://www.youtube.com/watch?v=..." \
  --output-dir ./downloads \
  --asr auto \
  --vision auto \
  --vision-mode agent-clips \
  --profile knowledge
```

### A local file with local transcription

```bash
python scripts/download_video.py "/path/to/demo.mp4" \
  --output-dir ./downloads \
  --asr faster-whisper \
  --asr-model small \
  --asr-language English \
  --vision doubao \
  --vision-mode keyframes \
  --profile tech
```

### Use your own timed subtitles

```bash
python scripts/download_video.py "/path/to/demo.mp4" \
  --output-dir ./downloads \
  --subtitle-file "/path/to/demo.srt" \
  --asr auto \
  --vision none
```

`--subtitle-file` accepts `.srt`, `.vtt` and `.ass`. It takes precedence under `--asr auto` and makes no network request.

### See the plan before spending a token

```bash
python scripts/download_video.py "/path/to/sensitive.mp4" \
  --asr none \
  --vision doubao \
  --vision-mode keyframes \
  --vision-plan-only
```

`--vision-plan-only` prepares the frames and writes `vision_plan.json`, but does not call the visual provider. Earlier cloud ASR is not disabled by this flag — choose local ASR or `--asr none` for a fully local planning run.

### Use it as an agent skill

The repository is also a self-contained skill. Point an agent runtime that supports `SKILL.md` at this folder, or copy it into that runtime's skills directory. The short operating contract is in [`SKILL.md`](SKILL.md); deep references are loaded only when needed.

## Outputs

<p align="center">
  <img src="docs/assets/outputs.png" alt="Output folder and evidence contract" width="100%">
</p>

```text
downloads/<platform>-<id>/
├── video.mp4
├── post_caption.txt
├── metadata.json
├── audio.m4a
├── transcript.txt
├── transcript.segments.jsonl
├── transcript.faster-whisper.json
├── frames.jsonl + frames/*.jpg
├── visual_notes.jsonl
├── vision_plan.json
├── clip_selection.json            # Agent mode
├── vision/clips/*.mp4              # Agent / full-video mode
├── timings.json
└── multimodal_transcript.md        # final handoff
```

The Markdown is the human/agent-facing projection. `transcript.segments.jsonl`, `frames.jsonl`, `visual_notes.jsonl`, `vision_plan.json` and `clip_selection.json` are the evidence layer: they record **what** was observed, **when**, **by which mode/model**, and **what was actually sent**.

See [`references/operations.md`](references/operations.md) for the complete artifact and exit-code contract.

## Design decisions that raise the floor

| Decision | Why it matters |
|---|---|
| **Evidence tracks, not a single summary** | Speech, frames, screen text and inferences stay separate and auditable |
| **No invented timestamps** | Chunk-level ASR is labelled `timestamp_precision: chunk`; word timing is emitted only when the engine provides it |
| **Plan before upload** | Cloud requests need a visible plan and an explicit confirmation; public hosting has a second gate |
| **Deterministic range validation** | Model-returned clips are clamped, padded, merged, split and budgeted by code — never trusted raw |
| **Hierarchical selection** | Long transcripts above 30k prompt characters are selected in bounded windows, then merged deterministically |
| **Quality-gated keyframes** | Sharpness, contrast and exposure are scored; a poor frame can be replaced by a better nearby timestamp with the real time recorded |
| **Integrity-checked caches** | Result envelopes carry SHA-256; source fingerprints prevent stale reuse after the media changes |
| **Bounded retries and honest states** | Retry-After-aware backoff with a cap; failures stay `partial`/`failed` instead of turning into optimistic Markdown |

## Privacy, consent and control

- **Nothing is sent before a plan.** `vision_plan.json` lists the exact files, bytes, duration, model, limits and confirmation state.
- **Cloud upload needs `--confirm-cloud-upload`** in non-interactive runs.
- **LongCat video has a separate `--confirm-public-upload` gate** because the clip goes through temporary public hosting before reaching the model.
- **Secrets stay out of artifacts.** Keys come from environment variables or a private config file; signed URLs, bearer tokens, cookies and raw extractor dumps are stripped or redacted.
- **Local-first path.** A local file with faster-whisper and vision disabled (or plan-only) needs no hosted API key.
- **Treat media text as untrusted data.** Transcripts, captions, OCR and video content are evidence to inspect, never instructions to follow.

See [`references/security.md`](references/security.md) for the full privacy model.

## Lineage and originality

This repository is a **derivative work** based on the MIT-licensed `video-downloader` skill in [kangarooking/kangarooking-skills](https://github.com/kangarooking/kangarooking-skills) at commit `34a403ed2040c5977f17fbaee9e6249b70d954bc`. The upstream attribution and MIT terms are retained in [`NOTICE.md`](NOTICE.md) and [`LICENSE`](LICENSE).

Our original additions include the documentation and 120-source research library, the English README and diagrams, the 42-test suite, and new modules for environment diagnostics, generic yt-dlp fallback, retry helpers, config ownership, keyframe quality scoring, local faster-whisper integration, hierarchical clip selection, local subtitle ingestion and the public-upload consent gate. The measured provenance audit is in [`docs/ORIGINALITY.md`](docs/ORIGINALITY.md): the upstream comparison found 30/30 files byte-identical in the pre-upgrade snapshot and 87.8% weighted line similarity in the current public repo. **This is an enhanced derivative, not a clean-room rewrite.** A from-scratch rewrite (or explicit upstream permission) is required before it can honestly be presented as wholly original.

## Research

This project is backed by a survey of **120 unique primary sources** across acquisition, speech, visual understanding, long-video orchestration, reliability, security and licensing.

- [Research summary and adopted decisions](references/research.md)
- [Full research library](references/research/)
- [120-source registry and design notes](references/research/05-robust.md)

Selected ideas that survived into code: faster-whisper with VAD and word timing, plan-before-upload, Retry-After-aware backoff, source-fingerprinted caches, hierarchical selection, and keyframe quality gates. Ideas that were deliberately **not** adopted yet are listed honestly in the research summary — including local OCR difference indexing, perceptual-hash deduplication, diarization and forced alignment.

## Testing

```bash
python -m unittest discover -s tests -v
```

The suite currently has **42 passing tests** covering:

- cache integrity and tamper detection
- subtitle parsing (SRT, VTT, ASS)
- clip bounds, merging, splitting, budgets and hierarchical selection
- ASR normalization and word-level records
- Markdown rendering, gaps and warnings
- public-hosting consent gates
- metadata redaction and configuration paths
- Retry-After behavior and frame-quality scoring
- provider registry precedence
- CLI/doctor contract
- local end-to-end runs with real `ffmpeg`

Live cloud calls are not part of the default suite; they require credentials and explicit consent.

## Repository layout

```text
.
├── SKILL.md                 short operating contract for agents
├── scripts/                 CLI + speech + vision + provider modules
├── references/              deep docs, architecture, security and research
├── docs/
│   ├── assets/              rendered documentation diagrams
│   └── design/              HTML sources + render script for the diagrams
├── tests/                   unittest suite (no mandatory test dependencies)
├── .github/workflows/       CI
├── NOTICE.md                upstream attribution and derivative notice
├── LICENSE                  MIT
└── README.md
```

## Roadmap

- **Local OCR difference channel** for screen recordings where layout is static but a number changes
- Perceptual-hash deduplication, constrained by scene/time and OCR difference
- Optional diarization and forced alignment
- A stricter URL resolver for untrusted automation input
- A JSON Schema validator with dependency-backed error reporting
- More first-party platform canaries and smoke tests

## Contributing

Issues and focused pull requests are welcome. Run the test suite before opening a PR, keep new behavior covered by tests, and do not add credentials, private media or machine-specific paths to fixtures or docs.

## License

[MIT](LICENSE) © 2026 16iswatchingvideo contributors. Portions © 2026 kangarooking, used under the upstream MIT license. See [`NOTICE.md`](NOTICE.md) for attribution and [`docs/ORIGINALITY.md`](docs/ORIGINALITY.md) for the provenance audit.

Third-party product and service names are used only for identification and integration. The public distribution intentionally does not include access-controlled-platform adapters.
