# Consent, secrets, and legal boundaries

## What can leave the machine

| Mode | Data | Recipient |
|---|---|---|
| keyframes | Base64 JPEG frame batches + prompt | Doubao or LongCat |
| full-video / agent-clips | Prepared H.264/AAC proxy or clips + prompt | Doubao Files API or LongCat |
| agent-clips selection | Timed transcript, caption, scene timestamps | Doubao or LongCat |
| SiliconFlow ASR | Extracted audio chunks | SiliconFlow |
| LongCat video | Prepared clip + HTTPS URL | First Uguu public temporary hosting, then LongCat |

The upload plan lists file count, total bytes, media seconds, transcript characters, audio-bearing file count, sampling fps, limits, and privacy warnings before any request.

## Consent boundaries

- Interactive runs ask for visual-provider upload confirmation after showing the plan.
- Non-interactive visual runs require `--confirm-cloud-upload`.
- LongCat video additionally requires `--confirm-public-upload` because temporary public hosting is a separate recipient/visibility risk.
- `--vision-plan-only` stops before visual-provider requests but does not disable an earlier SiliconFlow ASR request. Choose local ASR or `--asr none` for a fully local planning run.
- `--confirm-cloud-upload` is an up-front authorization for all visual stages in that run; it is not two separate interactive confirmations.

## Secrets

- Keys come from environment variables: `SILICONFLOW_API_KEY`, `ARK_API_KEY`, `LONGCAT_API_KEY`.
- `SILICONFLOW_API_KEY` may also be read from the private env file under the config directory; permissions must be restricted.
- Temporary signed media URLs, authorization headers, cookies, and tokens are excluded from portable metadata.
- Error text is redacted before printing or persisting; bearer tokens, authorization headers, key assignments, and URL query tokens are covered.
- Never paste a real key into a skill file, fixture, screenshot, commit, or log. Rotate any key that has been exposed.

## Platform and copyright limits

- Download only material the user owns, has permission to download, or may lawfully archive.
- Do not bypass DRM, paid access, private permissions, or platform access controls.
- Public hosting via Uguu is unsuitable for confidential, personal, unpublished, or access-controlled media.
- Creator analysis may extract general methods; do not clone voice, face, copyrighted assets, or frame-by-frame creative expression without permission.
