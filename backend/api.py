"""Revenue Lens HTTP and SSE entry points, including the local monitor UI."""

import asyncio
import json
import os
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException

from .datasets import ROOT, catalogue
from .investigation import InvestigationConflict, Investigations, preset_bytes, public_ack
from .model import ModelRouter, ModelSettings
from .store import TERMINAL, RunStore
from .supplements import MAX_UPLOAD_BYTES, SupplementError
from .tools import dashboard

Compare = Literal["wow", "dod"]
Profile = Literal["primary", "fallback"]


class ApiInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Focus(ApiInput):
    dimension: Literal["placement_id", "dsp_id", "media_type", "placement_x_dsp"]
    segment: str = Field(min_length=1, max_length=220)


class Start(ApiInput):
    case_id: str = Field(min_length=1, max_length=32)
    query: str = Field(min_length=1, max_length=1500)
    compare: Compare | None = None
    focus_slice: Focus | None = None
    mode: Literal["agent", "fixed_baseline", "replay"] = "agent"
    model_profile: Profile = "primary"


class Message(ApiInput):
    message: str = Field(min_length=1, max_length=1500)
    model_profile: Profile | None = None


class Preset(ApiInput):
    preset_supplement_id: Literal["sup_opt_1", "sup_opt_2"]


async def get_supplement(request, service, run_id):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type == "application/json":
        try:
            body = Preset.model_validate(await request.json())
        except ValueError as exc:
            raise SupplementError("UNKNOWN_SUPPLEMENT_PRESET", "Use one of the supported supplement preset IDs.") from exc
        return await run_in_threadpool(preset_bytes, service, run_id, body.preset_supplement_id)
    if content_type == "multipart/form-data":
        size = request.headers.get("content-length")
        if size and size.isdecimal() and int(size) > MAX_UPLOAD_BYTES + 16_384:
            raise SupplementError("INVALID_CSV_SIZE", "Upload a non-empty CSV of at most 2 MiB.")
        try:
            async with request.form(max_files=1, max_fields=0) as form:
                upload = form.get("file")
                if isinstance(upload, UploadFile):
                    data = await upload.read(MAX_UPLOAD_BYTES + 1)
                    if not data or len(data) > MAX_UPLOAD_BYTES:
                        raise SupplementError("INVALID_CSV_SIZE", "Upload a non-empty CSV of at most 2 MiB.")
                    return data
        except HTTPException as exc:
            raise SupplementError("INVALID_SUPPLEMENT_UPLOAD", "Attach one CSV in the file field.") from exc
    raise SupplementError("INVALID_SUPPLEMENT_UPLOAD", "Attach one CSV in the file field or provide a preset ID.")


def create_app(*, cases=None, run_directory=None, router=None):
    cases = Path(cases) if cases is not None else ROOT / "data" / "cases"
    runs = Path(run_directory or os.environ.get("REVENUE_LENS_RUN_DIR") or ROOT / "backend" / ".runs")
    router = router or ModelRouter(ModelSettings.from_environment())
    store = RunStore(runs)
    service = Investigations(cases, store, router)
    app = FastAPI(title="Revenue Lens", version="1.1")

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
        return {"status": "ok", "primary_model": primary.name, "fallback_model": fallback.name,
                "api_configured": primary.configured or fallback.configured,
                "primary_configured": primary.configured, "fallback_configured": fallback.configured}

    @app.get("/api/cases")
    def case_list():
        return catalogue(cases)

    @app.get("/api/dashboard/{dataset_id}")
    def get_dashboard(dataset_id: str, compare: Compare | None = None):
        with service.dataset(dataset_id, compare) as dataset:
            return dashboard(dataset)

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
                    if event["seq"] <= seen:
                        continue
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
        data = await get_supplement(request, service, run_id)
        run, duplicate = await run_in_threadpool(service.accept_supplement, run_id, data)
        if not duplicate:
            tasks.add_task(service.work, run["run_id"])
        return public_ack(run, supplements=True, deduplicated=duplicate)

    @app.post("/api/investigations/{run_id}/message")
    def message(run_id: str, body: Message):
        return service.message(run_id, body.message, body.model_profile)

    @app.get("/api/eval/summary")
    def evaluation():
        path = ROOT / "eval" / "results" / "summary.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"status": "pending"}

    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
    return app


app = create_app()
