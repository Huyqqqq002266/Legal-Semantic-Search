"""Same-origin FastAPI and web server for the local Hybrid v6 demo."""
import logging
import os
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from threading import Thread
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .backend import DemoError, Service
from .query import classify
from .workers import DeadlineExceeded, LOAD_TIMEOUT_S, SEARCH_TIMEOUT_S, WorkerError, Workers


WEB = Path(__file__).with_name("web")
TT38_PDF = Path(os.environ.get("VTLS_ASSET_ROOT", str(WEB.parents[1]))) / (
    "data/raw/official/38-2024-TT-BGTVT/congbao-1355-1356.pdf"
)
TT38_PDF_SHA256 = "e27582e2bce4aee27ebc85ffc43731790f887782375ab76e52e2f61981603689"
Mode = Literal["bm25", "dense", "hybrid", "hybrid_rerank"]
Law = Literal["35/2024/QH15", "36/2024/QH15", "168/2024/NĐ-CP",
              "35/2024/TT-BGTVT", "38/2024/TT-BGTVT", "51/2024/TT-BGTVT"]


class SearchRequest(BaseModel):
    mode: Mode
    query: str = Field(max_length=1000)
    top_k: int = Field(default=10, ge=1, le=20)
    prefer_conditions: bool = False
    explain_conditions: bool = False
    guided: bool = False
    law_id: Law | None = None
    vehicle: Literal["car", "motorcycle", "pedestrian"] | None = None


def create_app(service_factory=Service):
    workers = Workers(service_factory)

    def warm(modes):
        for mode in modes:
            try:
                workers.request(mode, "load", (mode,), monotonic() + LOAD_TIMEOUT_S)
            except (DeadlineExceeded, DemoError, WorkerError):
                logging.getLogger(__name__).info("Could not preload %s", mode, exc_info=True)

    @asynccontextmanager
    async def lifespan(app):
        if os.environ.get("VTLS_PRELOAD") == "1":
            Thread(target=warm, args=(("bm25",),), daemon=True).start()
            preload_model_modes = ("hybrid", "hybrid_rerank") if os.environ.get("VTLS_PRELOAD_RERANK") == "1" else ("hybrid",)
            models = tuple(mode for mode in preload_model_modes
                           if workers.initial["modes"][mode]["phase"] != "disabled")
            if models:
                Thread(target=warm, args=(models,), daemon=True).start()
        yield
        workers.close()

    app = FastAPI(title="Legal Semantic Search · v6 demo", lifespan=lifespan)
    app.mount("/assets", StaticFiles(directory=WEB), name="assets")

    @app.middleware("http")
    async def identify(request: Request, call_next):
        request.state.started = monotonic()
        request.state.request_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(WEB / "index.html")

    @app.get("/sources/tt38-cong-bao.pdf", include_in_schema=False)
    def tt38_pdf():
        try:
            content = TT38_PDF.read_bytes()
        except OSError as exc:
            raise HTTPException(404, detail="Thiếu bản Công báo trong repository. Xem liên kết Công báo Chính phủ.") from exc
        if sha256(content).hexdigest() != TT38_PDF_SHA256:
            raise HTTPException(409, detail="SHA-256 của bản Công báo khác với hồ sơ nguồn.")
        return Response(content, media_type="application/pdf",
                        headers={"Content-Disposition": 'inline; filename="38-2024-TT-BGTVT-cong-bao.pdf"'})

    @app.get("/api/status")
    def status():
        return workers.status()

    @app.get("/healthz")
    def live():
        return {"alive": True, **{key: workers.initial[key] for key in
                                    ("demo_build", "profile", "dataset_version", "index_version")}}

    @app.get("/api/ready")
    def ready(mode: Mode | None = None):
        current = workers.status()
        modes = current["modes"]
        required = (mode,) if mode else tuple(key for key, value in modes.items() if value["phase"] != "disabled")
        available = all(modes[name]["phase"] == "ready" for name in required)
        return JSONResponse({**current, "ready": available, "checked_modes": required}, status_code=200 if available else 503)

    @app.post("/api/load/{mode}")
    def load(mode: Mode):
        try:
            workers.request(mode, "load", (mode,), monotonic() + LOAD_TIMEOUT_S)
        except DeadlineExceeded as exc:
            raise HTTPException(504, detail={"mode": mode, "message": "Hết thời hạn nạp chế độ."}) from exc
        except DemoError as exc:
            raise HTTPException(503, detail={"mode":mode,"message":str(exc)}) from exc
        except WorkerError as exc:
            raise HTTPException(500, detail={"mode": mode, "message": "Lỗi nội bộ khi nạp chế độ."}) from exc
        return workers.status()

    @app.post("/api/search")
    def search(payload: SearchRequest, request: Request):
        normalized, decision, message = classify(payload.query)
        if decision != "search":
            return {"mode": payload.mode, "state": decision, "message": message, "results": [],
                    "answer": None, "answer_message": message,
                    "answer_status": "clarify" if decision in {"clarify", "empty"} else "not_found"}
        deadline = request.state.started + SEARCH_TIMEOUT_S
        try:
            args = (payload.mode, normalized, payload.top_k)
            prefer = payload.prefer_conditions and payload.mode in ("hybrid", "hybrid_rerank")
            if payload.guided or payload.law_id or payload.vehicle:
                args += (prefer, payload.explain_conditions, payload.guided, payload.law_id, payload.vehicle)
            elif payload.explain_conditions:
                args += (prefer, True)
            elif prefer:
                args += (True,)
            result = workers.request(payload.mode, "search", args, deadline)
        except DeadlineExceeded as exc:
            raise HTTPException(504, detail={"mode": payload.mode, "code": "SEARCH_TIMEOUT",
                "request_id": request.state.request_id, "message": "Tra cứu đã vượt thời hạn 30 giây."}) from exc
        except DemoError as exc:
            raise HTTPException(503, detail={"mode":payload.mode,"message":str(exc)}) from exc
        except Exception as exc:
            logging.getLogger(__name__).exception("Live %s query failed", payload.mode)
            raise HTTPException(500, detail={"mode":payload.mode,"message":"Lỗi nội bộ khi tra cứu."}) from exc
        result.setdefault("state", "results" if result["results"] else "no_hits")
        return result

    @app.get("/api/records/{record_id}")
    def detail(record_id: str):
        try:
            return workers.request("bm25", "detail", (record_id,), monotonic() + LOAD_TIMEOUT_S)
        except KeyError as exc:
            raise HTTPException(404, detail={"message":"Record ID không có trong dataset v6."}) from exc
        except DemoError as exc:
            raise HTTPException(409, detail={"message":str(exc)}) from exc
        except DeadlineExceeded as exc:
            raise HTTPException(504, detail={"message":"Hết thời hạn mở căn cứ."}) from exc
        except WorkerError as exc:
            raise HTTPException(500, detail={"message":"Lỗi nội bộ khi mở căn cứ."}) from exc

    return app


app = create_app()
