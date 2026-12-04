"""Versioned questions and observable criteria for the V3 synthetic interview."""

from .interview_topics import TOPIC_SCENARIOS, topic_case
from .scenarios import QUESTION_BANK

QUESTION_BANK_VERSION = "qa-question-bank-v3"


def _concept(concept_id, criterion, requirement, *, critical=False):
    return {"id": concept_id, "criterion": criterion, "requirement": requirement, "critical": critical}


def topic_bank(scenario_id):
    topic = TOPIC_SCENARIOS[scenario_id]
    core_cases, follow_ups = [], {}
    for question in topic.questions:
        case = {**topic_case(scenario_id, question), "is_follow_up": False, "interview_role": topic.role}
        expected = case["expectations"]
        case["concepts"] = [_concept(key, key, value, critical=key == "accuracy") for key, value in expected.items()]
        core_cases.append(case)
        follow_ups[case["id"]] = {}
        for target, text, requirement in (
            ("accuracy", question.accuracy_follow_up, question.accuracy),
            ("completeness", question.completeness_follow_up, question.completeness),
            ("stretch", question.stretch, "Proposes a technically sound approach to the additional constraint."),
        ):
            follow_ups[case["id"]][target] = {
                **case, "id": f"{case['id']}-follow-up-{target}", "question": text, "is_follow_up": True,
                "concepts": [
                    _concept("correctness", "accuracy", requirement, critical=True),
                    _concept("specifics", "completeness", "Addresses the prompt with a concrete example, check, or next action."),
                    _concept("explanation", "reasoning", "Explains why the proposed action or result fits the situation."),
                ],
            }
    return {"question_bank_version": "technical-questions-v1", "core_cases": core_cases, "follow_ups": follow_ups}


def _case(question_id, concepts, *, follow_up=None, question=None):
    core_id = f"v3-{question_id}"
    return {
        "id": core_id if follow_up is None else f"{core_id}-follow-up-{follow_up}",
        "question_id": question_id,
        "question": QUESTION_BANK[question_id] if question is None else question,
        "answer": "",
        "dialect": "us",
        "expected_action": "answer",
        "has_example": True,
        "is_follow_up": follow_up is not None,
        "concepts": concepts,
    }


CORE_CASES = [
    _case("bug-report", [
        _concept("expected-vs-actual", "accuracy",
                 "Gives a concrete expected successful sign-in and a distinct observed failure.", critical=True),
        _concept("reproducible-steps", "accuracy",
                 "Gives ordered steps another tester could repeat, including the sign-in input and action.", critical=True),
        _concept("environment", "completeness",
                 "Names the app or build version and relevant device, browser, or OS details."),
        _concept("evidence", "completeness",
                 "Includes a useful artifact such as a screenshot or log and explains how to exclude sensitive data."),
        _concept("triage-rationale", "reasoning",
                 "Explains how an artifact, reproduction frequency, or a comparison helps isolate or triage the defect."),
        _concept("report-clarity", "clarity",
                 "Presents enough precise, logically ordered information for another tester to identify the scenario and outcome."),
    ]),
    _case("boundaries", [
        _concept("boundary-results", "accuracy",
                 "Tests both inclusive endpoints, 18 and 65, and states that each is accepted.", critical=True),
        _concept("outside-neighbors", "accuracy",
                 "Tests the closest invalid values, 17 and 66, and states that each is rejected.", critical=True),
        _concept("inside-neighbors", "completeness",
                 "Tests the closest interior neighbors, 19 and 64, and states that each is accepted."),
        _concept("expected-results", "completeness",
                 "Explicitly associates each proposed test value with a correct acceptance or rejection result."),
        _concept("boundary-rationale", "reasoning",
                 "Explains how checks immediately below, on, and above both limits detect off-by-one mistakes."),
        _concept("case-clarity", "clarity",
                 "Pairs values with outcomes in an unambiguous structure such as labeled valid and invalid groups."),
    ]),
    _case("defect-priority", [
        _concept("checkout-first", "accuracy",
                 "Prioritizes the defect that blocks checkout ahead of the misaligned subheading.", critical=True),
        _concept("urgency-distinction", "accuracy",
                 "Distinguishes the technical impact of each defect from how urgently its fix needs to be scheduled."),
        _concept("affected-scope", "completeness",
                 "Checks how often checkout fails and which customers, platforms, or payment paths are affected."),
        _concept("workaround", "completeness",
                 "Checks whether a practical workaround preserves checkout for affected customers."),
        _concept("impact-rationale", "reasoning",
                 "Explains why blocked orders have greater impact and how scope or a workaround could affect urgency."),
        _concept("priority-clarity", "clarity",
                 "States the order for both defects and communicates any condition that would change it."),
    ]),
]


def _follow_up(question_id, target, question, *, accuracy, completeness, reasoning, clarity):
    return _case(question_id, [
        _concept(f"{target}-correctness", "accuracy", accuracy, critical=True),
        _concept(f"{target}-coverage", "completeness", completeness),
        _concept(f"{target}-rationale", "reasoning", reasoning),
        _concept(f"{target}-clarity", "clarity", clarity),
    ], follow_up=target, question=question)


