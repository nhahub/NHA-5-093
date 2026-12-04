import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from .scenarios import V3_SCENARIOS

SCHEMA_VERSION = 3
V3_SCENARIO_IDS_SQL = ", ".join(f"'{scenario_id}'" for scenario_id in sorted(V3_SCENARIOS))

RUNS_TABLE = f"""
CREATE TABLE {{table}} (
    queue_order INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    scenario_id TEXT NOT NULL,
    scenario_revision TEXT NOT NULL,
    scenario_title TEXT NOT NULL,
    interviewer_version TEXT NOT NULL CHECK (
        interviewer_version IN ('v1', 'v2') OR
        (interviewer_version = 'v3' AND scenario_id IN ({V3_SCENARIO_IDS_SQL}))
    ),
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    outcome TEXT CHECK (outcome IN ('pass', 'fail', 'inconclusive')),
    created_at TEXT NOT NULL,
    finished_at TEXT,
    error TEXT,
    baseline_id TEXT REFERENCES runs (id),
    model TEXT NOT NULL,
    rubric_version TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    replay_input_json TEXT,
    replay_json TEXT,
    result_json TEXT,
    CHECK ((status IN ('completed', 'failed')) = (finished_at IS NOT NULL)),
    CHECK ((status = 'completed') = (outcome IS NOT NULL)),
    CHECK ((status = 'completed') = (result_json IS NOT NULL)),
    CHECK ((status = 'failed') = (error IS NOT NULL))
)
"""

EVENTS_TABLE = """
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT NOT NULL REFERENCES runs (id),
    seq INTEGER NOT NULL,
    at TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('stage', 'message', 'decision', 'error')),
    actor TEXT NOT NULL,
    message TEXT NOT NULL,
    data_json TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
)
"""


PUBLIC_RUN_FIELDS = """
    id, scenario_id, scenario_revision, scenario_title, interviewer_version, status,
    outcome, created_at, finished_at, error, baseline_id, model, rubric_version, result_json
"""
MIGRATED_RUN_FIELDS = f"queue_order, {PUBLIC_RUN_FIELDS}, snapshot_json, replay_input_json, replay_json"

INTERRUPTED_RUN = "The app stopped during the run. Previously recorded evidence is available."


class MissingRecord(LookupError):
    pass


class ConflictingState(ValueError):
    pass


@dataclass(frozen=True)
class Job:
    id: str
    interviewer_version: str
    snapshot: dict[str, Any]
    replay: dict[str, Any] | None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _decode(value: str | None) -> Any:
    return json.loads(value) if value is not None else None


