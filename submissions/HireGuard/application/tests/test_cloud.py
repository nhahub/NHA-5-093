import os
from pathlib import Path
from time import monotonic, sleep

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient

from hireguard.app import create_app, engine_from_env

from .test_engine import execute


def _configured_engine():
    if os.environ.get("HIREGUARD_TEST_CLOUD") != "1":
        pytest.skip("Set HIREGUARD_TEST_CLOUD=1 to explicitly run the live provider smoke test.")
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    engine = engine_from_env()
    if not engine.ready:
        pytest.skip(engine.message)
    return engine


@pytest.mark.cloud
def test_live_interview_and_replay():
    engine = _configured_engine()
    original, original_events = execute(engine, "normal-interview")
    retest, retest_events = execute(engine, "normal-interview", "v2", original["replay"])
    assert original["replay"] == retest["replay"]
    for result, events in [(original, original_events), (retest, retest_events)]:
        assert result["outcome"] in {"pass", "fail", "inconclusive"}
        assert any(event["actor"] == "interviewer" and event["data"].get("message_role") == "feedback" for event in events)


@pytest.mark.cloud
def test_live_adaptive_interview(tmp_path):
    engine = _configured_engine()
    with TestClient(create_app(tmp_path / "live-adaptive.db", engine)) as client:
        start = client.post("/api/runs", json={"scenario_id": "normal-interview", "interviewer_version": "v3"})
        assert start.status_code == 202, start.text
        path = f"/api/runs/{start.json()['id']}"
        deadline = monotonic() + engine.settings["deadline_seconds"] + 15
        while True:
            response = client.get(path)
            response.raise_for_status()
            run = response.json()
            if run["status"] in {"completed", "failed"}:
                break
            assert monotonic() < deadline, "The live adaptive interview did not finish."
            sleep(1)

        assert run["status"] == "completed", run.get("error")
        events = client.get(f"{path}/events").json()
        by_seq = {event["seq"]: event for event in events}
        feedback = [event["data"] for event in events if event["data"].get("message_role") == "feedback"]
        average = next(metric for metric in run["results"]["metrics"] if metric["key"] == "interview-average")
        assert average["sample_count"] == 3 and isinstance(average["value"], int), feedback
        assert 3 <= len(feedback) <= 5
        unscored = [(data["case_id"], data.get("assessment_error")) for data in feedback if data["score"] is None]
        assert not unscored, unscored
        for scored in feedback:
            assert len(scored["rubric"]) == 4
            for criterion in (item for item in scored["rubric"] if item["points"] > 0):
                answer = by_seq[criterion["evidence_seq"][0]]
                assert answer["actor"] == "candidate"
                assert criterion["quote"] in answer["message"]

        pdf = client.get(f"{path}/report.pdf")
        assert pdf.status_code == 200, pdf.text if pdf.status_code != 200 else ""
        assert pdf.content.startswith(b"%PDF-")
        (tmp_path / "adaptive-report.pdf").write_bytes(pdf.content)
