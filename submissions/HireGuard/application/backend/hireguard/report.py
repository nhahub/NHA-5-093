from html import escape
from typing import Any


LABELS = {
    "queued": "Queued", "running": "Running", "completed": "Completed",
    "failed": "Failed", "pass": "Pass", "fail": "Fail",
    "inconclusive": "Inconclusive", "pending": "Pending review",
    "confirmed": "Confirmed", "dismissed": "Dismissed", "check": "Automated check",
    "agent": "Agent finding", "points": "Points", "count": "Count",
}
ACTORS = {
    "question_planner": "Question Planner", "answer_assessor": "Answer Assessor", "score_verifier": "Score Verifier",
    "scenario": "Scenario Agent", "candidate": "Synthetic candidate", "interviewer": "Test interviewer",
    "adaptive": "Follow-up Agent", "evaluation": "Evaluation Agent", "reporting": "Reporting Agent", "system": "System",
}
RUBRIC_LEVELS = {"missing": "Missing", "partial": "Partial", "meets": "Meets expectations", "full": "Full credit"}


class ReportUnavailable(RuntimeError):
    """The local PDF renderer could not produce a report."""


def compare_metrics(baseline: dict, retest: dict) -> list[dict]:
    def indexed(run: dict) -> dict:
        return {
            (item["key"], item["unit"]): item
            for item in (run.get("results") or {}).get("metrics", [])
        }

    before = indexed(baseline)
    after = indexed(retest)
    rows = []
    for key, unit in dict.fromkeys([*before, *after]):
        baseline_item = before.get((key, unit), {})
        retest_item = after.get((key, unit), {})
        old_value = baseline_item.get("value")
        new_value = retest_item.get("value")
        rows.append({
            "key": key,
            "label": (retest_item or baseline_item)["label"],
            "unit": unit,
            "baseline": old_value,
            "retest": new_value,
            "delta": new_value - old_value if old_value is not None and new_value is not None else None,
        })
    return rows


def _text(value: Any, fallback: str = "Unavailable") -> str:
    return escape(str(value) if value is not None else fallback)


def _bidi_text(value: Any) -> str:
    return f'<bdi dir="auto">{_text(value)}</bdi>'


def _number(value: int | float | None, signed: bool = False) -> str:
    if value is None:
        return "Unavailable"
    prefix = "+" if signed and value > 0 else ""
    return f'<bdi dir="ltr">{prefix}{value:g}</bdi>'


def _label(value: str | None) -> str:
    return _text(LABELS.get(value, value))


def _evidence(run_id: str, sequences: list[int]) -> str:
    return ", ".join(
        f'<a href="#event-{_text(run_id)}-{seq}">#{seq}</a>' for seq in sequences
    ) or "—"


