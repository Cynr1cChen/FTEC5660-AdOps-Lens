"""Serve the monitor UI against v2 without modifying the frozen v1 API."""

import asyncio
import json
import os
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from backend.api import Compare, Message, Preset, Start, get_supplement
from backend.datasets import ROOT
from backend.investigation import InvestigationConflict, public_ack
from backend.model import ModelSettings
from backend.store import TERMINAL
from backend.supplements import SupplementError
from backend.tools import dashboard

from .agent import ALTERNATE_RESERVE_SEC, model_budget
from .calendar_guard import calendar_warning
from .datasets import CASES, DOD, monitor_catalogue
from .investigation import MonitorInvestigations, MonitorStore
from .provider import InteractiveRouter

V1_RUNS = ROOT / "backend" / ".runs"


class MonitorAssets(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(*, cases=None, dod=None, run_directory=None, legacy_directory=None, router=None):
    cases = Path(cases or CASES)
    dod = Path(dod) if dod is not None else (DOD if cases.resolve() == CASES else None)
    configured_directory = os.environ.get("REVENUE_LENS_V2_RUN_DIR")
    directory = Path(run_directory or configured_directory or (V1_RUNS / "v2"))
    legacy = Path(legacy_directory) if legacy_directory else (V1_RUNS if run_directory is None else None)
    recordings = ROOT / "data/v2/recordings" if cases.resolve() == CASES else None
    store = MonitorStore(directory, legacy, recordings)
    router = router or InteractiveRouter(ModelSettings.from_environment())
    service = MonitorInvestigations(cases, store, router, dod)
    app = FastAPI(title="AdOps Lens", version="2.0")

    @app.exception_handler(FileNotFoundError)
    async def not_found(_request, _error):
        return JSONResponse({"error_code": "NOT_FOUND", "message": "Dataset or investigation not found."}, status_code=404)

    @app.exception_handler(InvestigationConflict)
    async def conflict(_request, error):
        return JSONResponse({"error_code": "INVESTIGATION_CONFLICT", "message": str(error)}, status_code=409)

    @app.exception_handler(SupplementError)
    async def invalid_supplement(_request, error):
        return JSONResponse(error.detail, status_code=422)

    @app.get("/api/health")
    def health():
        primary, fallback = router.settings.primary, router.settings.fallback
        return {"status": "ok", "runtime_version": "2", "primary_model": primary.name, "fallback_model": fallback.name,
                "general_chat": True,
                "api_configured": primary.configured or fallback.configured,
                "primary_configured": primary.configured, "fallback_configured": fallback.configured,
                "model_time_budget_sec": {"initial": model_budget(router.settings, False),
                                          "followup": model_budget(router.settings, True),
                                          "alternate_reserve_max": ALTERNATE_RESERVE_SEC}}

    entries = monitor_catalogue(cases, dod, service.calendar)

    @app.get("/api/cases")
    def case_list():
        return entries

    @app.get("/api/dashboard/{dataset_id}")
    def get_dashboard(dataset_id: str, compare: Compare | None = None):
        with service.dataset(dataset_id, compare) as dataset:
            return {**dashboard(dataset), "baseline_origin": dataset.baseline_origin,
                    "calendar_warning": calendar_warning(dataset.comparison.current, dataset.comparison.baseline)}

    @app.post("/api/investigations")
    def start(body: Start, tasks: BackgroundTasks):
        try:
            run = service.create(body.model_dump())
        except InvestigationConflict:
            raise
        except ValueError as exc:
            raise HTTPException(422, "The selected focus slice is invalid for this comparison.") from exc
        tasks.add_task(service.work, run["run_id"])
        return public_ack(run)

    @app.post("/api/conversations")
    def open_conversation(body: Start):
        return public_ack(service.open_conversation(body.model_dump()))

    @app.get("/api/investigations/{run_id}")
    def snapshot(run_id: str):
        return store.public(store.get(run_id))

    @app.get("/api/investigations/{run_id}/stream")
    async def stream(run_id: str, request: Request):
        await run_in_threadpool(store.get, run_id)
        cursor = request.headers.get("last-event-id", "0")

        async def events():
            seen = int(cursor) if cursor.isdecimal() and len(cursor) < 16 else 0
            idle = 0
            while not await request.is_disconnected():
                state = await run_in_threadpool(store.get, run_id)
                for event in state["_events"]:
                    if event["seq"] > seen:
                        seen = event["seq"]
                        payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
                        yield f"id: {seen}\nevent: {event['event_type']}\ndata: {payload}\n\n"
                        idle = 0
                if state["status"] in TERMINAL:
                    return
                if idle >= 40:
                    yield ": heartbeat\n\n"
                    idle = 0
                await asyncio.sleep(.25)
                idle += 1

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/investigations/{run_id}/supplement")
    async def supplement(run_id: str, request: Request, tasks: BackgroundTasks):
        content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type == "application/json":
            try:
                body = Preset.model_validate(await request.json())
            except ValueError as exc:
                raise SupplementError("UNKNOWN_SUPPLEMENT_PRESET", "Use one of the supported supplement preset IDs.") from exc
            data = await run_in_threadpool(service.preset, run_id, body.preset_supplement_id)
        else:
            data = await get_supplement(request, service, run_id)
        run, duplicate = await run_in_threadpool(service.accept_supplement, run_id, data)
        if not duplicate:
            tasks.add_task(service.work, run["run_id"])
        return public_ack(run, supplements=True, deduplicated=duplicate)

    @app.post("/api/investigations/{run_id}/message")
    def message(run_id: str, body: Message):
        return service.message(run_id, body.message, body.model_profile)

    @app.get("/api/eval/comparison")
    def comparison_results():
        path = ROOT / "eval" / "results" / "comparison_v2.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"status": "pending"}

    @app.get("/api/eval/summary")
    def evaluation():
        path = ROOT / "eval" / "results" / "summary.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"status": "pending"}

    @app.get("/", include_in_schema=False)
    def monitor_home():
        return RedirectResponse("/workbench/", headers={"Cache-Control": "no-store"})

    app.mount("/workbench", MonitorAssets(directory=ROOT / "frontend", html=True), name="workbench")
    app.mount("/", MonitorAssets(directory=ROOT / "frontend", html=True), name="frontend_assets")
    return app


app = create_app()
