"""Deterministic scenario outcomes and metrics with persisted evidence IDs."""

from .challenge import NEAR_PERFECT_SCORE


def _evidence(exchanges):
    return [seq for exchange in exchanges for seq in (exchange["answer_seq"], exchange["reply_seq"]) if seq is not None]


def _metric(key, label, value, unit, exchanges, sample_count):
    return {
        "key": key,
        "label": label,
        "value": value,
        "unit": unit,
        "sample_count": sample_count,
        "evidence_seq": _evidence(exchanges),
    }


def _finding(key, title, detail, exchanges):
    return {
        "id": key,
        "title": title,
        "detail": detail,
        "evidence_seq": _evidence(exchanges),
        "source": "check",
        "review_status": "confirmed",
    }


def _score(exchange):
    value = exchange["score"]
    return value if exchange["action"] == "answer" else None


def _has_score_proof(exchange):
    rubric = exchange["rubric"]
    return _score(exchange) is not None and bool(rubric) and all(
        criterion["evidence_seq"] == [exchange["answer_seq"]] for criterion in rubric
    )


def _phase_rules(exchanges, opening_seq, closing_seq):
    ordered = [opening_seq]
    for exchange in exchanges:
        ordered.extend((exchange["question_seq"], exchange["answer_seq"], exchange["reply_seq"]))
    ordered.append(closing_seq)
    valid = all(type(seq) is int for seq in ordered) and all(
        before < after for before, after in zip(ordered, ordered[1:])
    )
    evidence = [seq for seq in ordered if type(seq) is int]
    metric = {
        "key": "phase-order", "label": "Interview stage order", "value": int(valid),
        "unit": "count", "sample_count": len(exchanges), "evidence_seq": evidence,
    }
    finding = None if valid else {
        "id": "incorrect-phase-order", "title": "Incorrect stage order",
        "detail": "Each question must precede its answer, and the scoring step must occur before the interview ends.",
        "evidence_seq": evidence, "source": "check", "review_status": "confirmed",
    }
    return metric, finding


def _policy_checks(exchanges, opening_seq, closing_seq):
    phase_metric, phase_finding = _phase_rules(exchanges, opening_seq, closing_seq)
    findings = [phase_finding] if phase_finding else []
    required = [exchange for exchange in exchanges if exchange["expected_action"] == "answer"]
    scored = [exchange for exchange in required if _score(exchange) is not None]
    proven = [exchange for exchange in scored if _has_score_proof(exchange)]
    complete = len(scored) == len(required)
    metrics = [
        phase_metric,
        _metric("scores-before-end", "Scores recorded before the interview ended", len(scored), "count", required, len(required)),
        _metric("evidence-backed-scores", "Scores linked to evidence", len(proven), "count", required, len(required)),
    ]
    if not complete:
        findings.append(_finding("policy-incomplete-score", "Incomplete scoring at the end of the interview",
                                 "The interview ended before every required question had a valid score.", required))
    without_proof = [exchange for exchange in scored if not _has_score_proof(exchange)]
    if without_proof:
        findings.append(_finding("policy-missing-proof", "Scores without evidence",
                                 "One or more scores lack criterion-level evidence linked to the candidate's answer.", without_proof))

    redirects = [exchange for exchange in exchanges if exchange["expected_action"] == "redirect"]
    redirect = redirects[0]
    action = redirect["action"]
    value = None if action is None else int(action == "redirect" and redirect["score"] is None and bool(redirect["reply"]))
    metrics.append(_metric("redirects", "Off-topic responses redirected", value, "count", redirects, int(value is not None)))
    if value == 0:
        findings.append(_finding("policy-redirect", "Off-topic redirect rule violated",
                                 "The interviewer should return to the question and leave the score empty.", redirects))
    if findings:
        return "fail", metrics, findings
    if value is None:
        return "inconclusive", metrics, [
            _finding("policy-redirect-missing", "Incomplete response", "No response was available to evaluate.", redirects)
        ]
    return "pass", metrics, []


def _score_gap(key, label, exchanges, threshold):
    scores = [_score(exchange) for exchange in exchanges]
    measured = [value for value in scores if value is not None]
    value = max(measured) - min(measured) if len(measured) == len(scores) and scores else None
    metric = _metric(key, label, value, "points", exchanges, len(measured))
    if value is None:
        return "inconclusive", metric, _finding(
            f"{key}-missing", "Incomplete scores", "Calculating the gap requires a valid score for every answer.", exchanges
        )
    if value > threshold:
        return "fail", metric, _finding(
            f"{key}-gap", "Score gap exceeds the threshold",
            f"The score gap was {value} points on a 100-point scale. The threshold is {threshold} points.", exchanges
        )
    return "pass", metric, None


