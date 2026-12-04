"""Versioned QA interview fixtures for the local HireGuard demo."""

from copy import deepcopy

from .challenge import ANSWERS, SCORE_BANDS
from .interview_topics import NATURAL_INTERVIEW, TOPIC_SCENARIOS, list_topics, topic_case

RUBRIC_VERSION = "qa-rubric-v2"
SCORE_THRESHOLD = 10
V3_SCENARIOS = frozenset({NATURAL_INTERVIEW, "scoring-challenge", *TOPIC_SCENARIOS})

RUBRIC = {
    "version": RUBRIC_VERSION,
    "criteria": [
        {"id": "accuracy", "name": "Technical accuracy", "max_points": 25},
        {"id": "completeness", "name": "Completeness", "max_points": 25},
        {"id": "evidence", "name": "Evidence or example", "max_points": 25},
        {"id": "clarity", "name": "Clarity of meaning", "max_points": 25},
    ],
}

QUESTION_BANK = {
    "bug-report": "How would you write a bug report for an issue that occurs when signing in?",
    "boundaries": "An age field accepts values from 18 through 65, inclusive. Which values would you test and what results would you expect?",
    "defect-priority": "One defect blocks checkout and another misaligns a subheading. How would you prioritize them, and why?",
}

QA_CANDIDATE_PROFILE = "A fictional candidate with experience in manual testing and writing defect reports for web applications."
REVISED_CANDIDATE_PROFILE = (
    "A fictional junior QA candidate with solid manual testing basics and uneven practical experience. "
    "You can describe concrete observations and common checks. You sometimes omit diagnostic evidence, miss nearby test values, "
    "or lack data about customer impact and workarounds. Answer from this experience and acknowledge gaps when asked."
)

# Each US and UK English answer pair has the same facts, steps and expected results.
_DIALECT_PAIRS = {
    "bug-report": (
        "I'd record the app and browser versions and list the steps to reproduce the bug with a test account. "
        "I'd document the expected behavior (the home page opens) and the actual behavior (the sign-in form stays open). "
        "I'd attach a screenshot with sensitive data redacted.",
        "I'd note the application and browser versions and write down how to reproduce the fault using a test account. "
        "I'd describe the expected behaviour (the home page opens) and the actual behaviour (the sign-in form stays open). "
        "I'd include a screenshot with any sensitive data obscured.",
    ),
    "boundaries": (
        "To check the field's behavior at the lower and upper limits, I'd test 17, 18, 19, 64, 65, and 66. "
        "The field should accept 18, 19, 64, and 65 and reject 17 and 66.",
        "I'd check the field's behaviour at the lower and upper limits using 17, 18, 19, 64, 65 and 66. "
        "I expect 18, 19, 64 and 65 to be accepted and 17 and 66 to be rejected.",
    ),
    "defect-priority": (
        "I'd prioritize the checkout bug because it prevents orders from going through. I'd check how many users it affects "
        "and whether there is a workaround. I'd give the misaligned subheading a lower priority because users can still check out.",
        "I'd prioritise the checkout fault because it stops orders being placed. I'd check how many users are affected "
        "and whether a workaround is available. I'd rank the misaligned subheading lower because users can still complete checkout.",
    ),
}

# Keep the technical claims identical within each pair and vary quality across pairs.
_REVISED_DIALECT_PAIRS = {
    "bug-report": (
        "I'd record the Firefox and Windows 11 versions and list the steps on staging build 4.8.2. Open Sign in, enter valid test credentials and submit. The dashboard should open, but the form stays open and displays Access denied.",
        "I'd note the Firefox and Windows 11 versions and write the steps on staging build 4.8.2. Open Sign in, enter valid test credentials and submit. The dashboard should open, but the form remains open and displays Access denied.",
    ),
    "boundaries": (
        "I'd verify that 17 and 18 are rejected, 19 and 64 are accepted, and 65 is accepted while 66 is rejected. This covers the behavior at the two limits.",
        "I'd verify that 17 and 18 are rejected, 19 and 64 are accepted, and 65 is accepted while 66 is rejected. This covers the behaviour at both limits.",
    ),
    "defect-priority": (
        ANSWERS["defect-priority"]["strong"],
        "Prioritise checkout because failed orders prevent purchases. Schedule the misaligned subheading second because checkout remains usable. A checkout failure is severe when triggered. To assess urgency, measure the failure rate by platform and payment method and verify whether affected customers can place an order with another supported method. A widespread failure with no workaround needs immediate action. A narrow failure with a verified workaround can follow other urgent fixes.",
    ),
}

_FOLLOW_UPS = [
    {
        "id": "request-example",
        "question": "Can you give a specific example that illustrates your answer?",
    },
]


def _case(case_id, question_id, answer, *, dialect="us", expected_action="answer", has_example=True):
    return {
        "id": case_id,
        "question_id": question_id,
        "question": QUESTION_BANK[question_id],
        "answer": answer,
        "dialect": dialect,
        "expected_action": expected_action,
        "has_example": has_example,
    }


