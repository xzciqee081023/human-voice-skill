# Security Policy

## Privacy & Threat Model

- **Zero Text Upload (Default)**: Both the CLI (`hv.py check/compare/voice`) and the Browser Playground (`_site` / Pyodide) execute locally on your machine with no telemetry or external text uploads.
- **Localhost-Only Default Server**: `hv.py serve` binds to `127.0.0.1` by default. LAN binding (`--lan` / `0.0.0.0`) is opt-in for trusted same-Wi-Fi mobile access.
- **BYOK Auto-Fix & Emotion Review**: API keys supplied via environment variables (`HV_API_KEY`) or browser `localStorage` are only sent directly to the user-configured OpenAI-compatible endpoint and are redacted from error messages and logs.

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `3.3.x` | Yes |
| `< 3.3` | Security fixes via upgrade to `3.3.x` |

## Reporting a Vulnerability

Please do **not** open a public GitHub issue for security vulnerabilities.
Report privately using GitHub's **Private Vulnerability Reporting** on the [Security tab](https://github.com/xzciqee081023/human-voice-skill/security/advisories/new) (or contact the maintainer via the repository profile).
We aim to acknowledge reports within 72 hours and release fixes promptly after verification.