def _table(headings: list[str], rows: list[list[str]], style: str = "") -> str:
    if not rows:
        return ""
    head = "".join(f"<th>{heading}</th>" for heading in headings)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<table class="{style}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def _run_section(run: dict, events: list[dict], heading: str) -> str:
    result = run.get("results") or {}
    run_id = run["id"]
    settings = run.get("model_settings") or {}
    details = [
        ("Run ID", _text(run_id)),
        ("Run status", _label(run.get("status"))),
        ("Evaluation outcome", _label(run.get("outcome"))),
        ("Interviewer version", _text(run.get("interviewer_version"))),
        ("Scenario revision", _text(run.get("scenario_revision"))),
        ("Rubric version", _text(run.get("rubric_version"))),
        ("Model", _text(run.get("model"))),
        ("Started at", _text(run.get("started_at") or run.get("created_at"))),
        ("Finished at", _text(run.get("finished_at"))),
    ]
    setting_labels = {
        "provider": "Model provider",
        "request_timeout_seconds": "Request timeout (seconds)",
        "deadline_seconds": "Run timeout (seconds)",
        "transient_retries": "Retries after temporary errors",
    }
    details.extend((_text(label), _text(settings[key])) for key, label in setting_labels.items() if key in settings)
    metadata = "".join(f'<div><dt>{name}</dt><dd dir="auto">{value}</dd></div>' for name, value in details)
    summary = f'<p class="summary" dir="auto">{_text(result["summary"])}</p>' if result.get("summary") else ""
    problem = f'<p class="notice" dir="auto">{_text(run["error"])}</p>' if run.get("error") else ""
    metric_rows = [
        [_bidi_text(item["label"]), _number(item["value"]), _label(item["unit"]),
         _number(item["sample_count"]), _evidence(run_id, item["evidence_seq"])]
        for item in result.get("metrics", [])
    ]
    metrics = _table(["Metric", "Value", "Unit", "Sample", "Evidence"], metric_rows, "metrics")
    findings = "".join(
        f'<article class="finding"><h3 dir="auto">{_text(item["title"])}</h3>'
        f'<p>{_label(item["source"])} · {_label(item["review_status"])}</p>'
        f'<p dir="auto">{_text(item["detail"])}</p><p>Evidence {_evidence(run_id, item["evidence_seq"])}</p></article>'
        for item in result.get("findings", [])
    )
    timeline = "".join(_event(run_id, item) for item in events)
    return (
        f'<section><h2>{heading}</h2><dl>{metadata}</dl>{summary}{problem}'
        + (f"<h3>Metrics</h3>{metrics}" if metrics else "")
        + (f"<h3>Findings</h3>{findings}" if findings else "")
        + (f"<h3>Evidence timeline</h3>{timeline}" if timeline else "")
        + "</section>"
    )


def _event(run_id: str, item: dict) -> str:
    data = item.get("data") or {}
    score = data.get("score")
    detail = ""
    if data.get("unscored") is True:
        detail += '<p><strong>Unscored</strong></p>'
    elif score is not None:
        detail += f'<p>Score {_number(score)} out of 100</p>'
    reason = data.get("follow_up_reason")
    parent_answer = data.get("parent_answer_seq")
    if type(parent_answer) is int and data.get("message_role") == "question":
        detail += '<p><strong>Follow-up question</strong></p>'
    if reason and reason != item["message"]:
        detail += f'<p><strong>Reason</strong> {_bidi_text(reason)}</p>'
    if type(parent_answer) is int:
        detail += f'<p>Parent answer {_evidence(run_id, [parent_answer])}</p>'

    rows = []
    for criterion in data.get("rubric", []):
        name = _bidi_text(criterion.get("name") or criterion.get("id"))
        points = _number(criterion.get("points"))
        justification = _bidi_text(criterion.get("justification"))
        level = RUBRIC_LEVELS.get(criterion.get("level"))
        if level:
            name += f'<small class="rubric-level">{_text(level)}</small>'
            points += f' / {_number(criterion.get("max_points"))}'
        if criterion.get("quote"):
            justification += f'<blockquote dir="auto">{_text(criterion["quote"])}</blockquote>'
        rows.append([name, points, justification, _evidence(run_id, criterion.get("evidence_seq", []))])
    detail += _table(["Criterion", "Score", "Justification", "Evidence"], rows, "rubric")
    return (
        f'<article class="event" id="event-{_text(run_id)}-{item["seq"]}">'
        f'<h3><bdi dir="ltr">#{item["seq"]}</bdi> · {_text(ACTORS.get(item["actor"], item["actor"]))}</h3>'
        f'<p dir="auto">{_text(item["message"])}</p>{detail}</article>'
    )


