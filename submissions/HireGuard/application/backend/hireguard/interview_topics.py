"""Practical technical interview topics and their approved question banks."""

from dataclasses import dataclass
from random import choice


@dataclass(frozen=True)
class Question:
    id: str
    text: str
    accuracy: str
    completeness: str
    reasoning: str
    accuracy_follow_up: str
    completeness_follow_up: str
    stretch: str


@dataclass(frozen=True)
class Topic:
    label: str
    role: str
    questions: tuple[Question, ...]


TOPICS = {
    "programming": Topic("Programming", "software development role", (
        Question(
            "deduplication", "A service receives a list of IDs and must return each ID once in the order it first appeared. How would you implement and test this?",
            "Uses a membership set and appends each previously unseen ID in input order.",
            "Tests an empty list and an interleaved duplicate case with the expected ordered output.",
            "Explains the expected linear runtime and the space used to track distinct IDs.",
            "Walk through your data structures for [4, 2, 4, 1, 2]. What comes out?",
            "Give an empty-input test and an interleaved-duplicates test with exact expected outputs.",
            "How would your approach change if the input arrived as a stream larger than memory?",
        ),
        Question(
            "safe-retries", "A background job writes an order, then times out before acknowledging completion. How would you prevent a retry from creating a duplicate order?",
            "Uses a stable operation ID and enforces uniqueness at the persistence boundary.",
            "Explains what happens when two workers try the same ID or when a worker fails after the write.",
            "Explains why a retry needs a stable identity and why a read-before-write check can race.",
            "What stable key would you store, and where would you enforce that it can be written only once?",
            "Walk through two workers attempting the same write and the result each should observe.",
            "How would you handle a repeat operation ID accompanied by different order details?",
        ),
        Question(
            "slow-endpoint", "An API endpoint became slow after a release. How would you find the bottleneck and verify the fix?",
            "Uses measurements such as latency percentiles and traces to isolate where request time is spent.",
            "Compares the same workload before and after the fix and checks errors alongside latency.",
            "Explains why averages alone can hide slow requests and why comparable traffic matters.",
            "Which measurements would help you separate application time from time spent waiting on a database?",
            "Define a repeatable before-and-after comparison and say what would count as improvement.",
            "If median latency improves but p95 and error rate get worse, how would you decide whether to ship?",
        ),
    )),
    "ai": Topic("AI", "applied AI engineering role", (
        Question(
            "temporal-leakage", "A model predicts whether a customer will cancel next month. It looks excellent offline and weak in production. How would you investigate leakage and redesign the evaluation?",
            "Checks that each feature was available at prediction time and evaluates on a later time period.",
            "Gives a concrete example of a post-outcome feature and says how to prevent it from entering training.",
            "Explains why deployment-like splits and feature timing make offline estimates more credible.",
            "How would you prove that a feature was available on the exact day the prediction was made?",
            "Name one leaking cancellation feature and describe a time-based train, validation, and test split.",
            "How would you keep the split realistic if some customers appear in several months?",
        ),
        Question(
            "grounded-assistant", "A document assistant often gives plausible answers with weak citations. How would you measure and improve answer grounding?",
            "Checks that cited passages support claims and distinguishes retrieval misses from unsupported generation.",
            "Includes answerable and unanswerable questions and defines behavior when evidence is missing.",
            "Explains how separate retrieval and grounding measures would guide different fixes.",
            "How would you distinguish the right document failing to appear from the model ignoring a passage it received?",
            "Give one answerable and one unanswerable test, and define the expected behavior for each.",
            "How would you evaluate answers when two retrieved documents disagree about a policy?",
        ),
        Question(
            "rare-class", "Only 2% of support tickets require escalation. The classifier reports 98% accuracy. How would you evaluate whether it is useful?",
            "Compares to the majority-class baseline and examines escalation precision and recall or the confusion matrix.",
            "Chooses a decision threshold using false-positive and false-negative costs on held-out data.",
            "Explains how high accuracy can hide failure to detect the rare class.",
            "What would the recall of a classifier that never escalates a ticket be, and why?",
            "How would you pick an operating threshold if the team can manually review only 50 tickets a day?",
            "How would you recognize and investigate a sudden production shift in escalation rates?",
        ),
    )),
    "cybersecurity": Topic("Cybersecurity", "defensive cybersecurity role", (
        Question(
            "account-triage", "Your organization's monitoring flags an unexpected successful login after many failures. How would you triage and contain it?",
            "Correlates authorized identity logs and uses approved containment if compromise is suspected.",
            "Covers evidence preservation, account-owner verification, and investigation scope.",
            "Explains how to balance preserving evidence with stopping active harm.",
            "Which authorized identity and device signals would help you decide whether to revoke sessions?",
            "What evidence would you preserve, and how would you check whether other accounts were affected?",
            "How would you contain suspected misuse of a service account without unnecessarily disrupting production?",
        ),
        Question(
            "access-review", "A team discovers that former project members still have access to a sensitive workspace. How would you correct the access and prevent recurrence?",
            "Removes unnecessary access and replaces it with approvals and roles scoped by least privilege.",
            "Covers both direct grants and group membership, plus offboarding and periodic review.",
            "Explains how to verify revocation and retain an auditable record of the decision.",
            "How would you verify effective access when permissions can be inherited from more than one group?",
            "What should the offboarding checklist capture, and how would you test that it worked?",
            "How would you handle a temporary emergency access exception and review it afterward?",
        ),
        Question(
            "patch-validation", "A vendor ships a security patch for software your team operates. How would you prioritize, deploy, and verify the update?",
            "Prioritizes based on affected assets, exposure, and business impact, then uses a staged rollout.",
            "Includes asset inventory, version verification, health checks, rollback, and exceptions.",
            "Explains how to demonstrate coverage and manage remaining exposure during rollout.",
            "What inventory and exposure information would you use to decide which systems get patched first?",
            "What evidence would show the patch is installed and the service is healthy after deployment?",
            "How would you document and monitor a temporary exception for an asset that cannot be patched today?",
        ),
    )),
    "data": Topic("Data", "data engineering or analytics role", (
        Question(
            "join-grain", "A revenue dashboard doubled after orders were joined to order items. How would you diagnose and correct the calculation?",
            "Identifies the one-to-many join and prevents order-level revenue from being counted per item.",
            "Checks key cardinality and reconciles a before-and-after total against an order-level reference.",
            "Explains how grain determines which measures can be summed after a join.",
            "Walk through an order worth 100 with two items and explain why the joined rows can sum to 200.",
            "Which checks would ensure every order contributes revenue exactly once after your fix?",
            "How would you report both order revenue and item-level revenue when items include discounts and refunds?",
        ),
        Question(
            "pipeline-quality", "A daily pipeline receives customer records late and occasionally receives the same record twice. How would you make daily reporting reliable?",
            "Uses event time and stable deduplication or idempotent writes.",
            "Explains what time window gets recomputed and how freshness, duplicates, and missing records are monitored.",
            "Explains the trade-off between reporting freshness and including late arrivals.",
            "What key and timestamp would you use to deduplicate records and assign them to a reporting day?",
            "How would you update yesterday's dashboard when a record for yesterday arrives today?",
            "How would you backfill a week of corrected records without double-counting earlier deliveries?",
        ),
        Question(
            "experiment-reading", "A checkout experiment reports higher conversion, but assignment counts look uneven. What would you check before recommending rollout?",
            "Checks sample ratio mismatch against intended assignment and looks for tracking or assignment defects.",
            "Reviews metric definition, uncertainty, guardrail metrics, and the exposure population.",
            "Explains why biased assignment or missing exposure events can undermine a measured lift.",
            "How would you tell an expected random imbalance from a logging or assignment problem?",
            "Which conversion denominator and guardrails would you verify, and what evidence would you ask for?",
            "How would you handle a promising overall result when a prespecified user segment shows worse outcomes?",
        ),
    )),
}

