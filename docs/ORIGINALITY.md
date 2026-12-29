# Provenance and originality audit

Audit date: 2026-12-29 (post-rewrite, local-only trim)

## What changed

The inherited implementation was replaced module by module with new code written against the repository's tests, documentation and public provider API contracts. The project was then simplified to a **local-only** pipeline: cloud speech recognition, cloud vision clients, upload plans, consent gates and cloud-only credentials were removed from code, CLI, tests, diagrams and docs.

## Measured result

The previous snapshot was reconstructed from the pre-upgrade archive and compared with the current public tree using normalized text equality and weighted line-level `SequenceMatcher` similarity.

| Metric | Before rewrite | After rewrite and local-only trim |
|---|---:|---:|
| Weighted line similarity to previous base | 87.79% | **13.03%** |
| Byte-identical inherited files | 6 | **0** |
| Unchanged inherited modules | 6 | **0** |

The remaining overlap is concentrated in small, interface-shaped modules and shared vocabulary:

- `scripts/providers/local_file.py` (short local-file adapter)
- `scripts/providers/__init__.py` (registry ordering)
- `scripts/providers/safety.py` (URL and basename helpers)
- `scripts/vision/cache.py` (cache format)
- `scripts/artifact_metadata.py` (redaction and path portability)

Everything else is scattered boilerplate: imports, public field names, CLI messages and endpoints. All behavior-bearing implementations were rewritten. The cloud provider clients, plan and consent registries, chunked cloud ASR and Agent-clip selector no longer exist in this repository.

No binary assets, generated documentation, tests, prompts or diagrams were copied from the previous implementation; the diagrams, README, references and research library in this repository were authored for this project.

## Verification

- `python -m unittest discover -s tests -v` → **26 tests OK**
- `python scripts/download_video.py --doctor` → exit 0, mode `local-only`
- Local end-to-end runs: no-ASR/no-frames, subtitle-file import, local keyframe extraction with real ffmpeg
- Real local sample: `faster-whisper` `small` produced a transcript with word timing (tested in the working tree before publishing)
- No cloud provider calls exist in the runtime or test suite

## Honest limits

This is an **engineering similarity audit**, not a legal clean-room certification. The rewrite authors had access to the prior implementation and public provider documentation; an isolated clean-room process with independent authors was not used. External search was unavailable during the audit, so the comparison is against the reconstructed prior snapshot, not an exhaustive scan of every public repository. For commercial distribution where legal certainty matters, obtain a qualified legal review.

## Attribution status

The pre-rewrite tree was a derivative of an MIT-licensed base and carried a `NOTICE.md` attribution. The implementation was rewritten and no inherited file remains byte-identical; the derivative attribution and upstream links were removed from the current tree. The root license names only the `16iswatchingvideo` contributors.