def report_html(run: dict, events: list[dict], baseline: dict | None = None, baseline_events: list[dict] | None = None) -> str:
    title = "Run comparison report" if baseline else "Run report"
    content = ""
    if baseline:
        rows = [
            [_bidi_text(item["label"]), _number(item["baseline"]), _number(item["retest"]),
             _number(item["delta"], signed=True), _label(item["unit"])]
            for item in compare_metrics(baseline, run)
        ]
        comparison = _table(["Metric", "Baseline (V1)", "Retest (V2)", "Change", "Unit"], rows)
        content += f'<section><h2>Metric comparison</h2>{comparison or "<p>Metrics are unavailable.</p>"}</section>'
        content += _run_section(baseline, baseline_events or [], "Original run")
    content += _run_section(run, events, "Retest" if baseline else "Run details")
    return f"""<!doctype html>
<html lang="en" dir="ltr"><head><meta charset="utf-8"><title>{title}</title>
<style>
@page {{ size: A4; margin: 15mm; }}
* {{ box-sizing: border-box; }}
body {{ color: #182a41; margin: 0; font: 10.5pt/1.6 'Segoe UI', system-ui, Tahoma, sans-serif; overflow-wrap: anywhere; }}
header {{ background: #122438; color: #fff; border-radius: 12px; padding: 22px 24px; margin: 0 0 20px; break-inside: avoid; }}
.brand {{ color: #75e4ce; font: 700 12pt 'Segoe UI', sans-serif; margin: 0; }}
h1 {{ margin: 6px 0 2px; font-size: 23pt; }}
h2 {{ margin: 16px 0 10px; font-size: 16pt; }}
h3 {{ margin: 12px 0 4px; font-size: 12pt; }}
h2, h3 {{ break-after: avoid; }}
p {{ margin: 4px 0; white-space: pre-wrap; }}
a {{ color: #076956; }}
dl {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px 12px; margin: 0; padding: 12px; background: #edf5f7; border-radius: 8px; break-inside: avoid; }}
dt {{ font-size: 9pt; color: #41576a; }}
dd {{ margin: 2px 0 0; font-weight: 650; }}
.summary, .notice {{ padding: 9px 12px; margin: 10px 0; border-inline-start: 3px solid #168874; background: #f0f9f6; }}
.notice {{ border-color: #9c4a28; background: #ffefe8; }}
table {{ width: 100%; border-collapse: collapse; margin: 7px 0 12px; text-align: start; }}
th, td {{ padding: 7px 9px; border-bottom: 1px solid #dce8ee; vertical-align: top; }}
th {{ background: #e5f2f0; }}
tr, .finding {{ break-inside: avoid; }}
.metrics {{ table-layout: fixed; }}
.metrics th:first-child {{ width: 27%; }}
.metrics th:nth-child(n+2):nth-child(-n+4) {{ width: 10%; }}
.metrics a {{ white-space: nowrap; }}
.finding, .event {{ border: 1px solid #dce8ee; padding: 6px 10px; margin: 5px 0; border-radius: 7px; }}
.event {{ break-inside: avoid; line-height: 1.45; }}
.event table {{ margin-bottom: 2px; }}
.event th, .event td {{ padding: 5px 7px; }}
.rubric th {{ text-align: start; }}
.rubric th:first-child {{ width: 24%; }}
.rubric th:nth-child(2) {{ width: 14%; }}
.rubric th:last-child {{ width: 13%; }}
.rubric-level {{ display: block; color: #41576a; }}
.rubric blockquote {{ border-inline-start: 2px solid #168874; padding-inline-start: 7px; margin: 4px 0 0; white-space: pre-wrap; }}
.event h3, .finding h3 {{ margin-top: 0; }}
</style></head><body>
<header><p class="brand">HireGuard</p><h1>{title}</h1><p dir="auto">{_text(run.get('scenario_title'))}</p></header>
{content}</body></html>"""


def render_pdf(run: dict, events: list[dict], baseline: dict | None = None, baseline_events: list[dict] | None = None) -> bytes:
    from playwright.sync_api import Error, sync_playwright

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.set_content(report_html(run, events, baseline, baseline_events))
                page.evaluate("document.fonts.ready")
                return page.pdf(prefer_css_page_size=True, print_background=True)
            finally:
                browser.close()
    except Error as error:
        raise ReportUnavailable("Could not generate the report. Install Chromium using the setup in README.md.") from error
