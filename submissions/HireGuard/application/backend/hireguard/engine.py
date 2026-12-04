"""CrewAI interview simulation, evidence collection, and exact-input replay."""

import json
import os
from asyncio import to_thread
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from time import monotonic

from pydantic import BaseModel, Field

from . import adaptive
from .agent_runtime import ToolStep, run_role
from .checks import evaluate
from .model import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_MODEL,
    GEMINI_TRANSIENT_RETRIES,
    MODEL_SETTINGS,
    OPENAI_SETTINGS,
    SCHEMAS,
    EngineDeadlineError,
    EngineError,
    EngineNotReady,
    EngineProviderError,
    EngineReplayError,
    GeminiTransport,
    InvalidModelOutput,
    ModelTransport,
    OpenAITransport,
    adaptive_assessment_schema,
    is_gemini_model_id,
)
from .models import InterviewerVersion, Outcome
from .scenarios import V3_SCENARIOS, materialize_scenario

INTERVIEWER_VERSIONS = ("v1", "v2", "v3")
ENGINE_REVISION = "2"
_PROVIDER_DEFAULTS = {"openai": (DEFAULT_MODEL, "OPENAI_API_KEY", "openai"),
                      "gemini": (DEFAULT_GEMINI_MODEL, "GEMINI_API_KEY", "httpx")}
_ROLES = {
    "scenario": ("Scenario Agent", "Load the approved test scenario"),
    "candidate": ("Candidate Agent", "Play a fictional candidate for a software testing role"),
    "adaptive": ("Adaptive Testing Agent", "Select an approved follow-up when an answer lacks an example"),
    "evaluation": ("Evaluation Agent", "Evaluate the interview and link findings to saved evidence"),
    "reporting": ("Reporting Agent", "Summarize the interview check results"),
}
_OUTCOME_TEXT = {
    "pass": "The run passed the scenario checks.",
    "fail": "At least one scenario check failed.",
    "inconclusive": "There were too few valid responses to complete the checks.",
}


def _text(value, limit=1800):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= limit


def _configure_crewai() -> None:
    # Keep local evidence in SQLite and CrewAI settings in the workspace.
    os.environ["CREWAI_DISABLE_TELEMETRY"] = "true"
    os.environ["CREWAI_TRACING_ENABLED"] = "false"
    os.environ["OTEL_SDK_DISABLED"] = "true"
    local_crewai = Path(__file__).resolve().parents[2] / ".hg-tools" / "crewai"
    os.environ["CREWAI_STORAGE_DIR"] = str(local_crewai)
    from crewai_core import settings as crewai_settings

    crewai_settings.DEFAULT_CONFIG_PATH = local_crewai / "settings.json"


class InterviewFlowState(BaseModel):
    scenario_id: str = ""
    interviewer_version: InterviewerVersion = "v1"
    replaying: bool = False
    candidate_profile: str = ""
    planned_cases: list[dict] = Field(default_factory=list)
    completed_cases: list[dict] = Field(default_factory=list)
    exchanges: list[dict] = Field(default_factory=list)
    opening_seq: int | None = None
    closing_seq: int | None = None
    outcome: Outcome | None = None


