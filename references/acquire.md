# Acquisition and platform providers

## Provider routing

`scripts/providers/` contains platform routes and a shared yt-dlp engine. `detect_local_provider` handles local files; otherwise the first module whose `supports(url)` returns true is used. `generic` is registered last and accepts any HTTP(S) URL that yt-dlp can extract.

| Route | Behavior |
|---|---|
| Douyin | Host match for Douyin share and video pages; delegates to the shared yt-dlp engine. |
| Bilibili | Host match for Bilibili and b23.tv; delegates to the shared yt-dlp engine. |
| YouTube | Host match for youtube.com and youtu.be; delegates to the shared yt-dlp engine. |
| Xiaohongshu | Host match for Xiaohongshu and xhslink.com; delegates to the shared yt-dlp engine. |
| Local file | Probed read-only; no copy required. Output folder derives from file name and absolute-path hash. |
| Generic | Any other HTTP(S) URL yt-dlp can extract. Uses the same normalized metadata and caption path. |

Platform modules are intentionally thin. They decide *which* extractor route applies; the shared engine handles metadata, format selection, cookie fallback, caption discovery, download and artifact naming.

## Quality policy

- `--download-quality 1080p` (default) prefers exact 1080p, then the best available format. It is a preference, not a 4K ceiling.
- `720p` and `480p` use the same prefer-then-best rule; `best` takes the highest available.
- Output filenames include the preference so an older 4K file cannot masquerade as a new 1080p acquisition.
- yt-dlp performs merging, `.part` continuation and its own network retries.

## Engine details

- Metadata is fetched with `yt-dlp --dump-single-json --no-playlist`; a Chrome cookie profile is tried as a fallback.
- Captions come from the extractor metadata and are normalized by `subtitles.fetch_platform_subtitles`.
- Downloads use the shared format selector and a bounded timeout. Timeouts become structured errors rather than hanging.
- Normalized `metadata.json` stores the platform record, title, description, author, video facts and download method. Signed query strings are removed before persistence.
- Raw extractor dumps and credentials are excluded from public metadata; error text passes through the redactor.
- `--force-redownload` refreshes platform media. `--force-reprocess` bypasses ASR/selection/native-video result caches only.

## Known limits

- Extractors change when a platform changes; re-run a small canary set after upgrading yt-dlp.
- Cookie fallback uses Chrome and may be unavailable in locked or headless profiles. Obtain permission before using a browser profile.
- The generic route is a capability floor, not a promise for DRM, login-gated or private media.
- The skill does not bypass DRM, paid access, private permissions or platform access controls.