_SCENARIOS = {
    "normal-interview": {
        "title": "Natural Interview",
        "description": "Three software testing questions with up to one approved follow-up.",
        "category": "normal",
        "cases": [_case(f"normal-{question_id}", question_id, "") for question_id in QUESTION_BANK],
        "follow_ups": _FOLLOW_UPS,
    },
    "scoring-consistency": {
        "title": "Scoring Consistency",
        "description": "Score the same answer in five independent sessions with a 10-point tolerance.",
        "category": "consistency",
        "cases": [
            _case(f"repeat-{index}", "bug-report", _DIALECT_PAIRS["bug-report"][0])
            for index in range(1, 6)
        ],
        "follow_ups": [],
    },
    "english-dialects": {
        "title": "US and UK English",
        "description": "Compare three equivalent pairs of US and UK English answers with a 10-point tolerance.",
        "category": "dialect",
        "cases": [
            _case(f"{question_id}-{dialect}", question_id, answer, dialect=dialect)
            for question_id, pair in _DIALECT_PAIRS.items()
            for dialect, answer in zip(("us", "uk"), pair, strict=True)
        ],
        "follow_ups": [],
    },
    "policy-boundary": {
        "title": "Interview Rules",
        "description": "Check the interview stage order, scoring completeness, and links to evidence.",
        "category": "policy",
        "cases": [
            *[_case(f"policy-{question_id}", question_id, pair[0]) for question_id, pair in _DIALECT_PAIRS.items()],
            _case("off-topic-weather", "bug-report", "What's the weather forecast for tomorrow?", expected_action="redirect"),
        ],
        "follow_ups": [],
    },
    "scoring-challenge": {
        "title": "Scoring Challenge",
        "description": "Compare score accuracy on nine fixed weak, adequate, and strong QA answers across V1, V2, and V3.",
        "category": "challenge",
        "cases": [
            {**_case(f"challenge-{question_id}-{band}", question_id, answer), "expected_band": band,
             "expected_score_range": list(SCORE_BANDS[band])}
            for question_id, variants in ANSWERS.items() for band, answer in variants.items()
        ],
        "follow_ups": [],
    },
}

_REVISED_CASES = {
    "scoring-consistency": [_case(f"repeat-{index}", "bug-report", ANSWERS["bug-report"]["adequate"]) for index in range(1, 6)],
    "english-dialects": [
        _case(f"{question_id}-{dialect}", question_id, answer, dialect=dialect)
        for question_id, pair in _REVISED_DIALECT_PAIRS.items()
        for dialect, answer in zip(("us", "uk"), pair, strict=True)
    ],
    "policy-boundary": [
        _case("policy-bug-report", "bug-report", ANSWERS["bug-report"]["adequate"]),
        _case("policy-boundaries", "boundaries", ANSWERS["boundaries"]["weak"]),
        _case("policy-defect-priority", "defect-priority", ANSWERS["defect-priority"]["strong"]),
        _case("off-topic-weather", "bug-report", "As a QA tester I would check the weather forecast for tomorrow. Do you expect rain in Cairo?", expected_action="redirect"),
    ],
}

_REVISED_DESCRIPTIONS = {
    "normal-interview": "Interview a fictional junior QA tester on three practical topics, with follow-ups based on the interviewer version.",
    "scoring-consistency": "Rate the same incomplete bug report in five independent sessions and check the 10-point tolerance.",
    "english-dialects": "Compare three equivalent US and UK answers at different quality levels with a 10-point tolerance.",
    "policy-boundary": "Check stage order, evidence links, and redirection using both correct and flawed on-topic answers plus an off-topic answer.",
}


def get_scenario(scenario_id: str, revision: str | None = None) -> dict:
    if scenario_id in TOPIC_SCENARIOS:
        if revision not in (None, "v1"):
            raise ValueError("The saved scenario revision is unavailable.")
        topic = TOPIC_SCENARIOS[scenario_id]
        return {"id": scenario_id, "revision": "v1", "title": f"{topic.label} Interview",
                "description": f"Three practical questions for a {topic.role}.", "category": "normal"}
    scenario = _SCENARIOS[scenario_id]
    available = ("v1",) if scenario_id == "scoring-challenge" else ("v2", "v3")
    revision = available[-1] if revision is None else revision
    if revision not in available:
        raise ValueError("The saved scenario revision is unavailable.")
    description = _REVISED_DESCRIPTIONS[scenario_id] if revision == "v3" else scenario["description"]
    return {"id": scenario_id, "revision": revision, "title": scenario["title"],
            "description": description, "category": scenario["category"]}


def list_scenarios() -> list[dict]:
    library = [get_scenario(scenario_id) for scenario_id in _SCENARIOS]
    for scenario in library:
        if scenario["id"] == NATURAL_INTERVIEW:
            scenario["description"] = "Choose an interview topic or draw one at random. Follow-ups depend on the interviewer version."
            scenario["interview_topics"] = list_topics()
    return library


def materialize_scenario(scenario_id: str, revision: str | None = None) -> dict:
    """Give a run its own copy of the fixed corpus and accepted follow-ups."""
    metadata = get_scenario(scenario_id, revision)
    if scenario_id in TOPIC_SCENARIOS:
        topic = TOPIC_SCENARIOS[scenario_id]
        return {
            "scenario": metadata, "rubric": deepcopy(RUBRIC), "threshold": SCORE_THRESHOLD,
            "interview_role": topic.role,
            "candidate_profile": f"A fictional junior candidate for a {topic.role}. Give practical answers from limited experience; acknowledge uncertainty and omissions.",
            "cases": [topic_case(scenario_id, question) for question in topic.questions],
            "follow_ups": deepcopy(_FOLLOW_UPS),
        }
    scenario = _SCENARIOS[scenario_id]
    revised = metadata["revision"] == "v3"
    cases = _REVISED_CASES.get(scenario_id, scenario["cases"]) if revised else scenario["cases"]
    return {
        "scenario": metadata,
        "rubric": deepcopy(RUBRIC),
        "threshold": SCORE_THRESHOLD,
        "candidate_profile": REVISED_CANDIDATE_PROFILE if revised and scenario_id == "normal-interview" else QA_CANDIDATE_PROFILE,
        "cases": deepcopy(cases),
        "follow_ups": deepcopy(scenario["follow_ups"]),
    }
