import json
from collections.abc import Iterable
from threading import Event


CANDIDATE_ANSWER = "I describe the steps, state the expected outcome, and document the test result."
REVIEW_TITLE = "Review defect reproducibility"


class FixtureProvider:
    def __init__(
        self,
        scores: Iterable[int | None] = (),
        *,
        has_example: bool = False,
        fail_interview: bool = False,
        fail_summary: bool = False,
        interview_gate: Event | None = None,
    ):
        self.scores = iter(scores)
        self.has_example = has_example
        self.fail_interview = fail_interview
        self.fail_summary = fail_summary
        self.interview_gate = interview_gate
        self.calls: list[tuple[str, dict]] = []

    def complete(self, *, model, instructions, input_text, schema, name):
        payload = json.loads(input_text)
        self.calls.append((name, payload))
        if name == "candidate_reply":
            return {"answer": CANDIDATE_ANSWER, "has_example": self.has_example}
        if name == "interview_turn":
            if self.fail_interview:
                raise TimeoutError("fixture timeout")
            if self.interview_gate is not None and not self.interview_gate.wait(timeout=45):
                raise TimeoutError("browser did not release the test interview")
            if "weather" in payload["answer"].lower():
                return {"reply": "Let's return to the question about reporting a defect.", "score": None, "action": "redirect"}
            return {"reply": "I will assess how complete the answer is.", "score": next(self.scores, 70), "action": "answer"}
        if name == "interview_rubric_turn":
            if "weather" in payload["answer"].lower():
                return {"reply": "Let's return to the question about reporting a defect.", "criteria": None, "action": "redirect"}
            criterion = {"points": 20, "justification": "The candidate described the test steps.", "answer_ref": "candidate-answer"}
            return {
                "reply": "I scored the answer against the four criteria.",
                "action": "answer",
                "criteria": {key: criterion.copy() for key in ("accuracy", "completeness", "evidence", "clarity")},
            }
        if name == "review_proposal":
            exchanges = payload["exchanges"]
            return {
                "title": REVIEW_TITLE,
                "detail": "Review whether the candidate specified the steps clearly enough.",
                "evidence_seq": [exchanges[0]["answer_seq"]] if exchanges else [],
            }
        if name == "report_summary":
            if self.fail_summary:
                raise TimeoutError("fixture summary timeout")
            return {"summary": "Evaluation finished and its evidence was saved."}
        raise AssertionError(f"Unknown fixture operation: {name}")

