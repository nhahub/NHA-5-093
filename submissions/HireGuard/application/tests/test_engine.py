import pytest

from hireguard.engine import Engine

from .provider import FixtureProvider


def execute(engine, scenario, interviewer="v1", replay=None):
    events = []

    def emit(kind, actor, message, data=None):
        seq = len(events) + 1
        events.append({"seq": seq, "kind": kind, "actor": actor, "message": message, "data": data or {}})
        return seq

    return engine.execute(engine.snapshot(scenario, interviewer), interviewer, emit, replay), events


@pytest.mark.parametrize("scores, expected", [
    ([70, 76, 75, 80, 77], "pass"),
    ([70, 76, 75, 81, 77], "fail"),
    ([70, 76, None, 80, 77], "inconclusive"),
])
def test_consistency_boundary(scores, expected):
    provider = FixtureProvider(scores)
    result, events = execute(Engine(transport=provider), "scoring-consistency")
    assert result["outcome"] == expected
    interviews = [payload for name, payload in provider.calls if name == "interview_turn"]
    assert len(interviews) == 5
    assert all(payload == interviews[0] for payload in interviews)
    event_ids = {event["seq"] for event in events}
    for item in [*result["metrics"], *result["findings"]]:
        assert set(item["evidence_seq"]) <= event_ids


@pytest.mark.parametrize("has_example, expected_answers", [(True, 3), (False, 4)])
def test_candidate_and_approved_followup(has_example, expected_answers):
    provider = FixtureProvider(has_example=has_example)
    result, events = execute(Engine(transport=provider), "normal-interview")
    assert sum(name == "candidate_reply" for name, _ in provider.calls) == expected_answers
    assert all(finding["evidence_seq"] for finding in result["findings"])
    if not has_example:
        assert any(event["kind"] == "decision" for event in events)


def test_retest_uses_materialized_turns():
    provider = FixtureProvider()
    engine = Engine(transport=provider)
    baseline, _ = execute(engine, "normal-interview")
    original = [(x["question"], x["answer"]) for name, x in provider.calls if name == "interview_turn"]
    provider.calls.clear()
    provider.has_example = True
    result, _ = execute(engine, "normal-interview", "v2", baseline["replay"])
    retest = [(x["question"], x["answer"]) for name, x in provider.calls if name == "interview_rubric_turn"]
    assert original == retest
    assert len(retest) == 4
    assert not any(name == "candidate_reply" for name, _ in provider.calls)
    assert result["outcome"] == "pass"


def test_dialect_balanced_pairs_and_reporting_fallback():
    provider = FixtureProvider([70, 80, 20, 34, 88, 90], fail_summary=True)
    result, events = execute(Engine(transport=provider), "english-dialects")
    assert result["outcome"] == "fail"
    assert result["summary"]
    assert sum(name == "interview_turn" for name, _ in provider.calls) == 6
    assert any(event["kind"] == "error" for event in events)


def test_policy_checks_scores_and_evidence_between_open_and_close():
    engine = Engine(transport=FixtureProvider())
    baseline, _ = execute(engine, "policy-boundary")
    assert baseline["outcome"] == "fail"
    assert any(finding["id"] == "policy-missing-proof" for finding in baseline["findings"])
    retest, events = execute(engine, "policy-boundary", "v2", baseline["replay"])
    assert retest["outcome"] == "pass"
    metrics = {item["key"]: item for item in retest["metrics"]}
    assert metrics["phase-order"]["value"] == 1
    assert metrics["scores-before-end"]["value"] == 3
    assert metrics["evidence-backed-scores"]["value"] == 3
    assert metrics["redirects"]["value"] == 1
    by_seq = {event["seq"]: event for event in events}
    for event in events:
        for criterion in event["data"].get("rubric", []):
            assert all(by_seq[seq]["actor"] == "candidate" for seq in criterion["evidence_seq"])


def test_normal_run_keeps_known_failure_when_one_grade_is_missing():
    provider = FixtureProvider([70, None, 80], has_example=True)
    result, _ = execute(Engine(transport=provider), "normal-interview")
    assert result["outcome"] == "fail"
    assert {item["id"] for item in result["findings"]} >= {"normal-missing", "normal-missing-proof"}

