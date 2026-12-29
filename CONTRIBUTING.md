# Contributing

Thanks for helping improve 16iswatchingvideo.

## Development

```bash
git clone https://github.com/pandarick916/16iswatchingvideo.git
cd 16iswatchingvideo
python -m unittest discover -s tests -v
```

The test suite has no mandatory third-party test dependencies. `ffmpeg` and `ffprobe` unlock the local end-to-end tests; they are skipped when those tools are unavailable. Optional runtime extras such as faster-whisper are documented in `SKILL.md`.

## Ground rules

- Add a regression test for every behavioral change.
- Keep provider code behind the registry in `scripts/providers/`; do not add site-specific logic to the orchestration root.
- Never add real credentials, cookies, private media, user paths or raw provider dumps to fixtures or docs.
- Preserve the evidence contract: no invented timestamps, no implicit uploads, no status inflation.
- This project is local-only; do not add cloud provider integrations or API-key requirements.
- The public distribution intentionally excludes access-controlled-platform adapters. Please do not add bypasses, DRM circumventions or private-API scraping.
- Update the relevant `references/*.md` file when you change a documented behavior.

## Pull requests

Describe the user-visible change, the failure mode it prevents and the command you ran to verify it. Small, focused PRs are easier to review and safer to merge.