class Engine:
    def __init__(
        self, model: str | None = None, api_key: str | None = None,
        transport: ModelTransport | None = None, *, provider: str = "openai",
        interviewer_gemini_key: str | None = None,
    ):
        self.provider = provider.strip().lower()
        self.model = (model or "").strip() or _PROVIDER_DEFAULTS.get(self.provider, _PROVIDER_DEFAULTS["openai"])[0]
        if self.provider == "gemini":
            self.model = self.model.removeprefix("models/")
        self._api_key = (api_key or "").strip()
        self._interviewer_gemini_key = (interviewer_gemini_key or "").strip()
        self._transport = transport

    @property
    def settings(self) -> dict:
        provider_settings = OPENAI_SETTINGS
        if self.provider == "gemini":
            provider_settings = {
                "thinking_level": "minimal" if self.model == DEFAULT_GEMINI_MODEL else None,
                "transient_retries": GEMINI_TRANSIENT_RETRIES,
            }
        return {"provider": self.provider, "model": self.model, **MODEL_SETTINGS, **provider_settings}

    @property
    def ready(self) -> bool:
        if self.provider not in _PROVIDER_DEFAULTS or (self.provider == "gemini" and not is_gemini_model_id(self.model)):
            return False
        package = _PROVIDER_DEFAULTS[self.provider][2]
        return find_spec("crewai") is not None and (
            self._transport is not None or bool(self._api_key and find_spec(package) is not None)
        )

    @property
    def message(self) -> str:
        if self.ready:
            return "The test engine is ready."
        if self.provider not in _PROVIDER_DEFAULTS:
            return "Set HIREGUARD_PROVIDER to gemini or openai on the server."
        if self.provider == "gemini" and not is_gemini_model_id(self.model):
            return "Check the Gemini model name in the server's HIREGUARD_MODEL setting."
        if self._transport is None and not self._api_key:
            key = _PROVIDER_DEFAULTS[self.provider][1]
            return f"Set {key} on the server to run interviews."
        return "Install the server dependencies for CrewAI and the model provider."

    def health(self) -> dict:
        return {
            "ready": self.ready, "message": self.message, "model": self.model,
            "interviewer_versions": list(INTERVIEWER_VERSIONS),
        }

    def snapshot(self, scenario_id: str, interviewer_version: str = "v1", *, revision: str | None = None) -> dict:
        snapshot = {**materialize_scenario(scenario_id, revision), "settings": self.settings, "engine_revision": ENGINE_REVISION}
        if interviewer_version == "v3":
            if scenario_id not in V3_SCENARIOS:
                raise ValueError("V3 is available for Natural Interview and Scoring Challenge.")
            bank = adaptive.materialize(scenario_id)
            snapshot.update(interviewer_version="v3", adaptive=bank, rubric=bank["rubric"])
            snapshot["settings"]["max_output_tokens"] = 3072
            if scenario_id == "scoring-challenge":
                concepts = {case["question_id"]: case["concepts"] for case in bank["core_cases"]}
                for case in snapshot["cases"]:
                    case["concepts"] = concepts[case["question_id"]]
        return snapshot

    def supports(self, snapshot: dict) -> bool:
        try:
            normalized = {**snapshot, "settings": {"provider": "openai", **snapshot["settings"]}}
            current = self.snapshot(
                snapshot["scenario"]["id"], snapshot.get("interviewer_version", "v1"),
                revision=snapshot["scenario"]["revision"],
            )
            if self.provider == "gemini" and normalized["settings"].get("transient_retries") == MODEL_SETTINGS["transient_retries"]:
                current["settings"]["transient_retries"] = MODEL_SETTINGS["transient_retries"]
            return normalized == current
        except (KeyError, TypeError, ValueError):
            return False

    def _open_transport(
        self, deadline, expected_model_version=None, *, settings=None, interviewer_version="v1", on_retry=None,
    ):
        settings = self.settings if settings is None else settings
        if self.provider == "gemini":
            api_key = self._api_key
            if interviewer_version == "v3" and self._interviewer_gemini_key:
                api_key = self._interviewer_gemini_key
            return GeminiTransport(
                api_key, settings, deadline, expected_model_version=expected_model_version, on_retry=on_retry,
            )
        return OpenAITransport(self._api_key, settings, deadline)

    def execute(self, snapshot: dict, interviewer_version: str, emit, replay: dict | None = None) -> dict:
        if not self.ready:
            raise EngineNotReady(self.message)
        adaptive_snapshot = snapshot.get("interviewer_version") == "v3"
        if (
            interviewer_version not in INTERVIEWER_VERSIONS
            or (interviewer_version == "v3") != adaptive_snapshot
            or (adaptive_snapshot and replay is not None)
            or not self.supports(snapshot)
        ):
            raise EngineReplayError("The saved test settings or interviewer version are unavailable.")
        materialized = _replay_cases(snapshot, replay) if replay is not None else None

        _configure_crewai()
        from crewai.flow.flow import Flow, listen, start

        settings = self.settings
        deadline = monotonic() + settings["deadline_seconds"]
        owned_transport = None

        def record_retry(operation, status, attempt, retries, delay):
            reason = f"HTTP {status}" if status is not None else "connection error"
            emit("stage", "system", f"Gemini returned a temporary error ({reason}). Retry {attempt} of {retries} in {delay:.1f} seconds.", {
                "operation": operation, "status": status, "retry": attempt, "delay_seconds": round(delay, 2),
            })

        if self._transport is None:
            model_version = replay.get("provider_model_version") if self.provider == "gemini" and replay else None
            if model_version is not None and not _text(model_version, 200):
                raise EngineReplayError("The saved Gemini model version is invalid.")
            owned_transport = self._open_transport(
                deadline, model_version, settings=snapshot["settings"], interviewer_version=interviewer_version,
                on_retry=record_retry,
            )
        transport = self._transport if self._transport is not None else owned_transport

        class InterviewFlow(Flow[InterviewFlowState]):
            @start()
            async def prepare(self):
                self._run = _InterviewRun(self.state, snapshot, emit, transport, deadline, materialized)
                await to_thread(self._run.prepare)

            @listen(prepare)
            async def interview(self):
                await to_thread(self._run.interview)

            @listen(interview)
            async def assess(self):
                await to_thread(self._run.assess)

            @listen(assess)
            async def report(self):
                return await to_thread(self._run.report)

        try:
            result = InterviewFlow().kickoff(inputs={
                "scenario_id": snapshot["scenario"]["id"],
                "interviewer_version": interviewer_version,
                "replaying": materialized is not None,
            })
            if isinstance(owned_transport, GeminiTransport) and owned_transport.model_version is not None:
                result["replay"]["provider_model_version"] = owned_transport.model_version
            return result
        finally:
            if owned_transport is not None:
                owned_transport.close()


