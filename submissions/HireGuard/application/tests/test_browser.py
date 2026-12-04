import socket
from threading import Event, Thread
from time import monotonic, sleep

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

from hireguard.app import FRONTEND_DIST, create_app
from hireguard.engine import Engine

from .provider import CANDIDATE_ANSWER, REVIEW_TITLE, FixtureProvider


@pytest.fixture
def local_site(tmp_path):
    assert (FRONTEND_DIST / "index.html").is_file(), "Build the frontend before running browser tests."
    interview_gate = Event()
    app = create_app(tmp_path / "browser.db", Engine(transport=FixtureProvider(interview_gate=interview_gate)))
    with socket.socket() as socket_handle:
        socket_handle.bind(("127.0.0.1", 0))
        socket_handle.listen()
        port = socket_handle.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = Thread(target=server.run, kwargs={"sockets": [socket_handle]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while not server.started and thread.is_alive() and monotonic() < deadline:
                sleep(0.02)
            assert server.started
            yield f"http://127.0.0.1:{port}", interview_gate
        finally:
            interview_gate.set()
            server.should_exit = True
            thread.join(timeout=10)


@pytest.mark.browser
def test_english_journey_through_comparison_download(local_site, tmp_path):
    url, interview_gate = local_site
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(accept_downloads=True, viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        assert page.request.get(url + "/favicon.ico").ok
        expect(page.get_by_role("heading", name="Dashboard", exact=True)).to_be_visible()
        expect(page.locator('a[href="/scenarios/normal-interview"]').first).to_be_visible()
        page.screenshot(path=tmp_path / "dashboard.png", full_page=True, animations="disabled")
        page.goto(url + "/welcome")
        expect(page.locator("html")).to_have_attribute("lang", "en")
        expect(page.locator("html")).to_have_attribute("dir", "ltr")
        page.get_by_role("link", name="Start the demo", exact=True).click()
        page.locator('a[href="/scenarios/normal-interview"]').first.click()
        page.get_by_role("button", name="Run test", exact=True).click()
        page.wait_for_url("**/runs/*")
        original_url = page.url
        settings = page.get_by_role("region", name="Run settings", exact=True)
        expect(settings.get_by_text("V1", exact=True)).to_be_visible()
        expect(settings.get_by_text("Overall score (0–100)", exact=True)).to_be_visible()
        expect(settings.locator("dt")).to_have_text(["Interviewer version", "Scoring method", "AI model"])
        live_answer = page.get_by_text(CANDIDATE_ANSWER, exact=True)
        expect(live_answer).to_be_visible(timeout=35_000)
        expect(page.get_by_text("Tool · Load scenario cases", exact=True)).to_be_visible()
        page.reload()
        expect(live_answer).to_be_visible()
        expect(live_answer).to_have_count(1)
        interview_gate.set()
        expect(page.get_by_text(REVIEW_TITLE, exact=True)).to_be_visible(timeout=45_000)
        page.get_by_role("button", name="Confirm", exact=True).click()
        expect(page.get_by_role("button", name="Reopen review", exact=True)).to_be_visible()
        page.get_by_role("button", name="Evidence", exact=False).first.click()
        expect(page.locator('[id^="event-"]:focus')).to_be_visible()
        expect(page.get_by_role("button", name="Run again (V1)", exact=True)).to_be_visible()
        page.get_by_role("button", name="Compare V1 with V2", exact=True).click()
        page.wait_for_function("original => location.href !== original", arg=original_url)
        expect(settings.get_by_text("V2", exact=True)).to_be_visible()
        expect(settings.get_by_text("Four criteria (0–25 each)", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="Compare versions", exact=True)).to_be_visible(timeout=20_000)
        expect(page.get_by_role("link", name="Original run (V1)", exact=True)).to_be_visible()
        expect(page.get_by_role("columnheader", name="Original (V1)", exact=True)).to_be_visible()
        expect(page.get_by_role("columnheader", name="Comparison (V2)", exact=True)).to_be_visible()
        expect(page.get_by_role("columnheader", name="Difference", exact=True)).to_be_visible(timeout=20_000)
        page.get_by_text("Rubric breakdown", exact=True).first.click()
        expect(page.locator(".event-rubric[open]").get_by_text("Technical accuracy", exact=True)).to_be_visible()
        page.screenshot(path=tmp_path / "comparison.png", full_page=True, animations="disabled")
        with page.expect_download(timeout=30_000) as download_info:
            page.get_by_role("button", name="Download comparison PDF", exact=True).click()
        download = download_info.value
        output = tmp_path / "comparison.pdf"
        download.save_as(output)
        assert output.read_bytes().startswith(b"%PDF-")
        report = PdfReader(output)
        assert len(report.pages) >= 2
        first_page = report.pages[0].extract_text()
        assert all(value in first_page for value in ("Run comparison report", "Natural Interview", "70", "80", "+10"))
        page.goto(original_url)
        with page.expect_response(lambda response: response.url.endswith("/api/runs") and response.request.method == "POST") as rerun_info:
            page.get_by_role("button", name="Run again (V1)", exact=True).click()
        rerun_response = rerun_info.value
        assert rerun_response.status == 202
        rerun = rerun_response.json()
        assert rerun["scenario_id"] == "normal-interview"
        assert rerun["interviewer_version"] == "v1"
        assert rerun["baseline_id"] is None
        page.wait_for_url(f"**/runs/{rerun['id']}")
        expect(settings.get_by_text("V1", exact=True)).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(url + "/scenarios")
        expect(page.get_by_role("heading", name="Scenario library", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="US and UK English", exact=True)).to_be_visible()
        expect(page.locator('a[href="/scenarios/normal-interview"]').first).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        page.screenshot(path=tmp_path / "mobile.png", full_page=True, animations="disabled")
        assert not errors
        browser.close()

