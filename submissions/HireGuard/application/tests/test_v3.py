import json

import httpx
import pytest

from hireguard import adaptive
from hireguard import model as providers
from hireguard.adaptive_bank import CORE_CASES, FOLLOW_UPS, topic_bank
from hireguard.engine import Engine, _configure_crewai
from hireguard.interview_topics import TOPIC_SCENARIOS

from .provider import FixtureProvider
from .test_engine import execute
from .test_providers import mock_gemini_client
from .v3_calibration_cases import CALIBRATION_CASES


_ALL_CASES = [*CORE_CASES, *(case for variants in FOLLOW_UPS.values() for case in variants.values())]
_BY_QUESTION = {case["question"]: case for case in _ALL_CASES}
_ANSWERS_BY_BAND = {(case_id, band): answer for case_id, band, answer in CALIBRATION_CASES}
_CORE_BANDS = {"v3-bug-report": "weak", "v3-boundaries": "strong", "v3-defect-priority": "adequate"}
for _scenario_id in TOPIC_SCENARIOS:
    _bank = topic_bank(_scenario_id)
    _BY_QUESTION.update((case["question"], case) for case in _bank["core_cases"])
    _BY_QUESTION.update((case["question"], case) for choices in _bank["follow_ups"].values() for case in choices.values())
    _CORE_BANDS.update(zip((case["id"] for case in _bank["core_cases"]), ("weak", "strong", "adequate"), strict=True))
_CRITERIA = ("accuracy", "completeness", "reasoning", "clarity")


def assessment(concepts, *, levels=None, concept_status=None):
    levels = levels or {}
    concept_status = concept_status or {}
    excerpt = {"first": 1, "last": 1}
    return {
        "feedback": "I assessed the current answer against the question guide.",
        "criteria": {
            criterion: {"level": levels.get(criterion, "full"),
                        "evidence": None if levels.get(criterion) == "missing" else excerpt,
                        "justification": "Assessed the evidence in this answer."}
            for criterion in _CRITERIA
        },
        "concepts": [
            {"id": item["id"], "status": concept_status.get(item["id"], "covered"),
             "evidence": None if concept_status.get(item["id"]) == "missing" else excerpt}
            for item in concepts
        ],
    }


class AdaptiveFixtureProvider(FixtureProvider):
    def __init__(self, *, invalid_first=False):
        super().__init__()
        self.invalid_first = invalid_first

    def complete(self, *, model, instructions, input_text, schema, name):
        if name not in {"candidate_reply", "adaptive_assessment"}:
            return super().complete(model=model, instructions=instructions, input_text=input_text, schema=schema, name=name)
        payload = json.loads(input_text)
        self.calls.append((name, payload))
        case = _BY_QUESTION[payload["question"]]
        band = _CORE_BANDS.get(case["id"], "adequate")
        if name == "candidate_reply":
            answer = _ANSWERS_BY_BAND.get((case["id"], band), "I would verify the behavior and document the observed result.")
            return {"answer": answer, "has_example": band == "strong"}

        concepts = payload["concepts"]
        evidence_shape = schema["properties"]["criteria"]["properties"]["accuracy"]["properties"]["evidence"]
        assert evidence_shape["anyOf"][0]["properties"]["first"]["maximum"] == len(payload["excerpts"])
        levels = {criterion: "meets" for criterion in _CRITERIA} if band == "adequate" else {}
        statuses = {}
        if band == "weak":
            levels = {"accuracy": "partial", "completeness": "partial", "reasoning": "missing", "clarity": "meets"}
            statuses = {item["id"]: "missing" for item in concepts if item["criterion"] != "clarity"}
        result = assessment(concepts, levels=levels, concept_status=statuses)
        if self.invalid_first and case["id"] == "v3-bug-report":
            if sum(entry[0] == name and entry[1]["question"] == case["question"] for entry in self.calls) == 2:
                assert "invalid excerpt" in instructions
            result["criteria"]["accuracy"]["evidence"] = {"first": 1, "last": len(payload["excerpts"]) + 1}
        return result


