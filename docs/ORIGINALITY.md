# Provenance and originality audit

Audit date: 2026-12-29

## Method

The audit compared three snapshots:

1. the pre-upgrade skill archive kept locally before this work started;
2. the upstream `kangarooking/kangarooking-skills` repository, cloned at
   commit `34a403ed2040c5977f17fbaee9e6249b70d954bc` (2026-11-17);
3. this public repository at the time of the audit.

Files were compared by normalized text equality and weighted line-level
`SequenceMatcher` similarity. Binary assets, `__pycache__`, `.git` and download
outputs were excluded.

## Findings

| Comparison | Result |
|---|---|
| Pre-upgrade snapshot vs upstream `video-downloader/` | **30/30 files byte-identical** |
| Public repo vs upstream | **28 common text files**; 6 unchanged; weighted line similarity **87.8%** |
| Public-only files | **46** (docs, diagrams, tests, references and five new script modules) |
| New standalone script modules | 5 modules / **469 lines**, about **6.5%** of the public script lines |
| New test modules | 12 files / **827 lines** |

The six files still text-identical to upstream are:

- `scripts/artifact_metadata.py`
- `scripts/providers/local_file.py`
- `scripts/providers/media_options.py`
- `scripts/providers/safety.py`
- `scripts/text_renderer.py`
- `scripts/vision/cache.py`

The remaining upstream-derived modules were modified, but the public repo is
still substantially a derivative of the upstream MIT-licensed skill. Original
authorship in this repository is concentrated in:

- new modules: environment doctor, generic yt-dlp fallback, retry helpers, config
  path ownership, keyframe quality scoring;
- integration changes: faster-whisper backend, hierarchical long-transcript
  selection, public-upload consent gate, local subtitle ingestion, Windows
  subprocess encoding fixes;
- documentation, 120-source research library, tests, diagrams and render scripts.

## License outcome

The upstream README declares the repository's original content to be MIT
licensed unless a skill states otherwise. The upstream `video-downloader/`
directory has no separate license file that overrides the base terms. The
public repository therefore retains:

- an MIT license text;
- the upstream copyright/attribution line (`kangarooking`);
- a `NOTICE.md` describing the derivative relationship;
- the commit hash and upstream source URL.

The first public snapshot omitted this attribution and described the repo as
solely the contributors' work. That was incorrect and has been corrected.

## Honest conclusion

**This repository is not a clean-room rewrite and should not be marketed as a
100% original implementation.** It is an MIT-compliant derivative with
substantial original enhancements. A definitive similarity clearance against
every public repository was not possible in the audit environment: web search
returned HTTP 401 and grep.app returned HTTP 429. The upstream comparison and
license review were completed directly from a local clone.

To make the codebase genuinely independent, the inherited implementation would
need a from-scratch rewrite (or explicit permission/ownership confirmation from
the upstream author). Until then, retain the attribution and use the MIT terms.
