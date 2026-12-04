from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from hireguard.app import create_app
from hireguard.engine import Engine
from hireguard.store import Store

from .provider import FixtureProvider


def enqueue(client, scenario="normal-interview"):
    response = client.post("/api/runs", json={"scenario_id": scenario, "interviewer_version": "v1"})
    assert response.status_code == 202, response.text
    assert response.json()["status"] == "queued"
    return response.json()["id"]


def finished(client, run_id):
    deadline = monotonic() + 45
    while monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        run = response.json()
        if run["status"] in {"completed", "failed"}:
            return run
        sleep(0.03)
    raise AssertionError(f"Run did not finish: {run_id}")


def test_health_and_missing_credentials(tmp_path, monkeypatch):
    for name in ("HIREGUARD_PROVIDER", "HIREGUARD_MODEL", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(create_app(tmp_path / "empty.db")) as client:
        health = client.get("/api/health").json()
        assert health["ready"] is False
        assert "GEMINI_API_KEY" in health["message"]
        scenarios = client.get("/api/scenarios").json()
        assert {item["id"] for item in scenarios} == {
            "normal-interview", "scoring-consistency", "english-dialects", "policy-boundary", "scoring-challenge",
        }
        assert client.get("/api/runs").json() == []
        body = {"scenario_id": "normal-interview", "interviewer_version": "v1"}
        assert client.post("/api/runs", json=body).status_code == 503
        assert client.get("/api/runs/missing").status_code == 404
        assert client.post("/api/runs", json={**body, "scenario_id": "missing"}).status_code == 404


def test_topic_picker_resolves_and_preserves_technical_interviews(tmp_path, monkeypatch):
    monkeypatch.setattr("hireguard.interview_topics.choice", lambda options: "data")
    with TestClient(create_app(tmp_path / "topics.db", Engine(transport=FixtureProvider()))) as client:
        library = client.get("/api/scenarios").json()
        natural = next(scenario for scenario in library if scenario["id"] == "normal-interview")
        assert {option["id"] for option in natural["interview_topics"]} == {
            "qa", "programming", "ai", "cybersecurity", "data", "random",
        }
        body = {"scenario_id": "normal-interview", "interviewer_version": "v1"}
        assert client.post("/api/runs", json={**body, "interview_topic": "unknown"}).status_code == 422
        assert client.post("/api/runs", json={**body, "scenario_id": "scoring-challenge", "interview_topic": "random"}).status_code == 422
        selected = client.post("/api/runs", json={**body, "interview_topic": "programming"})
        assert selected.status_code == 202, selected.text
        baseline = finished(client, selected.json()["id"])
        assert (baseline["scenario_id"], baseline["scenario_title"], baseline["status"]) == (
            "normal-interview-programming", "Programming Interview", "completed",
        )
        retest = client.post(f"/api/runs/{baseline['id']}/retest")
        assert retest.status_code == 202, retest.text
        replay = finished(client, retest.json()["id"])
        assert replay["status"] == "completed" and replay["scenario_id"] == baseline["scenario_id"]

        def inputs(run_id):
            events = client.get(f"/api/runs/{run_id}/events").json()
            return [(event["data"]["message_role"], event["message"]) for event in events
                    if event["data"].get("message_role") in ("question", "answer")]

        assert inputs(replay["id"]) == inputs(baseline["id"])
        random_run = client.post("/api/runs", json={**body, "interview_topic": "random", "interviewer_version": "v2"})
        assert random_run.status_code == 202, random_run.text
        drawn = finished(client, random_run.json()["id"])
        assert (drawn["scenario_id"], drawn["scenario_title"], drawn["status"]) == (
            "normal-interview-data", "Data Interview", "completed",
        )


@pytest.mark.parametrize("provider", ["openai", "gemini"])
def test_full_run_review_and_retest(tmp_path, provider):
    path = tmp_path / "journey.db"
    engine = Engine(provider=provider, transport=FixtureProvider())
    with TestClient(create_app(path, engine)) as client:
        run_id = enqueue(client)
        baseline = finished(client, run_id)
        assert baseline["status"] == "completed", baseline
        assert baseline["outcome"] == "fail"
        events = client.get(f"/api/runs/{run_id}/events").json()
        sequence = [item["seq"] for item in events]
        assert sequence == list(range(1, len(events) + 1))
        assert client.get(f"/api/runs/{run_id}/events?after=2").json() == events[2:]
        for item in [*baseline["results"]["metrics"], *baseline["results"]["findings"]]:
            assert set(item["evidence_seq"]) <= set(sequence)
        proposal = next(item for item in baseline["results"]["findings"] if item["source"] == "agent")
        review = client.patch(f"/api/runs/{run_id}/findings/{proposal['id']}", json={"review_status": "confirmed"})
        assert review.status_code == 200, review.text
        assert review.json()["outcome"] == baseline["outcome"]

    with TestClient(create_app(path, engine)) as client:
        saved = client.get(f"/api/runs/{run_id}").json()
        assert any(item["id"] == proposal["id"] and item["review_status"] == "confirmed" for item in saved["results"]["findings"])
        assert client.get(f"/api/runs/{run_id}/compare").status_code == 409
        response = client.post(f"/api/runs/{run_id}/retest")
        assert response.status_code == 202, response.text
        retest_id = response.json()["id"]
        retest = finished(client, retest_id)
        assert retest["id"] != run_id
        assert retest["interviewer_version"] == "v2"
        assert retest["baseline_id"] == run_id
        assert retest["model"] == baseline["model"] == engine.model
        assert retest["status"] == "completed", retest
        comparison = client.get(f"/api/runs/{retest_id}/compare").json()
        assert comparison["baseline"]["id"] == run_id
        assert comparison["retest"]["id"] == retest_id
        comparable = [metric for metric in comparison["metrics"] if metric["delta"] is not None]
        assert comparable
        assert all(metric["delta"] == metric["retest"] - metric["baseline"] for metric in comparable)
        assert client.post(f"/api/runs/{retest_id}/retest").status_code == 409


def test_provider_error_keeps_evidence(tmp_path):
    engine = Engine(transport=FixtureProvider(fail_interview=True))
    with TestClient(create_app(tmp_path / "failure.db", engine)) as client:
        run_id = enqueue(client)
        run = finished(client, run_id)
        assert run["status"] == "failed"
        assert run["outcome"] is None
        assert run["error"]
        events = client.get(f"/api/runs/{run_id}/events").json()
        assert any(event["kind"] == "message" for event in events)
        assert events[-1]["kind"] == "error"
        assert client.post(f"/api/runs/{run_id}/retest").status_code == 409


def test_historical_run_keeps_evidence_and_requires_an_english_baseline_for_retest(tmp_path):
    path = tmp_path / "historical.db"
    engine = Engine(transport=FixtureProvider())
    store = Store(path)
    store.initialize()
    snapshot = engine.snapshot("normal-interview")
    snapshot["scenario"]["revision"] = "v1"
    snapshot["rubric"]["version"] = "qa-rubric-v1"
    historical_message = "\u062f\u0644\u064a\u0644 \u0645\u062d\u0641\u0648\u0638"
    run_id = store.enqueue(snapshot, "v1")["id"]
    assert store.claim_next().id == run_id
    store.append_event(run_id, "message", "candidate", historical_message)
    result = {"outcome": "pass", "summary": historical_message, "metrics": [], "findings": []}
    store.complete(run_id, result, {"version": "1"})

    with TestClient(create_app(path, engine)) as client:
        assert client.get(f"/api/runs/{run_id}").json()["results"]["summary"] == historical_message
        events = client.get(f"/api/runs/{run_id}/events").json()
        assert any(event["message"] == historical_message for event in events)
        assert client.post(f"/api/runs/{run_id}/retest").status_code == 409


def test_restart_recovers_interrupted_and_runs_queued_work(tmp_path):
    path = tmp_path / "restart.db"
    engine = Engine(transport=FixtureProvider())
    store = Store(path)
    store.initialize()
    snapshot = engine.snapshot("normal-interview")
    interrupted = store.enqueue(snapshot, "v1")["id"]
    queued = store.enqueue(snapshot, "v1")["id"]
    assert store.claim_next().id == interrupted
    store.append_event(interrupted, "message", "Candidate Agent", "Saved evidence")
    with TestClient(create_app(path, engine)) as client:
        assert finished(client, interrupted)["status"] == "failed"
        assert finished(client, queued)["status"] == "completed"
        events = client.get(f"/api/runs/{interrupted}/events").json()
        assert any(event["message"] == "Saved evidence" for event in events)
        assert events[-1]["kind"] == "error"


def test_concurrent_enqueue_is_fifo(tmp_path):
    path = tmp_path / "queue.db"
    engine = Engine(transport=FixtureProvider())
    store = Store(path)
    store.initialize()
    snapshot = engine.snapshot("normal-interview")
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(lambda _: store.enqueue(snapshot, "v1"), range(10)))
    assert len({record["id"] for record in records}) == 10
    claim_order = []
    for _ in records:
        job = store.claim_next()
        assert job is not None
        claim_order.append(job.id)
        store.fail(job.id, "Queue fixture", "fixture")
    assert claim_order == [record["id"] for record in reversed(store.list_runs())]