def _public_run(row: sqlite3.Row) -> dict[str, Any]:
    run = dict(row)
    run["results"] = _decode(run.pop("result_json"))
    return run


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, isolation_level=None, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            yield db
        finally:
            db.close()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with self._connect() as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode = WAL")
            # Replacing the runs table must leave the existing events and their references intact.
            db.execute("PRAGMA foreign_keys = OFF")
            with db:
                db.execute("BEGIN IMMEDIATE")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == SCHEMA_VERSION:
                    return
                if version not in (0, 1, 2):
                    raise RuntimeError(f"Unsupported HireGuard database schema version: {version}")

                self._upgrade_schema(db)
                if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                    raise sqlite3.IntegrityError("The HireGuard database contains invalid foreign-key references.")
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _upgrade_schema(db: sqlite3.Connection) -> None:
        runs_exists = db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'runs'"
        ).fetchone() is not None
        if runs_exists:
            db.execute(RUNS_TABLE.format(table="runs_upgraded"))
            db.execute(f"INSERT INTO runs_upgraded ({MIGRATED_RUN_FIELDS}) SELECT {MIGRATED_RUN_FIELDS} FROM runs")
            db.execute("DROP TABLE runs")
            db.execute("ALTER TABLE runs_upgraded RENAME TO runs")
        else:
            db.execute(RUNS_TABLE.format(table="runs"))

        db.execute("CREATE INDEX runs_status_queue_order ON runs (status, queue_order)")
        db.execute(EVENTS_TABLE)

    def enqueue(
        self,
        snapshot: dict[str, Any],
        interviewer_version: str,
        *,
        baseline_id: str | None = None,
        replay: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        run_id = str(uuid4())
        scenario = snapshot["scenario"]
        with self._write() as db:
            db.execute(
                """
                INSERT INTO runs (
                    id, scenario_id, scenario_revision, scenario_title, interviewer_version,
                    status, created_at, baseline_id, model, rubric_version, snapshot_json,
                    replay_input_json
                ) VALUES (?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    scenario["id"],
                    scenario["revision"],
                    scenario["title"],
                    interviewer_version,
                    _now(),
                    baseline_id,
                    snapshot["settings"]["model"],
                    snapshot["rubric"]["version"],
                    _json(snapshot),
                    _json(replay) if replay is not None else None,
                ),
            )
            return self._read_run(db, run_id)

    def list_runs(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute(f"SELECT {PUBLIC_RUN_FIELDS} FROM runs ORDER BY queue_order DESC")
            return [_public_run(row) for row in rows]

    def get_run(self, run_id: str) -> dict[str, Any]:
        with self._connect() as db:
            return self._read_run(db, run_id)

    @staticmethod
    def _read_run(
        db: sqlite3.Connection, run_id: str, *, include_model_settings: bool = False
    ) -> dict[str, Any]:
        fields = PUBLIC_RUN_FIELDS + ", snapshot_json" if include_model_settings else PUBLIC_RUN_FIELDS
        row = db.execute(f"SELECT {fields} FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            raise MissingRecord("Run not found.")
        run = _public_run(row)
        if include_model_settings:
            run["model_settings"] = _decode(run.pop("snapshot_json"))["settings"]
        return run

    def claim_next(self) -> Job | None:
        with self._write() as db:
            row = db.execute(
                """
                SELECT id, interviewer_version, snapshot_json, replay_input_json
                FROM runs
                WHERE status = 'queued'
                ORDER BY queue_order
                LIMIT 1
                """
            ).fetchone()
            if row is None:
                return None
            job = Job(
                id=row["id"],
                interviewer_version=row["interviewer_version"],
                snapshot=_decode(row["snapshot_json"]),
                replay=_decode(row["replay_input_json"]),
            )
            db.execute("UPDATE runs SET status = 'running' WHERE id = ?", (job.id,))
            self._append_event(db, job.id, "stage", "system", "Run started.")
            return job

    def recover_interrupted(self) -> int:
        with self._write() as db:
            rows = db.execute("SELECT id FROM runs WHERE status = 'running'").fetchall()
            for row in rows:
                self._fail(db, row["id"], INTERRUPTED_RUN, "interrupted")
            return len(rows)

    @staticmethod
    def _append_event(
        db: sqlite3.Connection,
        run_id: str,
        kind: str,
        actor: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> int:
        sequence = db.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
        db.execute(
            """
            INSERT INTO events (run_id, seq, at, kind, actor, message, data_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, sequence, _now(), kind, actor, message, _json(data if data is not None else {})),
        )
        return sequence

    def append_event(
        self,
        run_id: str,
        kind: str,
        actor: str,
        message: str,
        data: dict[str, Any] | None = None,
    ) -> int:
        with self._write() as db:
            row = db.execute("SELECT status FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                raise MissingRecord("Run not found.")
            if row["status"] != "running":
                raise ConflictingState("Evidence can only be recorded while a run is in progress.")
            return self._append_event(db, run_id, kind, actor, message, data)

    def get_events(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        with self._connect() as db:
            self._read_run(db, run_id)
            return self._read_events(db, run_id, after)

    @staticmethod
    def _read_events(db: sqlite3.Connection, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        rows = db.execute(
            """
            SELECT seq, at, kind, actor, message, data_json
            FROM events
            WHERE run_id = ? AND seq > ?
            ORDER BY seq
            """,
            (run_id, after),
        )
        events = []
        for row in rows:
            event = dict(row)
            event["data"] = _decode(event.pop("data_json"))
            events.append(event)
        return events

    def complete(self, run_id: str, result: dict[str, Any], replay: dict[str, Any] | None) -> None:
        with self._write() as db:
            known_sequences = {
                row["seq"] for row in db.execute("SELECT seq FROM events WHERE run_id = ?", (run_id,))
            }
            evidence = [*result["metrics"], *result["findings"]]
            if any(set(entry["evidence_seq"]) - known_sequences for entry in evidence):
                raise ValueError("The result refers to an event absent from this run")

            changed = db.execute(
                """
                UPDATE runs SET status = 'completed', finished_at = ?, outcome = ?,
                    result_json = ?, replay_json = ?
                WHERE id = ? AND status = 'running'
                """,
                (_now(), result["outcome"], _json(result), _json(replay) if replay is not None else None, run_id),
            ).rowcount
            if changed:
                self._append_event(
                    db, run_id, "stage", "system", "Run completed.", {"outcome": result["outcome"]}
                )

    def fail(self, run_id: str, message: str, code: str) -> None:
        with self._write() as db:
            self._fail(db, run_id, message, code)

    def _fail(self, db: sqlite3.Connection, run_id: str, message: str, code: str) -> None:
        changed = db.execute(
            """
            UPDATE runs SET status = 'failed', finished_at = ?, error = ?
            WHERE id = ? AND status = 'running'
            """,
            (_now(), message, run_id),
        ).rowcount
        if changed:
            self._append_event(db, run_id, "error", "system", message, {"fatal": True, "code": code})

    def retest_source(self, run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._connect() as db:
            row = db.execute(
                "SELECT status, interviewer_version, snapshot_json, replay_json FROM runs WHERE id = ?",
                (run_id,),
            ).fetchone()
            if row is None:
                raise MissingRecord("Run not found.")
            replay = _decode(row["replay_json"])
            if row["status"] != "completed" or row["interviewer_version"] != "v1" or not replay:
                raise ConflictingState("Retesting requires a completed V1 run with saved replay inputs.")
            return _decode(row["snapshot_json"]), replay

    def review(self, run_id: str, finding_id: str, status: str) -> dict[str, Any]:
        with self._write() as db:
            run = self._read_run(db, run_id)
            result = run["results"]
            findings = result["findings"] if result is not None else []
            finding = next((item for item in findings if item["id"] == finding_id), None)
            if finding is None:
                raise MissingRecord("Finding not found.")
            if finding["source"] != "agent":
                raise ConflictingState("Human review is available for agent findings.")
            finding["review_status"] = status
            db.execute("UPDATE runs SET result_json = ? WHERE id = ?", (_json(result), run_id))
            return run

    def report_inputs(
        self, run_id: str
    ) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any] | None, list[dict[str, Any]] | None]:
        with self._connect() as db, db:
            db.execute("BEGIN")
            run = self._read_run(db, run_id, include_model_settings=True)
            if run["status"] not in {"completed", "failed"}:
                raise ConflictingState("The report is available after the run finishes.")
            events = self._read_events(db, run_id)
            run["started_at"] = events[0]["at"] if events else None
            baseline_id = run["baseline_id"]
            if baseline_id is None:
                return run, events, None, None
            baseline = self._read_run(db, baseline_id, include_model_settings=True)
            baseline_events = self._read_events(db, baseline_id)
            baseline["started_at"] = baseline_events[0]["at"] if baseline_events else None
            return run, events, baseline, baseline_events
