#!/usr/bin/env python3
"""Host-only server for Token Bottles."""

from __future__ import annotations

import argparse
import glob
import json
import mimetypes
import re
import sqlite3
import threading
import time
import webbrowser
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Iterable
from urllib.parse import parse_qs, urlparse


APP_DIR = Path(__file__).resolve().parent
DEFAULT_DB = Path.home() / ".codex" / "logs_2.sqlite"
DEFAULT_STATE_DB = Path.home() / ".codex" / "state_5.sqlite"
DEFAULT_SESSION_ROOTS = (
    Path.home() / ".codex" / "sessions",
    Path.home() / ".codex" / "archived_sessions",
)
HOST = "127.0.0.1"
PORT = 8784
REFRESH_SECONDS = 60
HISTORY_REFRESH_SECONDS = 300

# Cross-study research estimate. See README.md and the in-app method panel.
ML_PER_WH = 0.26 / 0.24
MEDIAN_WH_PER_QUERY = 0.31
IQR_LOW_WH_PER_QUERY = 0.16
IQR_HIGH_WH_PER_QUERY = 0.60
MEDIAN_OUTPUT_TOKENS_PER_QUERY = 300
ML_PER_OUTPUT_TOKEN = (MEDIAN_WH_PER_QUERY / MEDIAN_OUTPUT_TOKENS_PER_QUERY) * ML_PER_WH
ML_PER_OUTPUT_TOKEN_LOW = (IQR_LOW_WH_PER_QUERY / MEDIAN_OUTPUT_TOKENS_PER_QUERY) * ML_PER_WH
ML_PER_OUTPUT_TOKEN_HIGH = (IQR_HIGH_WH_PER_QUERY / MEDIAN_OUTPUT_TOKENS_PER_QUERY) * ML_PER_WH

SPAN_RE = re.compile(r"turn\{([^{}]*codex\.turn\.token_usage\.total_tokens=\d+[^{}]*)\}")
FIELD_RE = re.compile(r"(?:^|\s)([A-Za-z0-9_.]+)=(?:\"([^\"]*)\"|([^\s}]+))")


@dataclass
class TurnUsage:
    thread_id: str
    turn_id: str
    model: str
    reasoning_effort: str
    input_tokens: int
    cached_input_tokens: int
    non_cached_input_tokens: int
    output_tokens: int
    reasoning_output_tokens: int
    total_tokens: int
    first_seen: int


@dataclass
class SessionUsage:
    thread_id: str
    input_tokens: int
    cached_input_tokens: int
    non_cached_input_tokens: int
    output_tokens: int
    reasoning_output_tokens: int
    total_tokens: int
    first_seen: int


def _timestamp_seconds(value: object) -> int:
    if not isinstance(value, str) or not value:
        return 0
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return 0


def parse_session_usage(path: Path) -> SessionUsage | None:
    """Read one session's latest cumulative token counter without reading messages."""
    thread_id = ""
    first_seen = 0
    best: dict[str, object] | None = None
    with path.open("r", encoding="utf-8", errors="replace") as session_file:
        for line in session_file:
            try:
                item = json.loads(line)
            except (json.JSONDecodeError, TypeError):
                continue
            observed_at = _timestamp_seconds(item.get("timestamp"))
            if observed_at and (not first_seen or observed_at < first_seen):
                first_seen = observed_at
            if item.get("type") == "session_meta":
                thread_id = (item.get("payload") or {}).get("id") or thread_id
                continue
            if item.get("type") != "event_msg":
                continue
            payload = item.get("payload") or {}
            if payload.get("type") != "token_count":
                continue
            usage = ((payload.get("info") or {}).get("total_token_usage") or {})
            if _int_field(usage, "total_tokens") >= _int_field(best or {}, "total_tokens"):
                best = usage
    if not thread_id or not best:
        return None
    input_tokens = _int_field(best, "input_tokens")
    cached_tokens = _int_field(best, "cached_input_tokens")
    return SessionUsage(
        thread_id=thread_id,
        input_tokens=input_tokens,
        cached_input_tokens=cached_tokens,
        non_cached_input_tokens=max(0, input_tokens - cached_tokens),
        output_tokens=_int_field(best, "output_tokens"),
        reasoning_output_tokens=_int_field(best, "reasoning_output_tokens"),
        total_tokens=_int_field(best, "total_tokens"),
        first_seen=first_seen,
    )


def _int_field(fields: dict[str, str], name: str, default: int = 0) -> int:
    try:
        return int(fields.get(name, default))
    except (TypeError, ValueError):
        return default


