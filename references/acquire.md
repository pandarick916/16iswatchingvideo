# Acquisition and platform providers

## Provider order

Provider modules live in `scripts/providers/`. `detect_local_provider` handles local files; otherwise the first matching provider wins. Generic yt-dlp is registered last so platform-specific behavior still has priority.

| Provider | Behavior |
|---|---|
| Douyin | Try the H5 share page, then the same video ID on Douyin Jingxuan, then yt-dlp. Jingxuan uses the highest available MP4 resolution and honors `--ratio` when a matching stream exists. `--no-yt-dlp-fallback` only disables the final yt-dlp step. |
| Bilibili | yt-dlp with metadata, captions, and merged MP4 when possible; cookie fallback uses Chrome. |
| YouTube | yt-dlp; may use a local Node runtime, remote EJS components, or Chrome cookies. |
| Xiaohongshu | yt-dlp with Chrome-cookie fallback. |
| Local file | Probed read-only; no copy required. Output folder is derived from the file name and absolute-path hash. |
| Generic | Any other HTTP(S) URL yt-dlp can extract. Metadata and captions use the same normalization path; no platform-specific extraction logic is invented. |

## Quality policy

- Default `--download-quality 1080p` means **prefer exact 1080p**, otherwise take the highest available format. It is not a hard ceiling.
- `720p` and `480p` follow the same preference-then-best rule; `best` takes the best available.
- Output names include the quality preference so an older 4K file cannot masquerade as a new 1080p acquisition.
- `yt-dlp` controls format selection, merging, `.part` continuation, and its own network retry behavior. The generic provider sets explicit retries and socket timeouts.

## Metadata and URL hygiene

- Normalized `metadata.json` stores platform ID, source/final URL, title, description, tags, author, video facts, and download method.
- Query strings and fragments are dropped from persisted URLs because they may contain cookies or signed tokens.
- Raw extractor dumps are excluded from `metadata.json`; error strings pass through `redact_error_text`.
- Do not write keys, cookies, signed URLs, or real credentials into fixtures, screenshots, logs, or documentation.

## Download cache semantics

- `--force-redownload` downloads platform media again even when a validated local file exists.
- `--force-reprocess` bypasses ASR, selection, and native-video result caches; it does not imply a new media download.
- Generic yt-dlp continuation/caching is delegated to yt-dlp; the skill does not maintain a separate global download archive.

## Known limits

- Platform extraction breaks when a site changes; use a small canary set for regression after upgrades.
- Chrome cookie fallback can be unavailable in headless or locked profiles; obtain permission before using a browser profile.
- The generic provider is a capability floor, not a promise that every extractor supports DRM, login, or every container.
- The skill does not bypass DRM, paid access, private permissions, or platform access controls.