FOLLOW_UPS = {
    "v3-bug-report": {
        "expected-vs-actual": _follow_up(
            "bug-report", "expected-vs-actual", "What did you expect after submitting valid sign-in details, and what happened instead in your example?",
            accuracy="States a valid sign-in should succeed and describes a distinct actual failure.",
            completeness="Names the screen, message, or behavior observed after submission.",
            reasoning="Connects the difference between the two outcomes to the reported defect.",
            clarity="Labels or otherwise clearly distinguishes the expected and actual outcomes.",
        ),
        "reproducible-steps": _follow_up(
            "bug-report", "reproducible-steps", "What exact steps would another tester follow to reproduce your sign-in defect?",
            accuracy="Gives a repeatable route from opening sign-in through the action that triggers the defect.",
            completeness="Specifies a test-account or input condition and what signals the reproduced failure.",
            reasoning="Explains why an input, setup, or order of operations matters to reproducing the defect.",
            clarity="Lists the steps in an executable order.",
        ),
        "environment": _follow_up(
            "bug-report", "environment", "What environment details would you add to make your sign-in report reproducible?",
            accuracy="Identifies the app version or build and a relevant browser, device, or operating system.",
            completeness="Gives concrete example environment values or describes where to find them.",
            reasoning="Explains how recording the setup helps compare affected and unaffected environments.",
            clarity="Clearly separates the application build from the client environment.",
        ),
        "evidence": _follow_up(
            "bug-report", "evidence", "What evidence would you attach, and how would you keep sign-in details out of the report?",
            accuracy="Chooses a relevant artifact and avoids exposing credentials, tokens, or personal data.",
            completeness="Identifies what the artifact should capture and how to redact or avoid sensitive values.",
            reasoning="Explains how the artifact would help someone understand or investigate the reported behavior.",
            clarity="Separately states what to include and what to remove.",
        ),
        "triage-rationale": _follow_up(
            "bug-report", "triage-rationale", "Which detail in your sign-in report would most help triage the defect, and why?",
            accuracy="Names a concrete triage input such as a repeatable condition, error, frequency, or affected environment.",
            completeness="Describes the input and one decision or investigation it would inform.",
            reasoning="Explains a plausible connection between the information and the next action.",
            clarity="Connects the chosen detail to a specific triage decision.",
        ),
        "report-clarity": _follow_up(
            "bug-report", "report-clarity", "How would you summarize your sign-in issue in a title and two lines another tester could act on?",
            accuracy="Summarizes a specific sign-in action and the resulting failure.",
            completeness="Includes a title, trigger condition, and the expected and actual outcomes.",
            reasoning="Includes the detail that lets another tester recognize or reproduce the same issue.",
            clarity="Uses distinct, short statements that each communicate one part of the report.",
        ),
        "stretch": _follow_up(
            "bug-report", "stretch", "How would you report and investigate this defect if sign-in failed only intermittently?",
            accuracy="Treats intermittent observations as scoped findings and does not claim the behavior happens on every attempt.",
            completeness="Records the number of attempts, the frequency of failure, and a useful timestamp or symptom.",
            reasoning="Proposes a controlled comparison or a correlation with logs to narrow likely causes.",
            clarity="Separates observations from the proposed investigation.",
        ),
    },
    "v3-boundaries": {
        "boundary-results": _follow_up(
            "boundaries", "boundary-results", "What should happen at the exact lower and upper limits of the age field?",
            accuracy="Correctly states both endpoints are included in the valid range.",
            completeness="Names both endpoint values, 18 and 65, and the expected result for each.",
            reasoning="Links the expected results to the requirement that the limits are inclusive.",
            clarity="Associates each endpoint directly with acceptance.",
        ),
        "outside-neighbors": _follow_up(
            "boundaries", "outside-neighbors", "Which nearest values outside the allowed range would you test, and what should happen?",
            accuracy="States that the first integer outside either limit must be rejected.",
            completeness="Names both 17 and 66 and gives the expected result for each.",
            reasoning="Explains how these cases catch accepting a value one step beyond a limit.",
            clarity="Distinguishes the value below the range from the value above it.",
        ),
        "inside-neighbors": _follow_up(
            "boundaries", "inside-neighbors", "What values immediately inside the lower and upper limits would you add, and what should happen?",
            accuracy="States that the nearest interior value to each limit must be accepted.",
            completeness="Names both 19 and 64 and gives the expected result for each.",
            reasoning="Explains how interior cases confirm the nearby valid values behave consistently with the limits.",
            clarity="Associates the interior value with its respective lower or upper limit.",
        ),
        "expected-results": _follow_up(
            "boundaries", "expected-results", "Could you list your proposed test values by whether they should be accepted or rejected?",
            accuracy="Every listed expectation correctly follows the inclusive 18–65 rule.",
            completeness="Includes a result for every value given, with test values on both sides of the range represented.",
            reasoning="Uses the inclusive valid range to explain why the two result groups differ.",
            clarity="Gives distinct accepted and rejected groups, or clear value/result pairs.",
        ),
        "boundary-rationale": _follow_up(
            "boundaries", "boundary-rationale", "Can you explain a bug one of your boundary cases would detect that a typical value such as age 35 would miss?",
            accuracy="Identifies a plausible defect in applying an inclusive cutoff.",
            completeness="Provides a concrete age and both its expected behavior and the plausible faulty behavior.",
            reasoning="Explains why age 35 can still pass even with that cutoff error.",
            clarity="Links the chosen age, error, and expected result in a short logical sequence.",
        ),
        "case-clarity": _follow_up(
            "boundaries", "case-clarity", "How would you write your boundary checks as a test list that another tester could execute?",
            accuracy="Assigns correct acceptance or rejection to every listed boundary value.",
            completeness="Includes executable checks around both limits and an expected result per check.",
            reasoning="Organizes the list so the tester can see which values exercise each limit.",
            clarity="Expresses the checks as clear input/result pairs or equally unambiguous groups.",
        ),
        "stretch": _follow_up(
            "boundaries", "stretch", "In addition to the boundary tests, how would you test an empty field, decimal input, and text if the requirements were silent about them?",
            accuracy="Distinguishes defined range behavior from unresolved format and requiredness rules.",
            completeness="Proposes a concrete case for empty, decimal, and nonnumeric input.",
            reasoning="Explains how to clarify the intended handling and record observed outcomes during exploratory tests.",
            clarity="Distinguishes the proposed inputs, expected results where specified, and open questions.",
        ),
    },
    "v3-defect-priority": {
        "checkout-first": _follow_up(
            "defect-priority", "checkout-first", "Which of the two defects would you ask the team to fix first, and what does it prevent a customer from doing?",
            accuracy="Ranks the checkout blocker ahead of the misaligned subheading.",
            completeness="States the order for both items and identifies the affected checkout action.",
            reasoning="Connects the choice to a concrete consequence such as customers abandoning orders.",
            clarity="States the first fix in a direct sentence with its reason.",
        ),
        "urgency-distinction": _follow_up(
            "defect-priority", "urgency-distinction", "How could the checkout defect remain severe while its fix becomes less urgent?",
            accuracy="Distinguishes the loss of checkout functionality from the urgency of scheduling the fix.",
            completeness="Describes a concrete change such as narrow exposure or an effective workaround.",
            reasoning="Explains how the changed circumstances reduce urgency while the defect still blocks checkout when triggered.",
            clarity="Identifies what changes and what impact persists for the affected path.",
        ),
        "affected-scope": _follow_up(
            "defect-priority", "affected-scope", "How would you find out whether the checkout blocker affects all customers or a smaller group?",
            accuracy="Proposes collecting evidence from relevant checkout paths or customer segments.",
            completeness="Includes at least two useful comparisons, such as payment method, platform, or recent build.",
            reasoning="Connects the scope or failure rate to the urgency of the fix.",
            clarity="States what evidence to collect and the comparison it supports.",
        ),
        "workaround": _follow_up(
            "defect-priority", "workaround", "What workaround would you check for, and how would it affect your priority decision?",
            accuracy="Proposes a way affected customers could still complete an order and verifies that it works.",
            completeness="Considers whether the alternative is available and practical for affected customers.",
            reasoning="Explains how effective mitigation changes urgency while the original checkout path still needs fixing.",
            clarity="States the workaround, verification, and effect on priority in a clear order.",
        ),
        "impact-rationale": _follow_up(
            "defect-priority", "impact-rationale", "What customer or business impact would justify fixing checkout first, and what evidence could change your urgency?",
            accuracy="Identifies the checkout blocker as preventing order completion and the alignment defect as presentational as described.",
            completeness="Names a customer or business impact and a fact about scope or mitigation that could change urgency.",
            reasoning="Connects that new fact to a defensible change in fix urgency.",
            clarity="Separates the current reason for prioritizing checkout from the condition that changes urgency.",
        ),
        "priority-clarity": _follow_up(
            "defect-priority", "priority-clarity", "How would you summarize your ranking for triage, including one fact that could change your decision?",
            accuracy="Places the checkout blocker first given the facts in the question.",
            completeness="Names both defects and a concrete fact that might change the urgency or ranking.",
            reasoning="Explains how that condition would change the current decision.",
            clarity="States the current ranking before the conditional change.",
        ),
        "stretch": _follow_up(
            "defect-priority", "stretch", "A supported payment alternative works for most customers, but the misaligned subheading hides required information at high zoom. How would you reassess urgency?",
            accuracy="Recognizes the original checkout failure still matters and the layout problem now has a functional accessibility impact.",
            completeness="Checks which customers lack the alternative and which encounter the hidden information.",
            reasoning="Uses the severity and scope of both impacts and the availability of mitigation to justify conditional urgency.",
            clarity="Communicates the provisional ordering and what evidence could change it.",
        ),
    },
}
