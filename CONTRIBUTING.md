# Contributing

Thanks for helping improve Token Bottles.

## Development setup

Token Bottles intentionally has no third-party runtime dependencies or build step. Use Python 3.9 or newer:

```sh
python3 -m unittest -v
python3 server.py --demo
```

Then open <http://127.0.0.1:8784/>.

## Pull requests

- Keep the server loopback-only and local-first.
- Do not add analytics, remote telemetry, or external data transmission.
- Never commit real Codex databases, raw sessions, prompt text, response text, or screenshots containing private usage.
- Add focused tests for parsing, aggregation, or numerical changes.
- Validate Today, 7 days, and Local history in demo mode at desktop and mobile sizes.
- Preserve explicit labeling that the water value is an estimate rather than an OpenAI measurement.

## Bug reports

Include the operating system, Python version, Codex version when relevant, reproduction steps, and sanitized error output. Do not attach raw Codex logs.