def parse_turn_usages(body: str, observed_at: int) -> list[TurnUsage]:
    """Extract finalized numeric turn-usage spans from one Codex log body."""
    results: list[TurnUsage] = []
    for match in SPAN_RE.finditer(body or ""):
        fields = {
            key: quoted or bare
            for key, quoted, bare in FIELD_RE.findall(match.group(1))
        }
        thread_id = fields.get("thread.id", "")
        turn_id = fields.get("turn.id", "")
        if not thread_id or not turn_id:
            continue
        input_tokens = _int_field(fields, "codex.turn.token_usage.input_tokens")
        cached_tokens = _int_field(fields, "codex.turn.token_usage.cached_input_tokens")
        non_cached = _int_field(
            fields,
            "codex.turn.token_usage.non_cached_input_tokens",
            max(0, input_tokens - cached_tokens),
        )
        results.append(
            TurnUsage(
                thread_id=thread_id,
                turn_id=turn_id,
                model=fields.get("model", "unknown"),
                reasoning_effort=fields.get("codex.turn.reasoning_effort", "unknown"),
                input_tokens=input_tokens,
                cached_input_tokens=cached_tokens,
                non_cached_input_tokens=non_cached,
                output_tokens=_int_field(fields, "codex.turn.token_usage.output_tokens"),
                reasoning_output_tokens=_int_field(
                    fields, "codex.turn.token_usage.reasoning_output_tokens"
                ),
                total_tokens=_int_field(fields, "codex.turn.token_usage.total_tokens"),
                first_seen=observed_at,
            )
        )
    return results


