import tempfile
import sqlite3
import unittest
from pathlib import Path

from server import (
    ML_PER_OUTPUT_TOKEN,
    DemoTelemetryStore,
    TelemetryStore,
    parse_session_usage,
    parse_turn_usages,
)


FIXTURE = (
    'session_loop{thread_id=thread-a}:turn{otel.name="session_task.turn" '
    'thread.id=thread-a turn.id=turn-a model=gpt-test '
    'codex.turn.reasoning_effort=high '
    'codex.turn.token_usage.input_tokens=1000 '
    'codex.turn.token_usage.cached_input_tokens=700 '
    'codex.turn.token_usage.cache_write_input_tokens=0 '
    'codex.turn.token_usage.non_cached_input_tokens=300 '
    'codex.turn.token_usage.output_tokens=200 '
    'codex.turn.token_usage.reasoning_output_tokens=50 '
    'codex.turn.token_usage.total_tokens=1200}: event="complete"'
)


class ParserTests(unittest.TestCase):
    def test_extracts_finalized_usage(self):
        usages = parse_turn_usages(FIXTURE, 123456)
        self.assertEqual(len(usages), 1)
        usage = usages[0]
        self.assertEqual(usage.thread_id, "thread-a")
        self.assertEqual(usage.turn_id, "turn-a")
        self.assertEqual(usage.non_cached_input_tokens, 300)
        self.assertEqual(usage.cached_input_tokens, 700)
        self.assertEqual(usage.output_tokens, 200)
        self.assertEqual(usage.total_tokens, 1200)

    def test_ignores_non_usage_log(self):
        self.assertEqual(parse_turn_usages("ordinary diagnostic", 123456), [])

    def test_central_conversion_matches_documented_derivation(self):
        self.assertAlmostEqual(ML_PER_OUTPUT_TOKEN * 1000, 1.1194444444, places=8)

    def test_first_snapshot_reads_database_without_waiting(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            database = Path(temporary_directory) / "logs.sqlite"
            with sqlite3.connect(database) as connection:
                connection.execute(
                    """
                    CREATE TABLE logs (
                        id INTEGER PRIMARY KEY,
                        ts INTEGER NOT NULL,
                        feedback_log_body TEXT
                    )
                    """
                )
                connection.execute(
                    "INSERT INTO logs (id, ts, feedback_log_body) VALUES (1, ?, ?)",
                    (4102444800, FIXTURE),
                )
            snapshot = TelemetryStore(
                database, state_database=None, session_roots=()
            ).snapshot("all")
            self.assertEqual(snapshot["metrics"]["total_tokens"], 1200)
            self.assertEqual(snapshot["metrics"]["turn_count"], 1)

    def test_reads_latest_cumulative_session_counter(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            session = Path(temporary_directory) / "rollout.jsonl"
            session.write_text(
                '\n'.join(
                    [
                        '{"timestamp":"2026-03-30T17:47:27Z","type":"session_meta","payload":{"id":"thread-a"}}',
                        '{"timestamp":"2026-03-30T17:48:00Z","type":"event_msg","payload":{"type":"token_count","info":{"total_token_usage":{"input_tokens":100,"cached_input_tokens":70,"output_tokens":20,"reasoning_output_tokens":5,"total_tokens":120}}}}',
                        '{"timestamp":"2026-03-30T17:49:00Z","type":"event_msg","payload":{"type":"token_count","info":{"total_token_usage":{"input_tokens":1000,"cached_input_tokens":700,"output_tokens":200,"reasoning_output_tokens":50,"total_tokens":1200}}}}',
                    ]
                ),
                encoding="utf-8",
            )
            usage = parse_session_usage(session)
            self.assertIsNotNone(usage)
            self.assertEqual(usage.total_tokens, 1200)
            self.assertEqual(usage.non_cached_input_tokens, 300)

    def test_local_history_unions_sources_by_task_without_double_counting(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            database = root / "logs.sqlite"
            state_database = root / "state.sqlite"
            sessions = root / "sessions"
            sessions.mkdir()
            with sqlite3.connect(database) as connection:
                connection.execute(
                    "CREATE TABLE logs (id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, feedback_log_body TEXT)"
                )
                connection.execute(
                    "INSERT INTO logs (id, ts, feedback_log_body) VALUES (1, ?, ?)",
                    (4102444800, FIXTURE),
                )
            with sqlite3.connect(state_database) as connection:
                connection.execute(
                    "CREATE TABLE threads (id TEXT PRIMARY KEY, tokens_used INTEGER, created_at INTEGER)"
                )
                connection.executemany(
                    "INSERT INTO threads VALUES (?, ?, ?)",
                    [("thread-a", 1500, 100), ("thread-b", 500, 200)],
                )
            (sessions / "rollout.jsonl").write_text(
                '\n'.join(
                    [
                        '{"timestamp":"2026-03-30T17:47:27Z","type":"session_meta","payload":{"id":"thread-a"}}',
                        '{"timestamp":"2026-03-30T17:49:00Z","type":"event_msg","payload":{"type":"token_count","info":{"total_token_usage":{"input_tokens":1000,"cached_input_tokens":700,"output_tokens":200,"reasoning_output_tokens":50,"total_tokens":1200}}}}',
                    ]
                ),
                encoding="utf-8",
            )
            snapshot = TelemetryStore(
                database,
                state_database=state_database,
                session_roots=(sessions,),
            ).snapshot("all")
            self.assertEqual(snapshot["metrics"]["total_tokens"], 2000)
            self.assertEqual(snapshot["metrics"]["unclassified_tokens"], 800)
            self.assertEqual(snapshot["metrics"]["turn_count"], 2)

    def test_demo_mode_is_deterministic_and_self_consistent(self):
        first = DemoTelemetryStore().snapshot("all")
        second = DemoTelemetryStore().snapshot("all")
        self.assertEqual(first["data_mode"], "demo")
        self.assertEqual(first["metrics"], second["metrics"])
        metrics = first["metrics"]
        self.assertEqual(
            metrics["total_tokens"],
            metrics["non_cached_input_tokens"]
            + metrics["cached_input_tokens"]
            + metrics["output_tokens"]
            + metrics["unclassified_tokens"],
        )


if __name__ == "__main__":
    unittest.main()
