"""FastAPI application for v10-candidate.5-simple (port 8536) with read-only evaluation endpoints."""
import argparse
from contextlib import asynccontextmanager
from functools import lru_cache
from hashlib import sha256
import json
import logging
import os
from pathlib import Path
import socket
from threading import Thread
from time import monotonic
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from candidate import Search
from api_errors import DEFAULT_CODES, MESSAGES, PublicJSONResponse, public_detail
from deadline_workers import (
    SEARCH_TIMEOUT_S, DeadlineExceeded, DemoError, DispatchedTimeout, QueueTimeout, WorkerError, Workers,
)
from service import FixtureService, Service

HERE = Path(__file__).resolve().parent


def create_app(factory=Service):
    workers = Workers(factory)

    def load(mode: str):
        lane = workers.lanes["bm25" if mode == "bm25" else "model"]
        try:
            workers.request(mode, "load", (mode,), monotonic() + 600)
        except Exception:
            logging.exception("Could not load %s", mode)
            lane.states = {
                m: {"phase": "disabled", "message": MESSAGES["INDEX_UNAVAILABLE" if m == "bm25" else "MODE_UNAVAILABLE"]}
                for m in lane.modes
            }

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Thread(target=load, args=("bm25",), daemon=True).start()
        Thread(target=load, args=("hybrid_rerank",), daemon=True).start()
        yield
        workers.close()

    app = FastAPI(lifespan=lifespan, default_response_class=PublicJSONResponse)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

    @app.middleware("http")
    async def deadline(request: Request, call_next):
        request.state.started = monotonic()
        request.state.request_id = uuid.uuid4().hex
        try:
            response = await call_next(request)
        except Exception:
            logging.exception("API request failed request_id=%s", request.state.request_id)
            response = error_response(request, 500, "INTERNAL_ERROR")
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    def error_response(request, status, code):
        return PublicJSONResponse({"detail": public_detail(code, request.state.request_id)}, status_code=status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        code = exc.detail.get("code") if isinstance(exc.detail, dict) else None
        if not isinstance(code, str) or code not in MESSAGES:
            code = DEFAULT_CODES.get(exc.status_code, "INTERNAL_ERROR")
        return error_response(request, exc.status_code, code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return error_response(request, 422, "INVALID_REQUEST")

    @app.get("/")
    def home():
        return FileResponse(HERE / "web/index.html", headers={"Cache-Control": "no-store"})

    @app.get("/assets/app.js")
    def javascript():
        return FileResponse(HERE / "candidate.js", media_type="text/javascript", headers={"Cache-Control": "no-store"})

    @app.get("/assets/display-data.json")
    def display():
        return {"dataset": workers.status(), "evaluation": None}

    @app.get("/favicon.ico")
    def favicon():
        return Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#065e55"/><text x="9" y="25" font-size="24" fill="white">§</text></svg>',media_type="image/svg+xml")

    @app.get("/api/status")
    def status():
        pids = {name: lane.process.pid if lane.process else None for name, lane in workers.lanes.items()}
        return {**workers.status(), "worker_pids": pids}

    @app.get("/api/corpus")
    def corpus():
        st = workers.status()
        return {
            "demo_build": st["demo_build"],
            "dataset_version": st["dataset_version"],
            "index_version": st["index_version"],
            "dense_version": st.get("dense_version"),
            "snapshot": st["snapshot"],
            "targets": st["targets"],
            "experimental": st["experimental"],
            "release_eligible": st["release_eligible"],
            "applicability": st.get("applicability", "pending_review"),
            "sources": st["sources"],
            "source_counts": st.get("source_counts", {}),
            "law_counts": st.get("law_counts", {}),
            "record_counts": st.get("record_counts", {}),
            "source_to_law": st.get("source_to_law", {}),
            "filter_law_ids": st.get("filter_law_ids", []),
            "filter_record_types": st.get("filter_record_types", []),
            "record_type_labels": st.get("record_type_labels", {}),
        }

    @app.post("/api/search")
    def search(payload: Search, request: Request):
        mode = payload.mode
        if not payload.query.strip():
            raise HTTPException(422, "Thiếu câu hỏi.")
        mode_state = workers.status()["modes"][mode]
        if mode_state["phase"] != "ready":
            code = "INDEX_UNAVAILABLE" if mode == "bm25" else "MODE_UNAVAILABLE"
            raise HTTPException(
                503,
                detail={"code": code},
            )
        try:
            response = workers.request(mode, "search", (mode, payload.model_dump()), request.state.started + SEARCH_TIMEOUT_S)
        except QueueTimeout:
            raise HTTPException(504, detail={"code": "SEARCH_QUEUE_TIMEOUT"})
        except DispatchedTimeout:
            Thread(target=load, args=(mode,), daemon=True).start()
            raise HTTPException(504, detail={"code": "SEARCH_TIMEOUT"})
        except (WorkerError, DemoError) as exc:
            code = "INDEX_UNAVAILABLE" if mode == "bm25" else "MODE_UNAVAILABLE"
            logging.exception("Search mode=%s unavailable request_id=%s", mode, request.state.request_id)
            raise HTTPException(503, detail={"code": code}) from exc
        if "_http_error" in response:
            error = response["_http_error"]
            detail = error["detail"]
            if error["status"] == 503 and isinstance(detail, dict) and "code" not in detail:
                detail = {"code": "INDEX_UNAVAILABLE" if mode == "bm25" else "MODE_UNAVAILABLE", **detail}
            raise HTTPException(error["status"], detail=detail)
        return response

    def detail(operation: str, rid: str, arg=None):
        try:
            res = workers.request("bm25", "detail", (operation, rid, arg), monotonic() + 600)
        except KeyError:
            raise HTTPException(404, "Bản ghi không thuộc corpus v10.")
        except (WorkerError, DemoError, DeadlineExceeded) as exc:
            logging.exception("Detail operation=%s unavailable", operation)
            raise HTTPException(503, detail={"code": "INDEX_UNAVAILABLE"}) from exc
        if isinstance(res, dict) and "_http_error" in res:
            error = res["_http_error"]
            raise HTTPException(error["status"], detail=error["detail"])
        return res

    @app.get("/api/records/{rid}")
    def record(rid: str):
        return detail("record", rid)

    @app.get("/api/images/{rid}/{image_name}")
    def image(rid: str, image_name: str):
        from v10_envelope import IMAGE_NAME_RE

        if (
            not image_name
            or "/" in image_name
            or "\\" in image_name
            or ".." in image_name
            or "\x00" in image_name
            or not IMAGE_NAME_RE.fullmatch(image_name)
        ):
            raise HTTPException(400, detail={"code": "INVALID_IMAGE_NAME", "message": "Tên tệp ảnh không hợp lệ."})
        res = detail("image", rid, image_name)
        return Response(res["content"], media_type="image/png",
                        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"})

    @app.get("/sources/{rid}/{index}", response_class=HTMLResponse)
    def source(rid: str, index: int):
        return detail("source", rid, index)

    @app.get("/sources/{rid}/{index}/original")
    def original(rid: str, index: int):
        value = detail("original", rid, index)
        fmt = value["format"]
        mime = {
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "html": "text/plain; charset=utf-8",
        }.get(fmt, "application/octet-stream")
        return FileResponse(
            value["path"],
            media_type=mime,
            filename=value["law"].replace("/", "-") + "." + (fmt or "bin"),
            content_disposition_type="inline" if fmt == "pdf" else "attachment",
        )

    @app.get("/api/evaluation/summary")
    def evaluation_summary():
        data = _load_eval_file("dev54_dashboard.json")
        return PublicJSONResponse(data, headers={"Cache-Control": "no-store"})

    @app.get("/api/evaluation/queries")
    def evaluation_queries():
        data = _load_eval_file("dev54_queries.json")
        return PublicJSONResponse(data, headers={"Cache-Control": "no-store"})

    @app.get("/api/evaluation/qrels/{qid}")
    def evaluation_qrels(qid: str):
        bundle = _load_eval_file("dev54_qrels.json")
        if qid not in bundle.get("judged", {}):
            raise HTTPException(404, "Không tìm thấy câu hỏi Dev54.")
        return PublicJSONResponse(
            {
                "qid": qid,
                "benchmark_name": bundle["benchmark_name"],
                "source_version": bundle["source_version"],
                "snapshot": bundle["snapshot"],
                "qrels_sha256": bundle["qrels_sha256"],
                "positive_count": bundle["positive_counts"][qid],
                "judged": bundle["judged"][qid],
                "required_groups": bundle["required_groups"][qid],
                "scoring_conventions": bundle["scoring_conventions"],
            },
            headers={"Cache-Control": "no-store"},
        )

    app.mount("/assets", StaticFiles(directory=HERE / "web"), name="assets")
    return app


def _eval_dir() -> Path:
    return Path(os.environ.get("VTLS_EVAL_DIR", str(HERE.parent / "evaluation/v105/display"))).resolve()


@lru_cache(maxsize=8)
def _load_eval_verified(eval_root: str, filename: str, manifest_mtime_ns: int):
    root = Path(eval_root)
    manifest_path = root / "eval_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Missing eval_manifest.json")
    manifest = json.loads(manifest_path.read_bytes().decode("utf-8"))
    meta = (manifest.get("files") or {}).get(filename)
    if not meta:
        raise KeyError(filename)
    target = (root / filename).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise FileNotFoundError(filename)
    raw = target.read_bytes()
    if len(raw) != meta["size_bytes"] or sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError(f"Evaluation artifact checksum mismatch: {filename}")
    return json.loads(raw.decode("utf-8"))


def _load_eval_file(filename: str):
    root = _eval_dir()
    manifest_path = root / "eval_manifest.json"
    try:
        mtime = manifest_path.stat().st_mtime_ns
        return _load_eval_verified(str(root), filename, mtime)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        logging.warning("Read-only evaluation artifact unavailable (%s): %s", filename, exc)
        raise HTTPException(503, detail={"code": "INDEX_UNAVAILABLE"}) from exc


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run VTLS Demo v10 FastAPI server")
    cli.add_argument("--port", type=int, default=8536)
    cli.add_argument("--bundle-dir", type=Path)
    cli.add_argument("--model-cache", type=Path)
    cli.add_argument("--hf-hub-cache", type=Path)
    cli.add_argument("--fixture-dir", type=Path)
    args = cli.parse_args()
    if args.port in {8515, 8524, 8525, 8526, 8529, 8530, 8531, 8532, 8533, 8534, 8535} or not 1024 <= args.port <= 65535:
        cli.error("Cần cổng thử riêng trong khoảng 1024-65535 (tránh 8515, 8524-8526, 8529-8535).")
    if args.bundle_dir:
        os.environ["VTLS_V10_BUNDLE_DIR"] = str(args.bundle_dir.resolve())
    if args.model_cache:
        os.environ["VTLS_MODEL_CACHE"] = str(args.model_cache.resolve())
    if args.hf_hub_cache:
        os.environ["HF_HUB_CACHE"] = str(args.hf_hub_cache.resolve())
    if args.fixture_dir:
        args.fixture_dir.mkdir(parents=True, exist_ok=True)
        os.environ["VTLS_TC11_DIR"] = str(args.fixture_dir.resolve())
    with socket.socket() as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", args.port))
        listener.listen()
        print(f"http://127.0.0.1:{args.port}/", flush=True)
        uvicorn.Server(
            uvicorn.Config(create_app(FixtureService if args.fixture_dir else Service), host="127.0.0.1", port=args.port)
        ).run(sockets=[listener])