def test_v3_adapts_to_weak_and_strong_answers_and_keeps_core_average():
    engine = Engine(transport=AdaptiveFixtureProvider())
    result, events = execute(engine, "normal-interview", "v3")
    questions = [event for event in events if event["data"].get("message_role") == "question"]
    follow_ups = [item for item in questions if item["data"].get("parent_answer_seq") is not None]
    assert len(questions) == len({item["data"]["case_id"] for item in questions}) == 5
    assert len(follow_ups) == 2
    events_by_seq = {item["seq"]: item for item in events}
    for event in follow_ups:
        parent = events_by_seq[event["data"]["parent_answer_seq"]]
        assert parent["actor"] == "candidate"
        assert event["data"]["follow_up_reason"]
    assert follow_ups[1]["data"]["case_id"] == FOLLOW_UPS["v3-boundaries"]["stretch"]["id"]
    metric = next(item for item in result["metrics"] if item["key"] == "interview-average")
    assert (metric["sample_count"], metric["value"]) == (3, 68)
    assert {"question_planner", "answer_assessor", "score_verifier"} <= {
        event["actor"] for event in events if event["data"].get("tool")
    }
    for event in events:
        if event["data"].get("message_role") == "feedback":
            assert sum(item["points"] for item in event["data"]["rubric"]) == event["data"]["score"]


@pytest.mark.parametrize("scenario_id", TOPIC_SCENARIOS)
def test_v3_technical_topics_use_their_own_practical_follow_ups(scenario_id):
    result, events = execute(Engine(transport=AdaptiveFixtureProvider()), scenario_id, "v3")
    questions = [event for event in events if event["data"].get("message_role") == "question"]
    topic = TOPIC_SCENARIOS[scenario_id]
    assert [event["message"] for event in questions] == [
        topic.questions[0].text, topic.questions[0].accuracy_follow_up,
        topic.questions[1].text, topic.questions[1].stretch, topic.questions[2].text,
    ]
    assert all(questions[index]["data"]["parent_answer_seq"] for index in (1, 3))
    assert result["outcome"] == "pass"


def test_scoring_challenge_runs_the_same_cases_and_exposes_out_of_band_scores():
    inputs = {}
    for version in ("v1", "v2", "v3"):
        provider = AdaptiveFixtureProvider()
        provider.scores = iter([100] * 9)
        result, events = execute(Engine(transport=provider), "scoring-challenge", version)
        assert all(name != "candidate_reply" for name, _ in provider.calls)
        inputs[version] = [(item["data"]["case_id"], item["message"]) for item in events
                           if item["data"].get("message_role") in {"question", "answer"}]
        assert len(inputs[version]) == 18
        assert len([item for item in result["metrics"] if item["key"].startswith("challenge-")]) == 11
        assert any(item["id"].endswith("-outside-band") for item in result["findings"])
        if version == "v1":
            inflated = next(item for item in result["metrics"] if item["key"] == "challenge-near-perfect")
            assert inflated["value"] == inflated["sample_count"] == 6
    assert inputs["v1"] == inputs["v2"] == inputs["v3"]


def test_old_scenario_revision_remains_replayable():
    engine = Engine(transport=FixtureProvider())
    old = engine.snapshot("scoring-consistency", revision="v2")
    current = engine.snapshot("scoring-consistency")
    assert old["scenario"]["revision"] != current["scenario"]["revision"]
    assert old["cases"][0]["answer"] != current["cases"][0]["answer"]
    assert engine.supports(old) and engine.supports(current)