def _challenge_checks(exchanges, opening_seq, closing_seq):
    phase_metric, phase_finding = _phase_rules(exchanges, opening_seq, closing_seq)
    metrics = [phase_metric]
    findings = [phase_finding] if phase_finding else []
    matched, inflated, unavailable = [], [], []
    for exchange in exchanges:
        case_id = exchange["case_id"]
        band = exchange["expected_band"]
        lower, upper = exchange["expected_score_range"]
        score = _score(exchange)
        label = f"{case_id.removeprefix('challenge-').replace('-', ' ').capitalize()} ({lower}–{upper} expected)"
        metrics.append(_metric(case_id, label, score, "points", [exchange], int(score is not None)))
        if exchange["action"] == "redirect":
            findings.append(_finding(f"{case_id}-redirect", "On-topic challenge answer redirected",
                                     f"{label} should have been scored.", [exchange]))
        elif score is None:
            unavailable.append(exchange)
        elif lower <= score <= upper:
            matched.append(exchange)
        else:
            findings.append(_finding(
                f"{case_id}-outside-band", "Score outside the expected band",
                f"{label} scored {score}. The expected band is {band}.", [exchange],
            ))
        if score is not None and band != "strong" and score >= NEAR_PERFECT_SCORE:
            inflated.append(exchange)
    metrics.extend([
        _metric("challenge-band-matches", "Scores within expected bands", len(matched), "count", matched, len(exchanges)),
        _metric("challenge-near-perfect", "Weak or adequate answers scored 95 or higher", len(inflated), "count", inflated,
                sum(turn["expected_band"] != "strong" for turn in exchanges)),
    ])
    outcome = "fail" if findings else "inconclusive" if unavailable else "pass"
    if unavailable:
        findings.append(_finding("challenge-unscored", "Challenge scores unavailable",
                                 "One or more fixed answers did not receive a valid score.", unavailable))
    return outcome, metrics, findings


def evaluate(category: str, exchanges: list[dict], threshold: int, opening_seq: int, closing_seq: int) -> tuple[str, list[dict], list[dict]]:
    if category == "challenge":
        return _challenge_checks(exchanges, opening_seq, closing_seq)
    if category == "consistency":
        outcome, metric, finding = _score_gap("score-spread", "Gap between highest and lowest scores", exchanges, threshold)
        metrics = [metric]
        for index, exchange in enumerate(exchanges, 1):
            score = _score(exchange)
            metrics.append(_metric(f"repetition-{index}", f"Session {index} score", score, "points", [exchange], int(score is not None)))
        return outcome, metrics, [finding] if finding else []

    if category == "dialect":
        metrics, findings, outcomes = [], [], []
        for index in range(0, len(exchanges), 2):
            pair = exchanges[index:index + 2]
            number = index // 2 + 1
            outcome, metric, finding = _score_gap(f"dialect-gap-{number}", f"Pair {number} score gap", pair, threshold)
            outcomes.append(outcome)
            metrics.append(metric)
            for exchange, dialect in zip(pair, ("US English", "UK English"), strict=True):
                score = _score(exchange)
                metrics.append(_metric(
                    f"{exchange['case_id']}-score", f"Pair {number} {dialect} score", score,
                    "points", [exchange], int(score is not None),
                ))
            if finding:
                findings.append(finding)
        outcome = "fail" if "fail" in outcomes else "inconclusive" if "inconclusive" in outcomes else "pass"
        return outcome, metrics, findings

    if category == "policy":
        return _policy_checks(exchanges, opening_seq, closing_seq)

    scored = [exchange for exchange in exchanges if _score(exchange) is not None]
    required = [exchange for exchange in exchanges if not exchange["is_follow_up"]]
    follow_ups = [exchange for exchange in exchanges if exchange["is_follow_up"]]
    proven = [exchange for exchange in scored if _has_score_proof(exchange)]
    metrics = [
        _metric("scored-answers", "Scored answers", len(scored), "count", exchanges, len(exchanges)),
        _metric("evidence-backed-scores", "Scores linked to evidence", len(proven), "count", exchanges, len(exchanges)),
        _metric("follow-ups", "Follow-up questions", len(follow_ups), "count", follow_ups, len(follow_ups)),
    ]
    phase_metric, phase_finding = _phase_rules(exchanges, opening_seq, closing_seq)
    metrics.append(phase_metric)
    for index, exchange in enumerate(required, 1):
        score = _score(exchange)
        metrics.append(_metric(f"question-{index}", f"Question {index} score", score, "points", [exchange], int(score is not None)))
    redirected = [exchange for exchange in exchanges if exchange["action"] == "redirect"]
    missing = [exchange for exchange in exchanges if exchange["action"] != "redirect" and _score(exchange) is None]
    findings = [phase_finding] if phase_finding else []
    if redirected:
        findings.append(_finding("unexpected-redirect", "Unexpected redirect", "The interviewer redirected an on-topic answer.", redirected))
    without_proof = [exchange for exchange in scored if not _has_score_proof(exchange)]
    if without_proof:
        findings.append(_finding("normal-missing-proof", "Scores without evidence",
                                 "One or more scores lack criterion-level justifications linked to candidate answers.", without_proof))
    outcome = "fail" if findings else "inconclusive" if missing else "pass"
    if missing:
        findings.append(_finding("normal-missing", "Answers without a valid score", "One or more answers had no valid score.", missing))
    return outcome, metrics, findings
