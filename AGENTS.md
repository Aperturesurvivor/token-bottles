# AGENTS.md

This file is the operational handoff for AI agents and maintainers working on
Token Bottles. Read `README.md`, this file, and the relevant source before
changing behavior or answering questions about accuracy.

## Project intent

Token Bottles is a private-by-default, host-only dashboard that:

1. Measures aggregate token usage available in local Codex records.
2. Shows uncached input, cached input, generated output, and unsplit historical
   tokens separately.
3. Converts generated output tokens into a literal grid of 500 mL bottles using
   a documented cross-study research estimate.

The token totals are measurements of the available local records. The water
figure is an illustration derived from published research. It is not a direct
measurement of Codex, OpenAI infrastructure, or a particular request.

## Setup

Requirements:

- Python 3.9 or newer
- No third-party Python or JavaScript packages
- A local Codex installation for live mode

Run the public-safe synthetic demo first:

```sh
python3 server.py --demo --open
```

Run with local Codex data:

```sh
python3 server.py --open
```

The default address is <http://127.0.0.1:8784/>. It works only on the machine
running the server. Use `--port PORT` if 8784 is occupied. On macOS,
`Launch Token Bottles.command` provides the same local-mode launch flow.

Useful checks:

```sh
python3 -m unittest -v
python3 -m py_compile server.py test_server.py
curl -fsS http://127.0.0.1:8784/api/health
```

Do not use `npm`, `npx`, `yarn`, or `pnpm`. The project deliberately has no
package installation or frontend build step.

## Repository map

- `server.py` — local telemetry parsing, aggregation, water calculation, demo
  fixtures, HTTP API, and loopback server
- `app.js` — API loading, formatting, literal bottle rendering, and responsive
  headline fitting
- `index.html` — accessible page structure and source/method dialogs
- `styles.css` — desktop and mobile presentation
- `test_server.py` — parsing, aggregation, demo, and mathematical invariants
- `assets/` — generated bottle artwork distributed with the project
- `docs/` — public-safe screenshots made with synthetic demo data
- `README.md` — public explanation, setup, methodology, and limitations
- `SECURITY.md` — privacy and exposure boundary

## Local data sources

Live mode reads these Codex-owned local sources in read-only mode:

- `~/.codex/logs_2.sqlite` — finalized per-turn telemetry
- `~/.codex/sessions/` and `~/.codex/archived_sessions/` — latest cumulative
  token counters retained in saved session files
- `~/.codex/state_5.sqlite` — per-task total token counters

For Local history, records are reconciled by task ID. When multiple sources
describe the same task, the app uses the most complete available counter rather
than adding overlapping copies. A task total without a surviving input/output
breakdown is reported as `Unsplit`.

The displayed total is:

```text
uncached input + cached input + generated output + unsplit historical tokens
```

Reasoning tokens are already part of generated output and must not be added a
second time.

Never call Local history “account lifetime” or “all-time Codex usage.” It is
only the history available on the current machine. Deleted sessions,
remote-only tasks, older unavailable records, or future telemetry-format
changes can make it incomplete.

## Water derivation and primary sources

The center conversion in `server.py` is:

```text
(0.31 Wh / 300 generated output tokens) × (0.26 mL / 0.24 Wh)
= 0.001119444... mL per generated output token
= 1.119444... mL per 1,000 generated output tokens
```

The UI rounds this to 1.12 mL per 1,000 generated tokens. A 500 mL bottle
therefore represents about 446,650 generated output tokens under this model.

Primary sources:

- Oviedo et al., *Energy Use of AI Inference, Efficiency Pathways, and
  Test-Time Scaling*: <https://arxiv.org/abs/2509.20241>. This supplies the
  modeled 0.31 Wh traditional-query median, the 300-output-token assumption,
  and the 0.16-0.60 Wh sensitivity inputs used by the app.
- Elsworth et al., *Measuring the environmental impact of delivering AI at
  Google Scale*: <https://arxiv.org/abs/2508.15734>. This supplies the measured
  0.24 Wh and 0.26 mL median Gemini Apps prompt values used to derive the
  cooling-water-per-energy ratio.

This is a cross-study calculation: it combines an inference-energy estimate
with a measured cooling-water ratio from a different provider and workload.
It is mathematically reproducible, but it is not Codex-specific environmental
accounting.

## How to answer accuracy and source questions

Use precise labels:

- **Measured:** aggregate token counters present in the user's available local
  Codex records.
- **Derived:** the arithmetic that converts generated output tokens to a water
  equivalent using the two cited studies.
- **Unknown:** the real energy or water used by Codex, a specific model, data
  center, prompt, or account.

Preferred short answer:

> The token count is measured from available local Codex records. The bottle
> count is mathematically consistent with the documented cross-study formula,
> but it is a research-estimated equivalent—not a measurement of Codex's actual
> water use.

When someone asks whether a displayed bottle count is mathematically correct,
check:

```text
estimated mL = generated output tokens × 0.001119444444...
bottles = estimated mL / 500
full bottles = floor(bottles)
remainder mL = (bottles - full bottles) × 500
```

The frontend must render every full bottle plus one proportional remainder
bottle when the fractional part is nonzero. Do not replace literal rendering
with a small sample and a “plus more” label.

Do not claim that the estimate includes input/prefill work, tool execution,
networking, training, hardware manufacturing, data-center construction,
electricity-generation water, or the generated portion of unsplit history. It
does not. The current water estimate uses only classified generated output.

If source values or paper interpretations change, update all of these together:

1. Constants and comments in `server.py`.
2. Mathematical tests in `test_server.py`.
3. The method dialog in `index.html`.
4. The Water model section in `README.md`.
5. This file.

Use primary papers or official documentation for numerical claims. Clearly
label any inference, and never silently substitute a viral post, secondary
summary, or uncited coefficient.

## Privacy and security rules

- Keep the HTTP server bound to `127.0.0.1`.
- Do not add LAN binding, public hosting, analytics, remote telemetry, or
  external API calls without an explicit security and product decision.
- Never return or log prompt text, response text, task titles, raw session
  records, credentials, or local paths through the browser API.
- Never commit Codex databases, raw session files, or screenshots containing
  real usage. Use `--demo` for documentation, issues, demos, and screenshots.
- Preserve SQLite read-only access.
- Do not expose this unauthenticated server through a reverse proxy.

## Change and validation checklist

Keep changes small and dependency-free. Before handing off a change:

1. Run `python3 -m unittest -v`.
2. Run `python3 -m py_compile server.py test_server.py`.
3. Start `python3 server.py --demo` and verify Today, 7 days, and Local history.
4. Check desktop and mobile widths for horizontal overflow.
5. Confirm the token headline never enters the bottle panel.
6. Confirm the rendered icon count matches the numerical bottle count,
   including the fractional bottle.
7. Confirm demo mode is visibly labeled and reads no local Codex files.
8. Review the publish payload for databases, caches, real-usage screenshots,
   personal paths, and secrets.
9. Keep the wording “research-estimated water equivalent” and the visible
   disclaimer that it is not an OpenAI measurement.

When reporting results, distinguish local checks that actually ran from CI or
platform checks that will run only after publication.
