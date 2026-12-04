import pytest

from hireguard.engine import Engine

from .provider import FixtureProvider
from .test_engine import execute


ROLE_TOOLS = {
    "scenario": ("load_scenario_cases", "load_candidate_profile"),
    "candidate": ("prepare_candidate_context", "produce_candidate_answer", "validate_candidate_answer"),
    "adaptive": ("inspect_answer_for_example", "select_approved_follow_up"),
    "evaluation": ("run_scenario_checks", "propose_evidence_finding", "validate_finding_evidence"),
    "reporting": ("collect_report_results", "summarize_run"),
}


def _tool_stages(events):
    stages = [event for event in events if "tool" in event["data"]]
    assert all(event["kind"] == "stage" for event in stages)
    return [(event["actor"], event["data"]["tool"]) for event in stages]


@pytest.fixture
def crewai_tools(monkeypatch):
    from crewai import Agent
    from crewai.tools import BaseTool

    registrations = []
    invocations = []
    original_init = Agent.__init__
    original_run = BaseTool.run

    def observe_registration(agent, *args, **kwargs):
        original_init(agent, *args, **kwargs)
        assert all(isinstance(tool, BaseTool) for tool in agent.tools)
        registrations.append(frozenset(tool.name for tool in agent.tools))

    def observe_invocation(tool, *args, **kwargs):
        invocations.append(tool.name)
        return original_run(tool, *args, **kwargs)

    monkeypatch.setattr(Agent, "__init__", observe_registration)
    monkeypatch.setattr(BaseTool, "run", observe_invocation)
    return registrations, invocations


def test_crewai_dispatches_role_tools_on_a_run_and_retest(crewai_tools):
    registrations, invocations = crewai_tools
    provider = FixtureProvider()
    engine = Engine(transport=provider)

    baseline, events = execute(engine, "normal-interview")
    assert baseline["outcome"] == "fail"
    stages = _tool_stages(events)
    assert set(registrations) == {frozenset(tools) for tools in ROLE_TOOLS.values()}
    assert set(stages) == {(role, tool) for role, tools in ROLE_TOOLS.items() for tool in tools}
    assert [tool for _, tool in stages] == invocations
    original_inputs = [
        (item["question"], item["answer"]) for name, item in provider.calls if name == "interview_turn"
    ]
    assert len(original_inputs) == 4

    provider.calls.clear()
    invocations.clear()
    retest, events = execute(engine, "normal-interview", "v2", baseline["replay"])
    assert retest["outcome"] == "pass"
    stages = _tool_stages(events)
    assert set(stages) == {(role, tool) for role, tools in ROLE_TOOLS.items() if role != "adaptive" for tool in tools}
    assert [tool for _, tool in stages] == invocations
    assert not any(name == "candidate_reply" for name, _ in provider.calls)
    retest_inputs = [
        (item["question"], item["answer"]) for name, item in provider.calls if name == "interview_rubric_turn"
    ]
    assert retest_inputs == original_inputs


def test_benchmark_tools_preserve_fixed_inputs_and_score_spread():
    provider = FixtureProvider([70, 76, 75, 81, 77])
    result, events = execute(Engine(transport=provider), "scoring-consistency")

    assert result["outcome"] == "fail"
    spread = next(metric for metric in result["metrics"] if metric["key"] == "score-spread")
    assert (spread["value"], spread["sample_count"]) == (11, 5)
    assert ("evaluation", "run_scenario_checks") in _tool_stages(events)
    interviews = [item for name, item in provider.calls if name == "interview_turn"]
    assert len(interviews) == 5
    assert all(item == interviews[0] for item in interviews)
    assert not any(name == "candidate_reply" for name, _ in provider.calls)