NATURAL_INTERVIEW = "normal-interview"
TOPIC_SCENARIOS = {f"{NATURAL_INTERVIEW}-{key}": topic for key, topic in TOPICS.items()}


def list_topics() -> list[dict[str, str]]:
    return [{"id": "qa", "label": "Software Testing (QA)"}, *(
        {"id": key, "label": topic.label} for key, topic in TOPICS.items()
    ), {"id": "random", "label": "Random technical topic"}]


def resolve_topic(scenario_id: str, topic: str | None) -> str:
    if topic is None:
        return scenario_id
    if scenario_id != NATURAL_INTERVIEW:
        raise ValueError("Topic selection is available for Natural Interview only.")
    if topic == "qa":
        return scenario_id
    if topic == "random":
        topic = choice(tuple(TOPICS))
    if topic not in TOPICS:
        raise ValueError("Choose an available interview topic.")
    return f"{NATURAL_INTERVIEW}-{topic}"


def topic_case(scenario_id: str, question: Question) -> dict:
    return {
        "id": f"{scenario_id}-{question.id}", "question_id": question.id, "question": question.text,
        "answer": "", "dialect": "us", "expected_action": "answer", "has_example": True,
        "expectations": {"accuracy": question.accuracy, "completeness": question.completeness, "reasoning": question.reasoning},
    }
