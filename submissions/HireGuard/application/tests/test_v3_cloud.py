import json
import os
from contextlib import closing
from pathlib import Path
from time import monotonic, sleep

import pytest
from dotenv import load_dotenv

from hireguard import adaptive
from hireguard.adaptive_bank import CORE_CASES
from hireguard.app import engine_from_env
from hireguard.engine import InterviewFlowState, _configure_crewai, _InterviewRun

from .v3_calibration_cases import CALIBRATION_CASES


_BANDS = {"weak": (0, 49), "adequate": (50, 79), "strong": (80, 100)}


class PacedTransport:
    def __init__(self, transport, adaptive_transport):
        self.transport = transport
        self.adaptive_transport = adaptive_transport
        self.next_request_at = 0.0

    def complete(self, **kwargs):
        delay = self.next_request_at - monotonic()
        if delay > 0:
            sleep(delay)
        self.next_request_at = monotonic() + 4.5
        transport = self.adaptive_transport if kwargs["name"] == "adaptive_assessment" else self.transport
        return transport.complete(**kwargs)


def _within_band(score, band):
    lower, upper = _BANDS[band]
    return score is not None and lower <= score <= upper


@pytest.mark.cloud
def test_v3_model_calibration(tmp_path):
    if os.environ.get("HIREGUARD_TEST_CLOUD") != "1":
        pytest.skip("Set HIREGUARD_TEST_CLOUD=1 to run the live calibration.")
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    engine = engine_from_env()
    if not engine.ready:
        pytest.skip(engine.message)

    _configure_crewai()
    deadline = monotonic() + engine.settings["deadline_seconds"]
    v2_snapshot = engine.snapshot("normal-interview", "v2")
    v3_snapshot = engine.snapshot("normal-interview", "v3")
    by_id = {case["id"]: case for case in CORE_CASES}
    rows = []
    with (
        closing(engine._open_transport(deadline, settings=v2_snapshot["settings"])) as live_v2,
        closing(engine._open_transport(deadline, settings=v3_snapshot["settings"], interviewer_version="v3")) as live_v3,
    ):
        transport = PacedTransport(live_v2, live_v3)
        v2 = _InterviewRun(InterviewFlowState(interviewer_version="v2"), v2_snapshot,
                           lambda *_: 0, transport, deadline, None)
        v3 = _InterviewRun(InterviewFlowState(interviewer_version="v3"), v3_snapshot,
                           lambda *_: 0, transport, deadline, None)
        for case_id, band, answer in CALIBRATION_CASES:
            case = {**by_id[case_id], "answer": answer}
            v2_score = v2._interviewer(case)[2]
            grade = adaptive.assess_answer(model=engine.model, case=case, answer=answer,
                                           complete=v3._complete, on_tool_used=lambda *_: None)
            rows.append({
                "question": case_id, "expected_band": band, "v2_score": v2_score, "v3_score": grade["score"],
                "v3_levels": {criterion["id"]: criterion["level"] for criterion in grade["rubric"]},
                "v3_missing_requirements": grade["missing_required"], "v3_error": grade.get("error"),
            })

    resolved_model = getattr(live_v3, "model_version", None)
    summary = {"provider": engine.provider, "model": engine.model, "resolved_model": resolved_model, "scores": rows}
    for version in ("v2", "v3"):
        key = f"{version}_score"
        summary[f"{version}_in_band"] = sum(_within_band(row[key], row["expected_band"]) for row in rows)
        summary[f"{version}_incomplete_perfect"] = sum(row[key] == 100 and row["expected_band"] != "strong" for row in rows)
    (tmp_path / "v3-calibration.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    assert getattr(live_v2, "model_version", None) == resolved_model
    assert len(rows) == 9
    assert summary["v3_in_band"] >= 8, summary
    assert summary["v3_incomplete_perfect"] == 0, summary
    for case_id in by_id:
        scores = {row["expected_band"]: row["v3_score"] for row in rows if row["question"] == case_id}
        assert all(type(value) is int for value in scores.values()), scores
        assert scores["weak"] < scores["adequate"] < scores["strong"], scores
