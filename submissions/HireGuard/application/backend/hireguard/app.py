import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event as ThreadEvent, Thread
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from .engine import DEFAULT_MODEL, Engine, EngineError
from .interview_topics import resolve_topic
from .models import Comparison, Event, Health, Result, ReviewRequest, Run, RunRequest, Scenario
from .report import ReportUnavailable, compare_metrics, render_pdf
from .scenarios import list_scenarios
from .store import ConflictingState, Job, MissingRecord, Store


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB = PROJECT_ROOT / "data" / "hireguard.sqlite3"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
LOGGER = logging.getLogger(__name__)


class RunWorker:
    def __init__(self, store: Store, engine: Engine) -> None:
        self.store = store
        self.engine = engine
        self._stopping = ThreadEvent()
        self._wake = ThreadEvent()
        self._thread = Thread(target=self._work, name="hireguard-worker", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def notify(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stopping.set()
        self.notify()
        self._thread.join()

    def _work(self) -> None:
        while not self._stopping.is_set():
            self._wake.clear()
            try:
                job = self.store.claim_next() if self.engine.ready else None
                if job is not None:
                    self._execute(job)
                    continue
            except Exception as error:
                LOGGER.error("Queue processing failed (%s)", type(error).__name__)
            self._wake.wait(timeout=0.5)

    def _execute(self, job: Job) -> None:
        def emit(kind: str, actor: str, message: str, data: dict[str, Any] | None = None) -> int:
            return self.store.append_event(job.id, kind, actor, message, data)

        try:
            output = self.engine.execute(job.snapshot, job.interviewer_version, emit, replay=job.replay)
            result = Result.model_validate(output)
            replay = output.get("replay")
            if replay is not None and not isinstance(replay, dict):
                raise ValueError("Replay data must be an object")
            if len({metric.key for metric in result.metrics}) != len(result.metrics):
                raise ValueError("Result metrics must have distinct keys")
            if len({finding.id for finding in result.findings}) != len(result.findings):
                raise ValueError("Result findings must have distinct IDs")
            for finding in result.findings:
                if finding.source == "agent":
                    finding.review_status = "pending"
            self.store.complete(job.id, result.model_dump(), replay)
        except EngineError as error:
            self.store.fail(job.id, str(error), error.code)
        except Exception as error:
            LOGGER.error("Execution of run %s failed (%s)", job.id, type(error).__name__)
            message = "The run failed. Previously recorded evidence is available."
            self.store.fail(job.id, message, "execution_error")


class SPAFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        requested = Path(path)
        if requested.parts[:1] == ("api",):
            raise StarletteHTTPException(status_code=404)
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as error:
            if error.status_code != 404 or requested.suffix:
                raise
            return await super().get_response("index.html", scope)


def engine_from_env() -> Engine:
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("GOOGLE_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    provider = os.environ.get("HIREGUARD_PROVIDER", "").strip().lower()
    provider = provider or ("gemini" if gemini_key or not openai_key else "openai")
    model = os.environ.get("HIREGUARD_MODEL", "").strip() or None
    if provider == "gemini" and model == DEFAULT_MODEL:
        # Previous versions set the OpenAI default explicitly in the example environment.
        model = None
    keys = {"gemini": gemini_key, "openai": openai_key}
    return Engine(
        model=model, api_key=keys.get(provider), provider=provider,
        interviewer_gemini_key=os.environ.get("HIREGUARD_INTERVIEWER_GEMINI_API_KEY"),
    )


def create_app(db_path: str | Path | None = None, engine: Engine | None = None) -> FastAPI:
    store = Store(db_path if db_path is not None else os.environ.get("HIREGUARD_DB_PATH") or DEFAULT_DB)
    active_engine = engine if engine is not None else engine_from_env()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        store.initialize()
        store.recover_interrupted()
        worker = RunWorker(store, active_engine)
        application.state.worker = worker
        worker.start()
        try:
            yield
        finally:
            await asyncio.to_thread(worker.stop)

    application = FastAPI(title="HireGuard", lifespan=lifespan)
    api = APIRouter(prefix="/api")

    @application.exception_handler(MissingRecord)
    async def not_found(request: Request, error: MissingRecord) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=404)

    @application.exception_handler(ConflictingState)
    async def conflict(request: Request, error: ConflictingState) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=409)

    def require_ready() -> None:
        if not active_engine.ready:
            raise HTTPException(status_code=503, detail=active_engine.message)

    @api.get("/health", response_model=Health)
    def health():
        return active_engine.health()

    @api.get("/scenarios", response_model=list[Scenario])
    def scenarios():
        return list_scenarios()

    @api.get("/runs", response_model=list[Run])
    def runs():
        return store.list_runs()

    @api.post("/runs", response_model=Run, status_code=202)
    def create_run(body: RunRequest):
        try:
            scenario_id = resolve_topic(body.scenario_id, body.interview_topic)
            snapshot = active_engine.snapshot(scenario_id, body.interviewer_version)
        except KeyError:
            raise MissingRecord("Scenario not found.") from None
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        require_ready()
        run = store.enqueue(snapshot, body.interviewer_version)
        application.state.worker.notify()
        return run

    @api.get("/runs/{run_id}", response_model=Run)
    def run_detail(run_id: str):
        return store.get_run(run_id)

    @api.get("/runs/{run_id}/events", response_model=list[Event])
    def run_events(run_id: str, after: int = Query(default=0, ge=0, le=2**63 - 1)):
        return store.get_events(run_id, after)

    @api.post("/runs/{run_id}/retest", response_model=Run, status_code=202)
    def retest(run_id: str):
        snapshot, replay = store.retest_source(run_id)
        require_ready()
        if not active_engine.supports(snapshot):
            raise ConflictingState(
                "The saved scenario, rubric, or model settings are unavailable. "
                "Start a new V1 run with the current settings."
            )
        run = store.enqueue(snapshot, "v2", baseline_id=run_id, replay=replay)
        application.state.worker.notify()
        return run

    @api.patch("/runs/{run_id}/findings/{finding_id}", response_model=Run)
    def review(run_id: str, finding_id: str, body: ReviewRequest):
        return store.review(run_id, finding_id, body.review_status)

    @api.get("/runs/{run_id}/compare", response_model=Comparison)
    def compare(run_id: str):
        retest_run = store.get_run(run_id)
        baseline_id = retest_run["baseline_id"]
        if baseline_id is None or retest_run["status"] not in {"completed", "failed"}:
            raise ConflictingState("Comparisons are available after a linked retest finishes.")
        baseline = store.get_run(baseline_id)
        return {"baseline": baseline, "retest": retest_run, "metrics": compare_metrics(baseline, retest_run)}

    @api.get("/runs/{run_id}/report.pdf", response_class=Response)
    def report(run_id: str):
        run, events, baseline, baseline_events = store.report_inputs(run_id)
        try:
            pdf = render_pdf(run, events, baseline, baseline_events)
        except ReportUnavailable as error:
            raise HTTPException(status_code=503, detail=str(error)) from None
        return Response(
            pdf,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="hireguard-{run_id}.pdf"', "Cache-Control": "no-store"},
        )

    application.include_router(api)
    if (FRONTEND_DIST / "index.html").is_file():
        application.mount("/", SPAFiles(directory=FRONTEND_DIST, html=True), name="frontend")
    return application
