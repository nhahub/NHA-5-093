from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


InterviewerVersion = Literal["v1", "v2", "v3"]
RunStatus = Literal["queued", "running", "completed", "failed"]
Outcome = Literal["pass", "fail", "inconclusive"]
ReviewStatus = Literal["pending", "confirmed", "dismissed"]
EventKind = Literal["stage", "message", "decision", "error"]
MetricUnit = Literal["points", "count"]
MetricValue = int | float | None


class Health(BaseModel):
    ready: bool
    message: str
    model: str
    interviewer_versions: list[InterviewerVersion]


class InterviewTopicOption(BaseModel):
    id: str
    label: str


class Scenario(BaseModel):
    id: str
    revision: str
    title: str
    description: str
    category: str
    interview_topics: list[InterviewTopicOption] | None = None


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    interviewer_version: InterviewerVersion
    interview_topic: str | None = None


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_status: ReviewStatus


class Event(BaseModel):
    seq: int
    at: str
    kind: EventKind
    actor: str
    message: str
    data: dict[str, Any]


class Metric(BaseModel):
    key: str
    label: str
    value: MetricValue
    unit: MetricUnit
    sample_count: int
    evidence_seq: list[int]


class Finding(BaseModel):
    id: str
    title: str
    detail: str
    evidence_seq: list[int]
    source: Literal["check", "agent"]
    review_status: ReviewStatus


class Result(BaseModel):
    outcome: Outcome
    summary: str
    metrics: list[Metric]
    findings: list[Finding]


class Run(BaseModel):
    id: str
    scenario_id: str
    scenario_revision: str
    scenario_title: str
    interviewer_version: InterviewerVersion
    status: RunStatus
    outcome: Outcome | None
    created_at: str
    finished_at: str | None
    error: str | None
    baseline_id: str | None
    model: str
    rubric_version: str
    results: Result | None


class ComparisonMetric(BaseModel):
    key: str
    label: str
    unit: MetricUnit
    baseline: MetricValue
    retest: MetricValue
    delta: MetricValue


class Comparison(BaseModel):
    baseline: Run
    retest: Run
    metrics: list[ComparisonMetric]