class TelemetryStore:
    def __init__(
        self,
        database: Path = DEFAULT_DB,
        refresh_seconds: int = REFRESH_SECONDS,
        state_database: Path | None = DEFAULT_STATE_DB,
        session_roots: Iterable[Path] = DEFAULT_SESSION_ROOTS,
    ):
        self.database = database
        self.refresh_seconds = refresh_seconds
        self.state_database = state_database
        self.session_roots = tuple(session_roots)
        self._turns: dict[tuple[str, str], TurnUsage] = {}
        self._sessions: dict[str, SessionUsage] = {}
        self._state_threads: dict[str, tuple[int, int]] = {}
        self._session_cache: dict[Path, tuple[int, int, SessionUsage | None]] = {}
        self._last_row_id = 0
        self._last_refresh = float("-inf")
        self._last_history_refresh = float("-inf")
        self._lock = threading.Lock()
        self._history_lock = threading.Lock()
        self._error: str | None = None
        self._history_error: str | None = None
        if self.state_database or self.session_roots:
            threading.Thread(target=self.refresh_history, daemon=True).start()

    def _connect(self) -> sqlite3.Connection:
        uri = f"file:{self.database}?mode=ro"
        return sqlite3.connect(uri, uri=True, timeout=5)

    def _merge(self, usage: TurnUsage) -> None:
        key = (usage.thread_id, usage.turn_id)
        previous = self._turns.get(key)
        if previous is None:
            self._turns[key] = usage
            return
        # The same tracing span can be repeated in later log lines. Preserve the
        # earliest observation time and the most complete numeric snapshot.
        if usage.total_tokens >= previous.total_tokens:
            usage.first_seen = min(previous.first_seen, usage.first_seen)
            self._turns[key] = usage
        else:
            previous.first_seen = min(previous.first_seen, usage.first_seen)

    def refresh(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_refresh < self.refresh_seconds:
            return
        with self._lock:
            now = time.monotonic()
            if not force and now - self._last_refresh < self.refresh_seconds:
                return
            try:
                with self._connect() as connection:
                    newest_row_id = connection.execute(
                        "SELECT COALESCE(MAX(id), 0) FROM logs"
                    ).fetchone()[0]
                    rows = connection.execute(
                        """
                        SELECT id, ts, feedback_log_body
                        FROM logs
                        WHERE id > ? AND id <= ?
                          AND feedback_log_body LIKE '%codex.turn.token_usage.total_tokens=%'
                        ORDER BY id ASC
                        """,
                        (self._last_row_id, newest_row_id),
                    )
                    for row_id, observed_at, body in rows:
                        self._last_row_id = max(self._last_row_id, row_id)
                        for usage in parse_turn_usages(body or "", observed_at):
                            self._merge(usage)
                    self._last_row_id = newest_row_id
                self._error = None
            except (sqlite3.Error, OSError) as exc:
                self._error = f"Codex telemetry unavailable: {exc}"
            self._last_refresh = time.monotonic()

    def _session_paths(self) -> list[Path]:
        paths: set[Path] = set()
        for root in self.session_roots:
            if root.name == "sessions":
                paths.update(Path(item) for item in glob.glob(str(root / "**" / "*.jsonl"), recursive=True))
            elif root.is_dir():
                paths.update(root.glob("*.jsonl"))
        return sorted(paths)

    def refresh_history(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._last_history_refresh < HISTORY_REFRESH_SECONDS:
            return
        with self._history_lock:
            now = time.monotonic()
            if not force and now - self._last_history_refresh < HISTORY_REFRESH_SECONDS:
                return
            try:
                state_threads: dict[str, tuple[int, int]] = {}
                if self.state_database and self.state_database.is_file():
                    uri = f"file:{self.state_database}?mode=ro"
                    with sqlite3.connect(uri, uri=True, timeout=5) as connection:
                        for thread_id, tokens_used, created_at in connection.execute(
                            "SELECT id, tokens_used, created_at FROM threads"
                        ):
                            state_threads[thread_id] = (int(tokens_used), int(created_at))

                paths = self._session_paths()
                current_paths = set(paths)
                for stale_path in set(self._session_cache) - current_paths:
                    del self._session_cache[stale_path]
                for path in paths:
                    stat = path.stat()
                    cached = self._session_cache.get(path)
                    signature = (stat.st_mtime_ns, stat.st_size)
                    if cached and cached[:2] == signature:
                        continue
                    try:
                        usage = parse_session_usage(path)
                    except OSError:
                        usage = None
                    self._session_cache[path] = (signature[0], signature[1], usage)

                sessions: dict[str, SessionUsage] = {}
                for _, _, usage in self._session_cache.values():
                    if usage is None:
                        continue
                    previous = sessions.get(usage.thread_id)
                    if previous is None or usage.total_tokens > previous.total_tokens:
                        sessions[usage.thread_id] = usage
                self._state_threads = state_threads
                self._sessions = sessions
                self._history_error = None
            except (sqlite3.Error, OSError) as exc:
                self._history_error = f"Local Codex history unavailable: {exc}"
            self._last_history_refresh = time.monotonic()

    def _current_by_thread(self) -> dict[str, SessionUsage]:
        grouped: dict[str, list[TurnUsage]] = {}
        for usage in self._turns.values():
            grouped.setdefault(usage.thread_id, []).append(usage)
        return {
            thread_id: SessionUsage(
                thread_id=thread_id,
                input_tokens=sum(item.input_tokens for item in items),
                cached_input_tokens=sum(item.cached_input_tokens for item in items),
                non_cached_input_tokens=sum(item.non_cached_input_tokens for item in items),
                output_tokens=sum(item.output_tokens for item in items),
                reasoning_output_tokens=sum(item.reasoning_output_tokens for item in items),
                total_tokens=sum(item.total_tokens for item in items),
                first_seen=min(item.first_seen for item in items),
            )
            for thread_id, items in grouped.items()
        }

    def _local_history_totals(self) -> tuple[dict[str, int], int | None, int]:
        current = self._current_by_thread()
        thread_ids = set(self._state_threads) | set(self._sessions) | set(current)
        totals = {
            "input_tokens": 0,
            "cached_input_tokens": 0,
            "non_cached_input_tokens": 0,
            "output_tokens": 0,
            "reasoning_output_tokens": 0,
            "unclassified_tokens": 0,
            "total_tokens": 0,
            "turn_count": len(thread_ids),
        }
        first_seen_values: list[int] = []
        for thread_id in thread_ids:
            state_total, state_created = self._state_threads.get(thread_id, (0, 0))
            candidates = [
                item for item in (self._sessions.get(thread_id), current.get(thread_id)) if item
            ]
            classified = max(candidates, key=lambda item: item.total_tokens) if candidates else None
            total_tokens = max(
                state_total,
                classified.total_tokens if classified else 0,
            )
            totals["total_tokens"] += total_tokens
            if classified:
                totals["input_tokens"] += classified.input_tokens
                totals["cached_input_tokens"] += classified.cached_input_tokens
                totals["non_cached_input_tokens"] += classified.non_cached_input_tokens
                totals["output_tokens"] += classified.output_tokens
                totals["reasoning_output_tokens"] += classified.reasoning_output_tokens
                totals["unclassified_tokens"] += max(0, total_tokens - classified.total_tokens)
                if classified.first_seen:
                    first_seen_values.append(classified.first_seen)
            else:
                totals["unclassified_tokens"] += total_tokens
            if state_created:
                first_seen_values.append(state_created)
        return totals, min(first_seen_values, default=None), len(self._sessions)

    def snapshot(self, range_name: str, force: bool = False) -> dict[str, object]:
        self.refresh(force=force)
        now = datetime.now().astimezone()
        if range_name == "7d":
            cutoff = int((now - timedelta(days=7)).timestamp())
            period_label = "in the last 7 days"
        elif range_name == "all":
            self.refresh_history(force=force)
            cutoff = 0
            period_label = "in available local history"
        else:
            start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            cutoff = int(start.timestamp())
            range_name = "today"
            period_label = "today"

        selected = [usage for usage in self._turns.values() if usage.first_seen >= cutoff]
        if range_name == "all":
            totals, first_seen, archived_task_count = self._local_history_totals()
        else:
            totals = {
                "input_tokens": sum(item.input_tokens for item in selected),
                "cached_input_tokens": sum(item.cached_input_tokens for item in selected),
                "non_cached_input_tokens": sum(item.non_cached_input_tokens for item in selected),
                "output_tokens": sum(item.output_tokens for item in selected),
                "reasoning_output_tokens": sum(item.reasoning_output_tokens for item in selected),
                "unclassified_tokens": 0,
                "total_tokens": sum(item.total_tokens for item in selected),
                "turn_count": len(selected),
            }
            first_seen = min((item.first_seen for item in self._turns.values()), default=None)
            archived_task_count = 0
        output_tokens = totals["output_tokens"]
        estimate_ml = output_tokens * ML_PER_OUTPUT_TOKEN
        model_counts: dict[str, int] = {}
        for item in selected:
            model_counts[item.model] = model_counts.get(item.model, 0) + item.total_tokens

        return {
            "range": range_name,
            "data_mode": "local",
            "period_label": period_label,
            "generated_at": now.isoformat(),
            "refresh_seconds": self.refresh_seconds,
            "status": "error" if self._error or (range_name == "all" and self._history_error) else "ok",
            "error": self._error or (self._history_error if range_name == "all" else None),
            "coverage_kind": "available_local_history" if range_name == "all" else "retained_telemetry",
            "record_label": "tasks" if range_name == "all" else "finalized turns",
            "archived_task_count": archived_task_count,
            "coverage_start": (
                datetime.fromtimestamp(first_seen).astimezone().isoformat() if first_seen else None
            ),
            "metrics": totals,
            "models": [
                {"model": model, "total_tokens": tokens}
                for model, tokens in sorted(
                    model_counts.items(), key=lambda item: item[1], reverse=True
                )
            ],
            "water": {
                "estimate_ml": estimate_ml,
                "low_ml": output_tokens * ML_PER_OUTPUT_TOKEN_LOW,
                "high_ml": output_tokens * ML_PER_OUTPUT_TOKEN_HIGH,
                "bottle_ml": 500,
                "bottles": estimate_ml / 500,
                "ml_per_1000_output_tokens": ML_PER_OUTPUT_TOKEN * 1000,
                "low_ml_per_1000_output_tokens": ML_PER_OUTPUT_TOKEN_LOW * 1000,
                "high_ml_per_1000_output_tokens": ML_PER_OUTPUT_TOKEN_HIGH * 1000,
            },
        }


class DemoTelemetryStore:
    """Deterministic synthetic data for public previews and screenshots."""

    refresh_seconds = REFRESH_SECONDS

    _METRICS = {
        "today": {
            "input_tokens": 24_860_000,
            "cached_input_tokens": 21_740_000,
            "non_cached_input_tokens": 3_120_000,
            "output_tokens": 1_260_000,
            "reasoning_output_tokens": 290_000,
            "unclassified_tokens": 0,
            "total_tokens": 26_120_000,
            "turn_count": 18,
        },
        "7d": {
            "input_tokens": 284_700_000,
            "cached_input_tokens": 258_400_000,
            "non_cached_input_tokens": 26_300_000,
            "output_tokens": 8_750_000,
            "reasoning_output_tokens": 1_940_000,
            "unclassified_tokens": 0,
            "total_tokens": 293_450_000,
            "turn_count": 126,
        },
        "all": {
            "input_tokens": 2_746_000_000,
            "cached_input_tokens": 2_518_000_000,
            "non_cached_input_tokens": 228_000_000,
            "output_tokens": 12_500_000,
            "reasoning_output_tokens": 3_180_000,
            "unclassified_tokens": 640_000_000,
            "total_tokens": 3_398_500_000,
            "turn_count": 248,
        },
    }

    def refresh(self, force: bool = False) -> None:
        return None

    def snapshot(self, range_name: str, force: bool = False) -> dict[str, object]:
        if range_name not in self._METRICS:
            range_name = "today"
        totals = dict(self._METRICS[range_name])
        output_tokens = totals["output_tokens"]
        period_label = {
            "today": "today",
            "7d": "in the last 7 days",
            "all": "in available local history",
        }[range_name]
        return {
            "range": range_name,
            "data_mode": "demo",
            "period_label": period_label,
            "generated_at": datetime.now().astimezone().isoformat(),
            "refresh_seconds": self.refresh_seconds,
            "status": "ok",
            "error": None,
            "coverage_kind": "demo",
            "record_label": "sample tasks" if range_name == "all" else "sample turns",
            "archived_task_count": 0,
            "coverage_start": "2026-01-01T00:00:00+00:00",
            "metrics": totals,
            "models": [],
            "water": {
                "estimate_ml": output_tokens * ML_PER_OUTPUT_TOKEN,
                "low_ml": output_tokens * ML_PER_OUTPUT_TOKEN_LOW,
                "high_ml": output_tokens * ML_PER_OUTPUT_TOKEN_HIGH,
                "bottle_ml": 500,
                "bottles": output_tokens * ML_PER_OUTPUT_TOKEN / 500,
                "ml_per_1000_output_tokens": ML_PER_OUTPUT_TOKEN * 1000,
                "low_ml_per_1000_output_tokens": ML_PER_OUTPUT_TOKEN_LOW * 1000,
                "high_ml_per_1000_output_tokens": ML_PER_OUTPUT_TOKEN_HIGH * 1000,
            },
        }


class TokenBottlesHandler(BaseHTTPRequestHandler):
    store: TelemetryStore

    def log_message(self, format_string: str, *args: object) -> None:
        # Keep terminal output compact and avoid logging query details.
        print(f"[{self.log_date_time_string()}] {args[1]}")

    def _send_json(self, data: dict[str, object], status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:  # noqa: N802 - required by BaseHTTPRequestHandler
        parsed = urlparse(self.path)
        if parsed.path == "/api/usage":
            query = parse_qs(parsed.query)
            range_name = query.get("range", ["today"])[0]
            force = query.get("refresh", ["0"])[0] == "1"
            self._send_json(self.store.snapshot(range_name, force=force))
            return
        if parsed.path == "/api/health":
            host, port = self.server.server_address[:2]
            self._send_json(
                {
                    "status": "ok",
                    "host": host,
                    "port": port,
                    "data_mode": "demo" if isinstance(self.store, DemoTelemetryStore) else "local",
                }
            )
            return

        relative = "index.html" if parsed.path == "/" else parsed.path.lstrip("/")
        target = (APP_DIR / relative).resolve()
        if APP_DIR not in target.parents and target != APP_DIR:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        payload = target.read_bytes()
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8" if content_type.startswith("text/") or content_type in {"application/javascript", "image/svg+xml"} else content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(payload)


def create_server(
    database: Path = DEFAULT_DB,
    port: int = PORT,
    demo: bool = False,
    state_database: Path | None = DEFAULT_STATE_DB,
    session_roots: Iterable[Path] = DEFAULT_SESSION_ROOTS,
) -> ThreadingHTTPServer:
    handler = type("ConfiguredTokenBottlesHandler", (TokenBottlesHandler,), {})
    handler.store = (
        DemoTelemetryStore()
        if demo
        else TelemetryStore(
            database,
            state_database=state_database,
            session_roots=session_roots,
        )
    )
    return ThreadingHTTPServer((HOST, port), handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the host-only Token Bottles dashboard")
    parser.add_argument("--open", action="store_true", help="open the app in the default browser")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="use deterministic synthetic data and do not read Codex files",
    )
    parser.add_argument("--port", type=int, default=PORT, help="loopback port (default: 8784)")
    parser.add_argument("--database", type=Path, default=DEFAULT_DB, help="Codex telemetry database")
    args = parser.parse_args()

    server = create_server(args.database, port=args.port, demo=args.demo)
    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(f"http://{HOST}:{args.port}")).start()
    mode = "synthetic demo data" if args.demo else "local Codex data"
    print(f"Token Bottles is running at http://{HOST}:{args.port} ({mode})")
    print("This address works only on this Mac. Press Control-C to stop.")
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