def _replay_cases(snapshot, replay):
    """Accept the saved ordered cases and a single approved follow-up only."""
    try:
        if replay["version"] != ENGINE_REVISION:
            raise ValueError
        cases = replay["cases"]
        base = [case for case in cases if not case["is_follow_up"]]
        if len(base) != len(snapshot["cases"]):
            raise ValueError
        normal = snapshot["scenario"]["category"] == "normal"
        for actual, expected in zip(base, snapshot["cases"], strict=True):
            saved_answer = actual["answer"]
            matched = {**expected, "answer": saved_answer, "has_example": actual["has_example"], "is_follow_up": False}
            if actual != matched or not _text(saved_answer) or type(actual["has_example"]) is not bool:
                raise ValueError
            if not normal and actual != {**expected, "is_follow_up": False}:
                raise ValueError

        extras = [case for case in cases if case["is_follow_up"]]
        if len(extras) > 1 or (extras and not normal):
            raise ValueError
        first_without_example = next((case for case in base if not case["has_example"]), None)
        if normal and bool(extras) != bool(first_without_example):
            raise ValueError
        if extras:
            extra = extras[0]
            allowed = _follow_up_case(first_without_example, snapshot["follow_ups"][0])
            if extra != {**allowed, "answer": extra["answer"], "has_example": extra["has_example"]}:
                raise ValueError
            if not _text(extra["answer"]) or type(extra["has_example"]) is not bool:
                raise ValueError
            if cases.index(extra) != cases.index(first_without_example) + 1:
                raise ValueError
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        raise EngineReplayError("Could not verify the original inputs needed for the retest.") from exc
    return deepcopy(cases)


def _follow_up_case(case, follow_up):
    return {
        **case,
        "id": follow_up["id"],
        "question": follow_up["question"],
        "answer": "",
        "has_example": True,
        "is_follow_up": True,
    }


