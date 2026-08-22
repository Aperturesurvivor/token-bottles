# Token Bottles

Token Bottles is a private-by-default dashboard that turns locally recorded Codex token usage into a literal grid of 500 mL water bottles.

![Token Bottles running with synthetic demo data](docs/demo-desktop.png)

The token counts are measured from local Codex records. The water value is an explicitly labeled, output-token-only research illustration—not an OpenAI measurement or a claim about the actual footprint of a specific request.

## Highlights

- Reads Codex records locally and in read-only mode.
- Deduplicates overlapping telemetry and saved-session counters by task ID.
- Separates uncached input, cached input, generated output, and historical tokens whose split is unavailable.
- Renders every represented full bottle plus the proportional remainder.
- Refreshes current activity every 60 seconds and local history every five minutes.
- Uses no third-party runtime packages, build step, analytics, cookies, or network APIs.
- Binds only to `127.0.0.1`, so the dashboard is available only on the computer running it.

## Requirements

- Python 3.9 or newer
- A local Codex installation for live data
- macOS for the double-click launcher; the Python command also works on other platforms when the same Codex files are available

## Installation

Token Bottles does not install any dependencies or modify Codex. Clone the
repository and enter its folder:

```sh
git clone https://github.com/Aperturesurvivor/token-bottles.git
cd token-bottles
```

First, verify the app with synthetic data. This mode does not read local Codex
files:

```sh
python3 server.py --demo --open
```

Then stop it with `Control-C` and start live mode:

```sh
python3 server.py --open
```

On macOS, you can instead double-click `Launch Token Bottles.command` for live
mode after cloning or downloading the repository.

The app opens at <http://127.0.0.1:8784/>. `localhost` and `127.0.0.1` work only on the machine running the server.

If port 8784 is already in use, choose another loopback port:

```sh
python3 server.py --demo --open --port 8785
```

To confirm a running server without opening the interface:

```sh
curl -fsS http://127.0.0.1:8784/api/health
```

No administrator access, package manager, account token, or environment
variable is required. Live mode will show an explicit error if compatible local
Codex records are unavailable.

### Useful options

```text
--open              Open the dashboard in the default browser
--demo              Use deterministic synthetic data
--port 8785         Choose a different loopback port
--database PATH     Override the current-turn telemetry database
```

## What is measured

Live mode reads three local sources:

- `~/.codex/logs_2.sqlite` for finalized turn telemetry
- `~/.codex/sessions/` and `~/.codex/archived_sessions/` for cumulative saved-session counters
- `~/.codex/state_5.sqlite` for per-task totals

Local history takes the most complete counter for each task ID instead of adding overlapping sources together. The displayed total is:

```text
uncached input + cached input + generated output + unsplit historical tokens
```

“Unsplit” means Codex retains a task total but no longer exposes its input/output breakdown. Reasoning tokens are already included in generated output and are not added twice.

Local history is not guaranteed account lifetime. Deleted sessions, remote-only tasks, and usage older than the earliest surviving local record may be absent.

## Water model

The center estimate is derived from two published studies:

```text
(0.31 Wh / 300 output tokens) × (0.26 mL / 0.24 Wh)
= 0.001119 mL per generated token
= 1.12 mL per 1,000 generated tokens
```

- [Oviedo et al., *Energy Use of AI Inference, Efficiency Pathways, and Test-Time Scaling*](https://arxiv.org/abs/2509.20241) supplies the modeled 0.31 Wh traditional-query median and 300-output-token assumption.
- [Elsworth et al., *Measuring the environmental impact of delivering AI at Google Scale*](https://arxiv.org/abs/2508.15734) supplies the measured 0.24 Wh and 0.26 mL median Gemini Apps prompt values.

This cross-study calculation is mathematically reproducible but not Codex-specific. It excludes input/prefill energy, tools, networking, training, hardware manufacturing, construction, electricity-generation water, infrastructure differences, and any generated portion of unsplit tokens. Treat it as an illustrative equivalent, not environmental accounting.

## Privacy and security

- Prompt text, responses, task titles, file paths, and raw log records are never returned to the browser.
- The browser receives only aggregate numeric metrics and model identifiers.
- The server opens databases in SQLite read-only mode.
- The HTTP listener is hard-coded to loopback; there is no LAN or internet binding option.
- Demo mode avoids local Codex files entirely.

See [SECURITY.md](SECURITY.md) for reporting guidance and the project’s security boundary.

## Development

AI agents and automated maintainers should read [AGENTS.md](AGENTS.md) before
changing telemetry, calculations, privacy boundaries, or source claims.

```sh
python3 -m unittest -v
python3 server.py --demo
```

Or use:

```sh
make test
make demo
```

No dependency installation or frontend build is required.

## Known limitations

- Codex’s local telemetry formats are implementation details and may change.
- The available local-history start date varies by installation.
- Water estimation is output-token-only and cross-provider.
- Rendering thousands of literal bottles may eventually require a denser visualization mode.

## Project status

Token Bottles is an experimental local utility, currently packaged as version 0.1.0. It is not affiliated with or endorsed by OpenAI, Google, or Microsoft.

## License

[MIT](LICENSE)