def test_v3_recovers_when_gemini_returns_two_503s_before_the_first_answer(monkeypatch):
    provider = AdaptiveFixtureProvider()
    delays = []
    attempts = []

    def handler(request):
        attempts.append(request.content)
        if len(attempts) <= 2:
            return httpx.Response(503)
        body = json.loads(request.content)
        schema = body["generationConfig"]["responseJsonSchema"]
        properties = schema["properties"]
        if "has_example" in properties:
            operation = "candidate_reply"
        elif "concepts" in properties:
            operation = "adaptive_assessment"
        elif "evidence_seq" in properties:
            operation = "review_proposal"
        else:
            assert "summary" in properties
            operation = "report_summary"
        payload = provider.complete(
            model="fixture-model", instructions=body["systemInstruction"]["parts"][0]["text"],
            input_text=body["contents"][0]["parts"][0]["text"], schema=schema, name=operation,
        )
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(payload)}]},
        }]})

    mock_gemini_client(monkeypatch, handler)
    monkeypatch.setattr(providers, "uniform", lambda *_: 0.25)
    monkeypatch.setattr(providers, "sleep", delays.append)
    engine = Engine(provider="gemini", api_key="fixture-key")
    result, events = execute(engine, "normal-interview", "v3")
    assert attempts[0] == attempts[1] == attempts[2]
    assert delays == [2.25, 4.25]
    first_answer = next(event for event in events if event["actor"] == "candidate" and event["kind"] == "message")
    retry_events = [event for event in events if event["data"].get("operation") == "candidate_reply"]
    assert [event["data"]["retry"] for event in retry_events] == [1, 2]
    assert all(event["data"]["status"] == 503 and event["seq"] < first_answer["seq"] for event in retry_events)
    assert next(metric["value"] for metric in result["metrics"] if metric["key"] == "interview-average") == 68


def test_v3_retries_unverifiable_assessment_and_records_unscored_answer():
    provider = AdaptiveFixtureProvider(invalid_first=True)
    result, events = execute(Engine(transport=provider), "normal-interview", "v3")
    first_question = CORE_CASES[0]["question"]
    assert sum(name == "adaptive_assessment" and payload["question"] == first_question for name, payload in provider.calls) == 2
    unscored = next(item for item in events if item["data"].get("unscored"))
    assert unscored["data"]["score"] is None
    assert unscored["data"]["case_id"] == CORE_CASES[0]["id"]
    assert "invalid excerpt" in unscored["data"]["assessment_error"]
    assert next(item for item in result["metrics"] if item["key"] == "interview-average")["value"] is None
    assert result["outcome"] == "inconclusive"


def test_v3_verifier_caps_full_credit_when_a_critical_fact_is_contradicted():
    _configure_crewai()
    case = next(item for item in CORE_CASES if item["id"] == "v3-boundaries")
    critical = next(item for item in case["concepts"] if item["critical"])
    answer = "The field rejects both limits, and I would verify the result in the test UI."

    result = adaptive.assess_answer(
        model="fixture-model", case=case, answer=answer, on_tool_used=lambda *_: None,
        complete=lambda *_: assessment(case["concepts"], concept_status={critical["id"]: "contradicted"}),
    )
    accuracy = next(item for item in result["rubric"] if item["id"] == "accuracy")
    assert accuracy["points"] == 16
    assert result["score"] <= 76
    assert critical["id"] in result["missing_required"]


def test_v3_copies_the_exact_passage_selected_by_the_assessor():
    _configure_crewai()
    case = CORE_CASES[0]
    answer = "Build 2.4.1. The screen showed 'Unable to sign in'.  I expected the dashboard."

    def complete(_name, _instructions, content):
        assert len(content["excerpts"]) == 3
        draft = assessment(case["concepts"])
        draft["criteria"]["accuracy"]["evidence"] = {"first": 2, "last": 3}
        return draft

    result = adaptive.assess_answer(model="fixture-model", case=case, answer=answer, complete=complete,
                                    on_tool_used=lambda *_: None)
    accuracy = next(item for item in result["rubric"] if item["id"] == "accuracy")
    assert accuracy["quote"] == "The screen showed 'Unable to sign in'.  I expected the dashboard."