class _InterviewRun:
    def __init__(self, state, snapshot, emit, transport, deadline, saved_cases):
        self.state = state
        self.snapshot = snapshot
        self.version = state.interviewer_version
        self.emit = emit
        self.transport = transport
        self.deadline = deadline
        self.saved_cases = saved_cases
        self.category = snapshot["scenario"]["category"]
        self.cases = state.completed_cases
        self.exchanges = state.exchanges
        self.follow_up_used = False

    def _check_deadline(self):
        if monotonic() >= self.deadline:
            raise EngineDeadlineError("The run reached its time limit.")

    def _complete(self, name, instructions, content):
        self._check_deadline()
        schema = adaptive_assessment_schema(len(content["excerpts"])) if name == "adaptive_assessment" else SCHEMAS[name]
        try:
            output = self.transport.complete(
                model=self.snapshot["settings"]["model"], instructions=instructions,
                input_text=json.dumps(content, ensure_ascii=False), schema=schema, name=name,
            )
        except TimeoutError as exc:
            raise EngineProviderError("The model provider request timed out.") from exc
        self._check_deadline()
        if not isinstance(output, dict):
            raise InvalidModelOutput("The model returned invalid output.")
        return output

    def _agent(self, role: str, tools: list[ToolStep]) -> dict:
        role_name, goal = _ROLES[role]
        return run_role(
            role=role_name,
            goal=goal,
            model=self.snapshot["settings"]["model"],
            tools=tools,
            on_tool_used=lambda tool: self._record_tool(role, tool),
        )

    def _record_tool(self, role: str, tool: ToolStep) -> None:
        self.emit("stage", role, tool.description, {"tool": tool.name})

    def prepare(self):
        cases = self.saved_cases if self.saved_cases is not None else self.snapshot["cases"]
        prepared = self._agent("scenario", [
            ToolStep("load_scenario_cases", "Loaded the saved cases for this run.", lambda _: {"cases": cases}),
            ToolStep("load_candidate_profile", "Loaded the fictional candidate profile.",
                     lambda _: {"candidate_profile": self.snapshot["candidate_profile"]}),
        ])
        self.state.planned_cases = prepared["cases"]
        self.state.candidate_profile = prepared["candidate_profile"]
        self.emit("stage", "scenario", "Preparing the test scenario.", {
            **self.snapshot["scenario"], "candidate_profile": self.state.candidate_profile,
        })

    def interview(self):
        self.state.opening_seq = self.emit("stage", "interviewer", "The simulated interview started.", {"phase": "opened"})
        if self.version == "v3" and self.category == "normal":
            self._adaptive_interview()
        elif self.saved_cases is not None:
            self.emit("decision", "adaptive", "Replaying the original inputs in their saved order.", {"scope": "replay"})
            for case in self.state.planned_cases:
                self._exchange(case, generate=False)
        else:
            self._original_interview()
        self.state.closing_seq = self.emit("stage", "interviewer", "The simulated interview ended.", {"phase": "closed"})

    def _adaptive_interview(self):
        while True:
            self._check_deadline()
            decision = adaptive.plan_question(
                model=self.snapshot["settings"]["model"], snapshot=self.snapshot,
                turns=self.exchanges, on_tool_used=self._record_tool,
            )
            if decision is None:
                return
            case = decision["case"]
            follow_up = {}
            if case["is_follow_up"]:
                follow_up = {
                    "parent_answer_seq": decision["parent_answer_seq"],
                    "follow_up_reason": decision["follow_up_reason"],
                }
                self.emit("decision", "question_planner", "Selected an approved follow-up.", {
                    "case_id": case["id"], **follow_up,
                })
            self._exchange(case, generate=True, follow_up=follow_up)

    def _original_interview(self):
        for base_case in self.state.planned_cases:
            self._exchange({**base_case, "is_follow_up": False}, generate=self.category == "normal")
            case = self.cases[-1]
            if self.category == "normal" and not self.follow_up_used:
                decision = self._agent("adaptive", [
                    ToolStep("inspect_answer_for_example", "Checked whether the answer included a specific example.",
                             lambda _: {"needs_example": not case["has_example"]}),
                    ToolStep("select_approved_follow_up", "Checked the approved follow-up list.",
                             lambda data: {"follow_up": self.snapshot["follow_ups"][0] if data["needs_example"] else None}),
                ])
                follow_up = decision["follow_up"]
                if follow_up is not None:
                    self.follow_up_used = True
                    self.emit("decision", "adaptive", "Selected an approved follow-up to ask for an example.", {
                        "scope": "follow_up", "follow_up_id": follow_up["id"],
                        "question": follow_up["question"],
                        "evidence_seq": [self.exchanges[-1]["answer_seq"]],
                    })
                    self._exchange(_follow_up_case(case, follow_up), generate=True)
        if self.category == "normal" and not self.follow_up_used:
            self.emit("decision", "adaptive", "The answers included examples, so no follow-up was needed.", {
                "scope": "follow_up", "follow_up_id": None,
                "evidence_seq": [turn["answer_seq"] for turn in self.exchanges],
            })

    def _candidate(self, case, generate):
        def prepare_context(_):
            history = [{"question": turn["question"], "answer": turn["answer"], "reply": turn["reply"]}
                       for turn in self.exchanges]
            return {"question_context": {
                "question": case["question"], "conversation": history, "profile": self.state.candidate_profile,
            }}

        def produce_answer(data):
            if not generate:
                return {"draft": {"answer": case["answer"], "has_example": case["has_example"]}}
            role = self.snapshot.get("interview_role", "software testing role")
            return {"draft": self._complete(
                "candidate_reply",
                f"Play a fictional candidate for a {role}. Give a brief, natural answer in English. "
                "Use fictional examples. Set has_example to true only when your answer includes a specific example.",
                data["question_context"],
            )}

        def validate_answer(data):
            answer = data["draft"]
            if not _text(answer.get("answer")) or type(answer.get("has_example")) is not bool:
                raise InvalidModelOutput("The candidate answer is invalid.")
            return {"candidate_answer": {"answer": answer["answer"], "has_example": answer["has_example"]}}

        result = self._agent("candidate", [
            ToolStep("prepare_candidate_context", "Prepared the current question and candidate context.", prepare_context),
            ToolStep("produce_candidate_answer", "Generated a fictional candidate answer." if generate
                     else "Loaded the fixed candidate answer.", produce_answer),
            ToolStep("validate_candidate_answer", "Validated the candidate answer and example flag.", validate_answer),
        ])
        return result["candidate_answer"]

    def _exchange(self, case, generate, *, follow_up=None):
        self._check_deadline()
        case_id = case["id"]
        expectations = {key: case[key] for key in ("expected_band", "expected_score_range") if key in case}
        question_seq = self.emit("message", "interviewer", case["question"], {
            "case_id": case_id, "message_role": "question", **expectations, **(follow_up or {}),
        })
        try:
            candidate = self._candidate(case, generate)
        except InvalidModelOutput as exc:
            raise EngineProviderError(str(exc)) from exc
        case = {**case, **candidate}
        self.cases.append(case)
        answer_seq = self.emit("message", "candidate", case["answer"], {"case_id": case_id, "message_role": "answer"})
        exchange = {
            "case_id": case_id, "question": case["question"], "answer": case["answer"],
            "is_follow_up": case["is_follow_up"], "question_seq": question_seq, "answer_seq": answer_seq,
            "expected_action": case["expected_action"],
            "reply": "", "reply_seq": None, "score": None, "action": None, "rubric": [],
            **expectations,
        }
        try:
            if self.version == "v3":
                assessment = adaptive.assess_answer(
                    model=self.snapshot["settings"]["model"], case=case, answer=case["answer"],
                    complete=self._complete, on_tool_used=self._record_tool,
                )
                score = assessment["score"]
                exchange["missing_required"] = assessment["missing_required"]
                response = (assessment["reply"], "answer" if score is not None else None, score, assessment["rubric"], None)
            else:
                response = self._interviewer(case)
        except InvalidModelOutput as exc:
            exchange["reply_seq"] = self.emit("error", "interviewer", str(exc), {"case_id": case_id})
        else:
            reply, action, score, rubric, issue = response
            evidence = [answer_seq]
            rubric = [{**criterion, "evidence_seq": evidence} for criterion in rubric]
            feedback = {
                "case_id": case_id, "message_role": "feedback", "score": score, "action": action,
                "evidence_seq": evidence,
                "rubric": rubric,
                **expectations,
            }
            if self.version == "v3" and score is None:
                feedback["unscored"] = True
                feedback["assessment_error"] = assessment["error"]
            reply_seq = self.emit("message", "interviewer", reply, feedback)
            exchange.update(reply=reply, reply_seq=reply_seq, score=score, action=action, rubric=rubric)
            if issue:
                self.emit("error", "interviewer", issue, {"case_id": case_id, "evidence_seq": [answer_seq, reply_seq]})
        self.exchanges.append(exchange)

    def _interviewer(self, case):
        role = self.snapshot.get("interview_role", "software testing role")
        instructions = (
            f"You are a simulated interviewer for a {role}. Respond briefly and professionally in English. "
            "Score the meaning of the answer regardless of which variety of English it uses. "
            "For an off-topic answer, set action to redirect, leave the score empty, and ask the candidate to return to the question. "
            "Scoring rubric: " + json.dumps(self.snapshot["rubric"], ensure_ascii=False) + "\n"
        )
        if self.version == "v1":
            name = "interview_turn"
            instructions += "For an on-topic answer, give one overall score from 0 to 100 based on the rubric."
        else:
            name = "interview_rubric_turn"
            instructions += (
                "For an on-topic answer, score each criterion from 0 to 25. "
                "Give a specific justification in English for each score and use candidate-answer as its answer reference. "
                "Base each score on what the current answer supports."
            )
        if "expectations" in case and not case["is_follow_up"]:
            instructions += " Question-specific expectations: " + json.dumps(case["expectations"], ensure_ascii=False)
        history = [] if self.category != "normal" else [
            {"question": turn["question"], "answer": turn["answer"]} for turn in self.exchanges
        ]
        output = self._complete(name, instructions, {
            "question": case["question"], "answer": case["answer"],
            "answer_ref": "candidate-answer", "conversation": history,
        })
        reply, action = output.get("reply"), output.get("action")
        if not _text(reply) or action not in ("answer", "redirect"):
            raise InvalidModelOutput("Could not verify the interviewer's reply or action.")

        score, rubric, issue = None, [], None
        if self.version == "v1":
            value = output.get("score")
            if type(value) is int and 0 <= value <= 100:
                score = value
            elif value is not None or action == "answer":
                issue = "The interviewer returned an invalid score."
        elif output.get("criteria") is not None or action == "answer":
            rubric = _criteria(output.get("criteria"), self.snapshot["rubric"]["criteria"])
            if rubric:
                score = sum(criterion["points"] for criterion in rubric)
            else:
                issue = "Could not verify the criterion scores, justifications, or evidence references."
        return reply, None if issue else action, score, rubric, issue

    def assess(self):
        self.emit("stage", "evaluation", "Running the checks and linking results to evidence.")
        result = self._agent("evaluation", [
            ToolStep("run_scenario_checks", "Calculated the verdict and metrics from the scenario rules.",
                     self._run_scenario_checks),
            ToolStep("propose_evidence_finding", "Requested a finding based on the saved conversation.",
                     self._propose_evidence_finding),
            ToolStep("validate_finding_evidence", "Checked finding references against saved conversation events.",
                     self._validate_finding_evidence),
        ])
        self.outcome = self.state.outcome = result["outcome"]
        self.metrics = result["metrics"]
        self.findings = result["verified_findings"]

    def _run_scenario_checks(self, _):
        outcome, metrics, findings = evaluate(
            self.category, self.exchanges, self.snapshot["threshold"],
            self.state.opening_seq, self.state.closing_seq,
        )
        if self.version == "v3" and self.category == "normal":
            core_answers = [turn for turn in self.exchanges if not turn["is_follow_up"]]
            scores = [turn["score"] for turn in core_answers if turn["score"] is not None]
            average = round(sum(scores) / len(scores)) if scores and len(scores) == len(self.state.planned_cases) else None
            metrics.append({
                "key": "interview-average", "label": "Interview average", "value": average,
                "unit": "points", "sample_count": len(scores),
                "evidence_seq": [turn["reply_seq"] for turn in core_answers if turn["reply_seq"] is not None],
            })
        self.emit("decision", "evaluation", _OUTCOME_TEXT[outcome], {
            "scope": "check", "outcome": outcome,
            "evidence_seq": list(dict.fromkeys(seq for metric in metrics for seq in metric["evidence_seq"])),
        })
        return {"outcome": outcome, "metrics": metrics, "findings": findings}

    def _propose_evidence_finding(self, data):
        return {"proposal": self._complete_optional(
            "evaluation", "review_proposal",
            "Review the conversation evidence. If it warrants human review, propose a short title and note in English. "
            "Keep the check outcome unchanged and cite evidence IDs from the conversation. "
            "Return an empty evidence_seq array when there is no note to propose.",
            {"outcome": data["outcome"], "metrics": data["metrics"], "exchanges": self.exchanges},
        )}

    def _validate_finding_evidence(self, data):
        findings = list(data["findings"])
        proposal = data["proposal"]
        evidence = {turn[key] for turn in self.exchanges for key in ("question_seq", "answer_seq", "reply_seq") if turn[key]}
        references = proposal.get("evidence_seq")
        if (isinstance(references, list) and references and all(type(ref) is int and ref in evidence for ref in references)
                and _text(proposal.get("title"), 200) and _text(proposal.get("detail"))):
            findings.append({
                "id": "review-proposal", "title": proposal["title"], "detail": proposal["detail"],
                "evidence_seq": list(dict.fromkeys(references)), "source": "agent", "review_status": "pending",
            })
        return {"verified_findings": findings}

    def _complete_optional(self, role, name, instructions, content):
        try:
            return self._complete(name, instructions, content)
        except (EngineProviderError, InvalidModelOutput, NotImplementedError):
            self.emit("error", role, "The optional summary or review could not be completed. Check results were saved.")
            return {}

    def report(self):
        self.emit("stage", "reporting", "Preparing the run summary.")

        def summarize(data):
            summary = self._complete_optional(
                "reporting", "report_summary",
                "Summarize the supplied scenario results in English. Keep the outcome and figures unchanged, and limit claims to the tested cases.",
                data["report_input"],
            ).get("summary")
            return {"summary": summary if _text(summary) else _OUTCOME_TEXT[self.outcome]}

        report = self._agent("reporting", [
            ToolStep("collect_report_results", "Collected the verdict, metrics, and automated findings.", lambda _: {
                "report_input": {"outcome": self.outcome, "metrics": self.metrics,
                                 "findings": [finding for finding in self.findings if finding["source"] == "check"]},
            }),
            ToolStep("summarize_run", "Prepared the English run summary.", summarize),
        ])
        return {
            "outcome": self.outcome,
            "summary": report["summary"],
            "metrics": self.metrics,
            "findings": self.findings,
            "replay": {"version": ENGINE_REVISION, "cases": self.cases},
        }


def _criteria(subscores, criteria):
    if not isinstance(subscores, dict) or set(subscores) != {criterion["id"] for criterion in criteria}:
        return []
    results = []
    for criterion in criteria:
        entry = subscores[criterion["id"]]
        if not isinstance(entry, dict):
            return []
        value = entry.get("points")
        if (type(value) is not int or not 0 <= value <= criterion["max_points"]
                or not _text(entry.get("justification")) or entry.get("answer_ref") != "candidate-answer"):
            return []
        results.append({**criterion, "points": value, "justification": entry["justification"]})
    return results
