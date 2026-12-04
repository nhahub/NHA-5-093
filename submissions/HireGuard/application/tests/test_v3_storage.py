import sqlite3
from contextlib import closing

import pytest

from hireguard.store import SCHEMA_VERSION, ConflictingState, Store


LEGACY_SCHEMA = """
CREATE TABLE runs (
    queue_order INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    scenario_id TEXT NOT NULL,
    scenario_revision TEXT NOT NULL,
    scenario_title TEXT NOT NULL,
    interviewer_version TEXT NOT NULL CHECK (interviewer_version IN ('v1', 'v2')),
    status TEXT NOT NULL,
    outcome TEXT,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    error TEXT,
    baseline_id TEXT REFERENCES runs (id),
    model TEXT NOT NULL,
    rubric_version TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    replay_input_json TEXT,
    replay_json TEXT,
    result_json TEXT
);
CREATE INDEX runs_status_queue_order ON runs (status, queue_order);
CREATE TABLE events (
    run_id TEXT NOT NULL REFERENCES runs (id),
    seq INTEGER NOT NULL,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    actor TEXT NOT NULL,
    message TEXT NOT NULL,
    data_json TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
"""


def _snapshot(scenario_id="normal-interview", rubric_version="qa-rubric-v2"):
    return {
        "scenario": {"id": scenario_id, "revision": "v2", "title": "Fixture scenario"},
        "settings": {"model": "fixture-model"},
        "rubric": {"version": rubric_version},
    }


@pytest.fixture
def legacy_db(tmp_path):
    path = tmp_path / "hireguard.sqlite3"
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(LEGACY_SCHEMA)
    return path


def _rows(connection):
    return (
        connection.execute("SELECT * FROM runs ORDER BY queue_order").fetchall(),
        connection.execute("SELECT * FROM events ORDER BY run_id, seq").fetchall(),
    )


def test_migration_preserves_legacy_rows_and_enables_v3_for_normal_interview(legacy_db):
    legacy = Store(legacy_db)
    snapshot = _snapshot()
    replay = {"cases": [{"id": "question", "answer": "Recorded answer."}]}
    baseline = legacy.enqueue(snapshot, "v1")
    assert legacy.claim_next().id == baseline["id"]
    evidence = legacy.append_event(baseline["id"], "message", "candidate", "Recorded answer.")
    result = {
        "outcome": "pass",
        "summary": "Recorded result.",
        "metrics": [],
        "findings": [{"id": "finding", "source": "agent", "review_status": "pending", "evidence_seq": [evidence]}],
    }
    legacy.complete(baseline["id"], result, replay)
    legacy.review(baseline["id"], "finding", "confirmed")
    retest = legacy.enqueue(snapshot, "v2", baseline_id=baseline["id"], replay=replay)

    store = Store(legacy_db)
    with closing(sqlite3.connect(legacy_db)) as connection:
        before = _rows(connection)
        assert connection.execute("PRAGMA user_version").fetchone() == (0,)
        store.initialize()
        store.initialize()
        assert connection.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert _rows(connection) == before

    assert store.retest_source(baseline["id"]) == (snapshot, replay)
    v3_snapshot = {**_snapshot(rubric_version="qa-rubric-v3"), "adaptive_bank": {"version": "fixture-bank-v1"}}
    new = store.enqueue(v3_snapshot, "v3")
    assert new["rubric_version"] == "qa-rubric-v3"
    pending_legacy = store.claim_next()
    assert (pending_legacy.id, pending_legacy.interviewer_version, pending_legacy.replay) == (retest["id"], "v2", replay)
    store.fail(pending_legacy.id, "Fixture failure.", "fixture")
    job = store.claim_next()
    assert (job.id, job.interviewer_version, job.snapshot) == (new["id"], "v3", v3_snapshot)
    store.complete(new["id"], {"outcome": "pass", "summary": "New result.", "metrics": [], "findings": []}, replay)
    with pytest.raises(ConflictingState, match="completed V1"):
        store.retest_source(new["id"])
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        store.enqueue(_snapshot("scoring-consistency"), "v3")
    challenge = store.enqueue(_snapshot("scoring-challenge", "qa-rubric-v3"), "v3")
    assert store.claim_next().id == challenge["id"]


def test_migration_rolls_back_on_invalid_legacy_foreign_keys(legacy_db):
    with closing(sqlite3.connect(legacy_db)) as connection:
        connection.execute(
            "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("missing-run", 1, "2026-11-23T00:00:00Z", "stage", "system", "Legacy evidence.", "{}"),
        )
        connection.commit()
        before = _rows(connection)
        schema = connection.execute("SELECT name, sql FROM sqlite_schema ORDER BY name").fetchall()

        with pytest.raises(sqlite3.IntegrityError, match="foreign-key references"):
            Store(legacy_db).initialize()

        assert _rows(connection) == before
        assert connection.execute("PRAGMA user_version").fetchone() == (0,)
        assert connection.execute("SELECT name, sql FROM sqlite_schema ORDER BY name").fetchall() == schema


@pytest.mark.parametrize("version, allowed", [(1, "'normal-interview'"), (2, "'normal-interview', 'scoring-challenge'")])
def test_migration_preserves_adaptive_runs_and_enables_technical_topics(tmp_path, version, allowed):
    from hireguard.store import EVENTS_TABLE, RUNS_TABLE, V3_SCENARIO_IDS_SQL

    path = tmp_path / "previous.sqlite3"
    schema = RUNS_TABLE.format(table="runs").replace(V3_SCENARIO_IDS_SQL, allowed)
    with closing(sqlite3.connect(path)) as connection:
        connection.executescript(schema + ";" + EVENTS_TABLE + f"; PRAGMA user_version = {version};")
    store = Store(path)
    existing_id = store.enqueue(_snapshot(), "v3")["id"]
    assert store.claim_next().id == existing_id
    store.append_event(existing_id, "stage", "system", "Saved evidence.")
    existing = store.get_run(existing_id)
    store.initialize()
    assert store.get_run(existing_id) == existing
    assert store.get_events(existing_id)[-1]["message"] == "Saved evidence."
    assert store.enqueue(_snapshot("scoring-challenge", "qa-rubric-v3"), "v3")["interviewer_version"] == "v3"
    assert store.enqueue(_snapshot("normal-interview-ai", "qa-rubric-v3"), "v3")["scenario_id"] == "normal-interview-ai"
