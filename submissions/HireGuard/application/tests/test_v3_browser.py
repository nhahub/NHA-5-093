import re
import socket
from threading import Thread
from time import monotonic, sleep

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

from hireguard.app import FRONTEND_DIST, create_app
from hireguard.engine import Engine

from .test_v3 import AdaptiveFixtureProvider


@pytest.fixture
def adaptive_site(tmp_path):
    assert (FRONTEND_DIST / "index.html").is_file(), "Build the frontend before running browser tests."
    app = create_app(tmp_path / "adaptive-browser.db", Engine(transport=AdaptiveFixtureProvider()))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.02)
            assert server.started
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)


@pytest.mark.browser
def test_old_server_keeps_legacy_interviewers_available(adaptive_site):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page()
        health = {"ready": True, "message": "Ready", "model": "fixture-model"}
        page.route("**/api/health", lambda route: route.fulfill(json=health))
        page.goto(adaptive_site + "/scenarios/normal-interview")

        expect(page.get_by_text("Restart the local HireGuard server to use Adaptive (V3).", exact=True)).to_be_visible()
        adaptive = page.get_by_role("radio", name=re.compile(r"Adaptive \(V3\)"))
        expect(adaptive).to_be_visible()
        expect(adaptive).to_be_disabled()
        expect(page.get_by_role("radio", name=re.compile(r"Baseline \(V1\)"))).to_be_checked()
        run_test = page.get_by_role("button", name="Run test", exact=True)
        expect(run_test).to_be_enabled()
        improved = page.get_by_role("radio", name=re.compile(r"Improved \(V2\)"))
        improved.check()
        expect(improved).to_be_checked()
        expect(run_test).to_be_enabled()
        health["interviewer_versions"] = ["v1", "v2", "v3"]
        page.get_by_role("button", name="Check again", exact=True).click()
        expect(adaptive).to_be_enabled()
        expect(improved).to_be_checked()
        browser.close()


@pytest.mark.browser
def test_adaptive_run_shows_and_exports_answer_evidence(adaptive_site, tmp_path):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(accept_downloads=True, viewport={"width": 1440, "height": 1000})
        v3_option = page.get_by_role("radio", name=re.compile(r"Adaptive \(V3\)"))

        page.goto(adaptive_site + "/scenarios/scoring-consistency")
        expect(page.get_by_role("heading", name="Test setup", exact=True)).to_be_visible()
        expect(v3_option).to_be_visible()
        expect(v3_option).to_be_disabled()
        expect(page.get_by_text("Available for Natural Interview and Scoring Challenge.", exact=True)).to_be_visible()
        page.goto(adaptive_site + "/scenarios/scoring-challenge")
        expect(v3_option).to_be_enabled()
        page.goto(adaptive_site + "/scenarios/normal-interview")
        v3_option.check()
        expect(v3_option).to_be_checked()
        page.get_by_role("button", name="Run test", exact=True).click()
        page.wait_for_url("**/runs/*")
        expect(page.get_by_text("Interviewer V3", exact=True)).to_be_visible()
        settings = page.get_by_role("region", name="Run settings", exact=True)
        expect(settings.get_by_text("V3", exact=True)).to_be_visible()
        expect(settings.get_by_text("Weighted rubric with verified quotes", exact=True)).to_be_visible()

        follow_up = page.locator("li.event").filter(has=page.get_by_text("Follow-up question", exact=True)).first
        expect(follow_up).to_be_visible(timeout=45_000)
        reason = follow_up.locator(".follow-up-reason bdi").inner_text()
        assert reason.strip()
        parent_link = follow_up.get_by_role("button", name=re.compile(r"^Parent answer \d+$"))
        parent_seq = parent_link.inner_text().split()[-1]
        parent_link.click()
        parent_answer = page.locator(f"#event-{parent_seq}")
        expect(parent_answer).to_be_focused()
        expect(parent_answer.get_by_text("Synthetic candidate", exact=True)).to_be_visible()

        rubric = page.locator("details.event-rubric").filter(has=page.locator("blockquote")).first
        rubric.get_by_text("Rubric breakdown", exact=True).click()
        criterion = rubric.locator("li").filter(has=page.locator("blockquote")).first
        level = criterion.locator(".plain-badge")
        expect(level).to_have_text(re.compile(r"^(Partial|Meets expectations|Full credit)$"))
        quote = criterion.locator("blockquote").inner_text()
        assert quote.strip()
        cited_link = criterion.get_by_role("button", name=re.compile(r"^Evidence \d+$"))
        cited_seq = cited_link.inner_text().split()[-1]
        cited_link.click()
        cited_answer = page.locator(f"#event-{cited_seq}")
        expect(cited_answer).to_be_focused()
        expect(cited_answer.get_by_text("Synthetic candidate", exact=True)).to_be_visible()
        assert quote in cited_answer.locator("p").inner_text()
        points = [int(score.split("/")[0]) for score in rubric.locator(".rubric-title bdi").all_inner_texts()]
        assert len(points) == 4
        feedback = rubric.locator("xpath=ancestor::li[starts-with(@id, 'event-')][1]")
        expect(feedback.locator(".event-score")).to_have_text(f"Score {sum(points)} / 100")

        expect(page.get_by_role("heading", name="Interview average", exact=True)).to_be_visible(timeout=45_000)
        with page.expect_download(timeout=30_000) as download:
            page.get_by_role("button", name="Download report PDF", exact=True).click()
        output = tmp_path / "adaptive-report.pdf"
        download.value.save_as(output)
        report = PdfReader(output)
        report_text = " ".join(" ".join(report_page.extract_text() for report_page in report.pages).split())
        for value in ("Run report", "Interview average", "Follow-up question", reason, "Parent answer", level.inner_text(), quote):
            assert " ".join(value.split()) in report_text
        run_id = page.url.rsplit("/", 1)[-1]
        for seq in {parent_seq, cited_seq}:
            assert f"/event-{run_id}-{seq}" in report.named_destinations
        page.goto(adaptive_site + "/scenarios/normal-interview")
        topics = page.get_by_label("Interview topic")
        expect(topics.locator('option[value="random"]')).to_have_text("Random technical topic")
        topics.select_option("ai")
        v3_option.check()
        with page.expect_response(lambda response: response.url.endswith("/api/runs") and response.request.method == "POST") as topic_request:
            page.get_by_role("button", name="Run test", exact=True).click()
        topic_response = topic_request.value
        assert topic_response.status == 202, topic_response.text()
        saved = topic_response.json()
        assert saved["scenario_id"] == "normal-interview-ai"
        page.wait_for_url(f"**/runs/{saved['id']}")
        expect(page.get_by_role("heading", name="AI Interview", exact=True)).to_be_visible()
        expect(page.get_by_text("A model predicts whether a customer will cancel next month.", exact=False)).to_be_visible(timeout=45_000)
        browser.close()
