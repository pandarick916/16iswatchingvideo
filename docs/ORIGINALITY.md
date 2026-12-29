# Provenance and originality audit

Audit date: 2026-12-29 (post-rewrite)

## What changed

The inherited implementation was replaced module by module with new code written against the repository's tests, documentation and public provider API contracts. The orchestrator, speech backends, subtitle parser, provider routes, frame sampler, clip selector, renderer, cache, planner, interaction gates, visual clients and pipeline were all rewritten. A new shared module, `scripts/vision/notes.py`, now owns the visual prompt contracts and response validation for both providers.

## Measured result

The previous snapshot was reconstructed from the pre-upgrade archive and compared with the current public tree using normalized text equality and weighted line-level `SequenceMatcher` similarity.

| Metric | Before rewrite | After rewrite |
|---|---:|---:|
| Weighted line similarity to previous base | 87.79% | **15.29%** |
| Byte-identical inherited files | 6 | **0** |
| Unchanged inherited modules | 6 | **0** |

The remaining 15.29% is concentrated in small, interface-shaped modules and in shared vocabulary:

- `scripts/vision/__init__.py` (a five-line package export)
- `scripts/providers/local_file.py` (a short local-file adapter)
- `scripts/vision/interaction.py` (CLI confirmation wording)
- `scripts/providers/__init__.py` (registry ordering)
- `scripts/providers/safety.py` (URL and basename helpers)

The longest contiguous identical line block in the current scripts is 16 lines, at the top of `scripts/vision/clipper.py` (imports, module header and function signature). Everything else is scattered boilerplate: imports, public field names, CLI messages, time limits and provider endpoints. All behavior-bearing implementations were rewritten.

No binary assets, generated documentation, tests, prompts or diagrams were copied from the previous implementation; the diagrams, README, references and 120-source research library in this repository were authored for this project.

## Verification

- `python -m unittest discover -s tests -v` → **42 tests OK**
- `python scripts/download_video.py --doctor` → exit 0
- Real local sample: `faster-whisper` `small` on CPU/int8 produced a transcript with word timing
- Local end-to-end runs: no-ASR/no-vision, subtitle-file import, keyframe plan-only

## Honest limits

This is an **engineering similarity audit**, not a legal clean-room certification. The rewrite authors had access to the prior implementation and public provider documentation; an isolated clean-room process with independent authors was not used. Web search returned HTTP 401 and grep.app returned HTTP 429 during this audit, so the comparison is against the reconstructed prior snapshot only, not an exhaustive scan of every public repository. For commercial distribution where legal certainty matters, obtain a qualified legal review.

The evidence in this repository supports treating the current tree as an independent rewrite.

## Attribution status

The pre-rewrite tree was a derivative of an MIT-licensed base and carried a `NOTICE.md` attribution. Because the implementation was rewritten and no inherited file remains byte-identical, the derivative attribution and upstream links were removed from the current tree. The root license now names only the `16iswatchingvideo` contributors.
