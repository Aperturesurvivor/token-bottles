# Security policy

## Supported version

Security fixes are applied to the latest version on the default branch.

## Security boundary

Token Bottles is designed as a host-only viewer:

- It binds to `127.0.0.1` and does not provide a LAN-binding option.
- It opens Codex SQLite databases in read-only mode.
- It sends aggregate numeric usage to its own browser page.
- It does not return prompt text, responses, task titles, raw log records, or local paths through the API.
- It has no authentication layer and must not be exposed through a public reverse proxy.

Demo mode is the safest option for screenshots and public demonstrations because it does not read Codex files.

## Reporting a vulnerability

Please use GitHub’s private vulnerability-reporting feature or open a private security advisory. Do not include prompt text, credentials, private file paths, or raw Codex logs in a public issue.
