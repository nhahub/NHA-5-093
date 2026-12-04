PRAGMA foreign_keys = ON;
CREATE TABLE runs (
    queue_order INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    scenario_id TEXT NOT NULL,
    scenario_revision TEXT NOT NULL,
    scenario_title TEXT NOT NULL,
    interviewer_version TEXT NOT NULL CHECK (
        interviewer_version IN ('v1', 'v2') OR
        (interviewer_version = 'v3' AND scenario_id IN ('normal-interview', 'normal-interview-ai', 'normal-interview-cybersecurity', 'normal-interview-data', 'normal-interview-programming', 'scoring-challenge'))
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
);

CREATE TABLE events (
    run_id TEXT NOT NULL REFERENCES runs (id),
    seq INTEGER NOT NULL,
    at TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('stage', 'message', 'decision', 'error')),
    actor TEXT NOT NULL,
    message TEXT NOT NULL,
    data_json TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);

CREATE INDEX runs_status_queue_order ON runs (status, queue_order);
PRAGMA user_version = 3;
