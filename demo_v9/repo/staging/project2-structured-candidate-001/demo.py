"""Serve a local v9 candidate using the runtime pinned by Dev54."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from html import escape
import logging
from pathlib import Path
import socket
import sys
from threading import Thread
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

HERE = Path(__file__).resolve().parent
V9 = HERE / "bundle"
BASELINE = HERE.parent / "v9-dev54-baseline-001"
sys.path.insert(0, str(HERE.parent / "v9-full-coverage-001"))
import benchmark as bench
from answers import select_answer
import ranking

BUILD = "project2-structured-candidate.1"
Mode = Literal["bm25", "dense", "hybrid", "hybrid_rerank"]
app = FastAPI(title=BUILD)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
active = vectors = catalog = None
failure = None


def verify_pins():
    pins = bench.load(HERE / "data_config.json")
    expected = pins["pinned_sha256"]
    checked = {}
    for ref, digest in expected.items():
        path = bench.ROOT / ref
        if bench.sha(path) != digest:
            raise ValueError(f"Sai SHA-256: {path}")
        checked[path.relative_to(HERE.parent).as_posix()] = digest
    return checked


def initialize(load_models=True):
    global active, vectors, catalog, failure
    try:
        pinned = verify_pins()
        start = perf_counter()
        from types import SimpleNamespace
        sys.path[:0] = [str(V9 / "dataset"), str(V9), str(bench.V8_UI), str(bench.ROOT)]
        from rebuild import open_bm25
        from v8_models import VectorRuntime
        adapter, state = open_bm25(V9 / "bm25")
        consumer = state["consumer"]
        ids = [entry["record_id"] for entry in state["mapping"]]
        counts = Counter(entry["law_id"] for entry in state["mapping"])
        titles = {}
        for row in state["projected"]:
            if row["record_type"] == "chunk.v1":
                titles.setdefault(row["law_id"], row["text_for_search"].split("\n", 1)[0])
        sources = [
            {"source_id": key, "law_id": entry["law_id"],
             "title": entry.get("title") or titles.get(entry["law_id"]) or entry["law_id"],
             "indexed": counts[entry["law_id"]]}
            for key, entry in consumer.sources.items()
        ]
        expected = bench.load(HERE / "data_config.json")
        if (len(ids) != expected['targets'] or len(set(ids)) != expected['targets'] or set(ids) != set(consumer.targets)
                or ids != [r["record_id"] for r in state["projected"]]
                or set(counts) != {r["law_id"] for r in sources} or len(sources) != 7
                or counts != consumer.manifest["source_counts"]
                or consumer.manifest["snapshot_date"] != "2025-01-01"
                or consumer.manifest['dataset_version'] != expected['dataset_version']
                or state['manifest']['index_version'] != expected['index_version']):
            raise ValueError("Corpus, projection hoặc mapping BM25 không đúng binding v9.")
        active = SimpleNamespace(adapter=adapter, state=state,
                                 mapping={entry["record_id"]: entry for entry in state["mapping"]})
        vectors = VectorRuntime()
        catalog = {"dataset_version": consumer.manifest["dataset_version"],
                   "index_version": state["manifest"]["index_version"],
                   "targets": len(ids), "mapped_unique_ids": len(set(ids)),
                   "snapshot": consumer.manifest["snapshot_date"], "sources": sources,
                   "filter_law_ids": sorted(counts), "pinned_sha256": pinned,
                   "bm25_load_ms": (perf_counter() - start) * 1000}
        if load_models:
            vectors.load(active, V9 / "dense")
    except Exception as error:
        failure = f"{type(error).__name__}: {error}"
        logging.exception("v9 demo startup failed")


def reserve_dense(ordered, *, depth=10, dense_depth=4):
    original = ordered[:depth]
    original_ids = {row["record_id"] for row in original}
    dense_top = sorted(ordered, key=lambda row: row["dense_rank"])[:dense_depth]
    extras = [row for row in dense_top if row["record_id"] not in original_ids]
    retained = len(original) - len(extras)
    final = original[:retained] + extras
    def trace(rows):
        return [{key: row[key] for key in ("record_id", "rrf_rank", "dense_rank")} for row in rows]
    return final, {"original": trace(original), "dense_top4": trace(dense_top),
                   "added": trace(extras), "dropped": trace(original[retained:]), "input": trace(final)}


def rank_with_reserved_dense(query, top_k, law):
    state = active.state
    with vectors.compute_lock:
        size = len(state["mapping"])
        all_hits = vectors.hf.search_hybrid_rrf(active.adapter, state, vectors.dense, vectors.encoder, query,
                                                 top_k=top_k, rrf_pool_k=size, rrf_k=60)["rrf_top_pool"]
        scoped = [row for row in all_hits if not law or row["law_id"] == law]
        candidates, trace = reserve_dense(scoped)
        ranked = vectors.hf.rerank_rrf_candidates(state, vectors.reranker, query, candidates, top_k=len(candidates))[
            "results"] if candidates else []
        if {h["record_id"] for h in ranked} != {h["record_id"] for h in candidates} or len(ranked) != len(candidates):
            raise ValueError("Reranker không trả về đúng pool đã gửi.")
        # Preserve the original RRF ranks for model tie-breaking and diagnostics.
        # A client asking for >10 may read remaining RRF candidates as in the existing API.
        candidate_ids = {row["record_id"] for row in candidates}
        tail = [row for row in scoped if row["record_id"] not in candidate_ids]
        return [dict(hit, rank=i) for i, hit in enumerate((ranked + tail)[:top_k], 1)], trace


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode = "bm25"
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=10, ge=1, le=20)
    law_id: str | None = None
    reserve_dense: StrictBool = False
    evidence_rerank: StrictBool = False
    condition_revision: Literal[1, 2] | None = None
    guided: Literal[False] = False
    prefer_penalties: Literal[False] = False
    prefer_conditions: Literal[False] = False
    include_answer: bool = True


def ensure(mode="bm25"):
    if failure or catalog is None:
        raise HTTPException(503, {"mode": mode, "message": failure or "Đang kiểm corpus và chỉ mục v9."})
    if mode == "bm25":
        return
    mode_state = vectors.statuses[mode]
    if mode_state["phase"] != "ready":
        raise HTTPException(503, {"mode": mode, "message": mode_state.get("message")})


@app.get("/")
def home():
    return FileResponse(HERE / "web/index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/status")
def status():
    phase = "disabled" if failure else "loading"
    loading = {"phase": phase, "message": failure or "Đang kiểm dữ liệu và nạp mô hình v9."}
    modes = {"bm25": {"phase": "ready", "load_ms": catalog["bm25_load_ms"]} if catalog else loading}
    modes.update({mode: (vectors.statuses[mode] if vectors and vectors.statuses[mode]["phase"] != "loading"
                         else loading) for mode in bench.MODES[1:]})
    return {"demo_build": BUILD, **(catalog or {}), "modes": modes,
            "dense_binding": vectors.provenance if vectors else None,
            "experimental": True, "release_eligible": False, "default_reserve_dense": False,
            "evidence_rerank_profile": ranking.PROFILE, "default_evidence_rerank": False}


@app.get("/assets/display-data.json")
def display_data():
    candidate_metrics = HERE / "v2/metrics.json"
    path = candidate_metrics if candidate_metrics.is_file() else HERE / "metrics.json"
    evaluation = bench.load(path) if catalog and path.is_file() else None
    if evaluation and any(evaluation["binding"].get(key) != catalog[key]
                          for key in ("dataset_version", "index_version", "targets")):
        evaluation = None
    return {"dataset": catalog, "evaluation": evaluation}


@app.post("/api/search")
def search(payload: Request):
    ensure(payload.mode)
    query = payload.query.strip()
    if not query or (payload.law_id and payload.law_id not in catalog["filter_law_ids"]):
        raise HTTPException(422, "Thiếu câu hỏi hoặc văn bản không nằm trong corpus v9.")
    if (payload.reserve_dense or payload.evidence_rerank) and payload.mode != "hybrid_rerank":
        raise HTTPException(422, "Pool thử nghiệm chỉ áp dụng cho Hybrid + Reranker.")
    if payload.reserve_dense and payload.evidence_rerank:
        raise HTTPException(422, "Mỗi lượt chỉ chọn một cấu hình thử nghiệm.")
    if payload.condition_revision is not None and not payload.evidence_rerank:
        raise HTTPException(422, "Phiên bản đối chiếu chỉ áp dụng cho chế độ thử nghiệm.")
    condition_revision = payload.condition_revision or 2
    start = perf_counter()
    trace = None
    try:
        if payload.mode == "bm25":
            ranked = active.adapter.search_loaded(active.state, query, top_k=payload.top_k,
                                                  law_id=payload.law_id)["results"]
        elif payload.evidence_rerank:
            ranked, trace = ranking.execute(vectors, active.state, query, payload.top_k,
                                            payload.law_id, material, checked_proof, condition_revision)
        elif payload.reserve_dense:
            ranked, trace = rank_with_reserved_dense(query, payload.top_k, payload.law_id)
        else:
            ranked, trace = vectors.search(payload.mode, query, payload.top_k, payload.law_id)
    except Exception as error:
        logging.exception("v9 query failed")
        raise HTTPException(503, {"mode": payload.mode, "message": f"{type(error).__name__}: {error}"}) from error
    retrieval_ms = (perf_counter() - start) * 1000
    answer = select_answer(query, ranked, material, checked_proof, link_for) if payload.include_answer else None
    return {"mode": payload.mode, "executed_mode": payload.mode, "query": query,
            "law_id": payload.law_id, "top_k": payload.top_k, "reserve_dense": payload.reserve_dense,
            "evidence_rerank": payload.evidence_rerank,
            "executed_profile": trace["profile"] if payload.evidence_rerank else (
                "reserve-dense-top4" if payload.reserve_dense else "original"),
            "dataset_version": catalog["dataset_version"], "index_version": catalog["index_version"],
            "state": "results" if ranked else "no_hits", "results": ranked,
            "rerank_trace": trace, "answer": answer, "answer_status": answer["status"] if answer else None,
            "search_ms": retrieval_ms, "server_ms": (perf_counter() - start) * 1000,
            "experimental": True, "legal_verified": False}


def position(locator):
    page = locator.get("page_start", locator.get("page"))
    if page:
        return f"PDF · trang tệp {page}" + (f" · ô {locator['cell_id']}" if "cell_id" in locator else "")
    return locator.get("xpath") or locator.get("selector") or locator.get("path") or str(locator)


@lru_cache(maxsize=2048)
def source_files(root, path, digest):
    found = (root / path).resolve()
    if not found.is_relative_to(root) or bench.sha(found) != digest:
        raise ValueError(f"Sai binding tệp nguồn {path}")
    return found


@lru_cache(maxsize=512)
def source_text(path):
    return path.read_bytes().decode("utf-8")


@lru_cache(maxsize=2048)
def material(record_id):
    with_data = active.state["consumer"]
    detail = with_data.read(record_id)
    allowed = []
    for item in detail["source_proofs"]:
        if item.get("package_locator"):
            allowed.append((item["original_locator"], item["package_locator"]))
    if detail["record_type"] == "table-retrieval.v1":
        record = detail["record"]
        import json
        proofs = record["source_proof"]
        owners = json.loads(proofs) if isinstance(proofs, str) else proofs
        for owner in owners:
            allowed.append(({**owner, "use": "table_owner"}, {
                **owner, "raw_ref": f"objects/{owner['raw_sha256']}",
                "text_ref": f"objects/{owner['text_sha256']}",
            }))
        for cell in record["cells"]:
            if not cell.get("source_slices"):
                continue
            owner = next(p for p in owners if p["extraction_id"] == cell["extraction_id"]
                         and p["raw_sha256"] == cell["source_pdf_sha256"])
            for sl in cell["source_slices"]:
                origin = {**owner, **sl, "use": "table_cell", "locator": {
                    **sl["locator"], "bbox": cell["bbox"], "cell_id": cell["cell_id"]}}
                allowed.append((origin, {**origin, "raw_ref": f"objects/{owner['raw_sha256']}",
                                         "text_ref": f"objects/{owner['text_sha256']}"}))
    return detail, allowed


def checked_proof(item):
    origin, binding = item
    root = active.state["consumer"].root.resolve()
    raw = source_files(root, binding["raw_ref"], origin["raw_sha256"])
    text = source_files(root, binding["text_ref"], origin["text_sha256"])
    start, end = binding["char_start"], binding["char_end"]
    normalized = source_text(text)
    if not 0 <= start < end <= len(normalized):
        raise ValueError("Offsets nằm ngoài extraction.")
    quote = normalized[start:end]
    if sha256(quote.encode()).hexdigest() != origin["quote_sha256"] or origin["locator"] != binding["locator"]:
        raise ValueError("Trích đoạn không khớp checksum nguồn.")
    return quote, raw


def link_for(record_id, law, item, i):
    origin, _ = item
    return {"use": origin["use"], "file": law,
            "locator": origin["locator"], "position": position(origin["locator"]),
            "href": f"/sources/{record_id}/{i}"}


@app.get("/api/records/{record_id}")
def read_record(record_id: str):
    ensure()
    if record_id not in active.mapping:
        raise HTTPException(404, "Bản ghi không thuộc corpus v9.")
    envelope = active.adapter.read_loaded(active.state, record_id)
    _, items = material(record_id)
    envelope["source_links"] = [link_for(record_id, active.mapping[record_id]["law_id"], item, i)
                                for i, item in enumerate(items)]
    return envelope


def resolve_proof(record_id, i):
    ensure()
    if record_id not in active.mapping:
        raise HTTPException(404, "Bản ghi không thuộc corpus v9.")
    _, items = material(record_id)
    if not 0 <= i < len(items):
        raise HTTPException(404, "Vị trí nguồn không tồn tại.")
    try:
        quote, raw = checked_proof(items[i])
    except (ValueError, OSError, KeyError) as error:
        raise HTTPException(409, str(error)) from error
    return items[i][0]["locator"], quote, raw


@app.get("/sources/{record_id}/{i}", response_class=HTMLResponse)
def source(record_id: str, i: int):
    locator, quote, _ = resolve_proof(record_id, i)
    citation = active.mapping[record_id]["citation_path"]
    page = locator.get("page_start", locator.get("page"))
    href = f"/sources/{record_id}/{i}/original" + (f"#page={page}" if page else "")
    return ('<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width, initial-scale=1"><title>Vị trí nguồn</title>'
            '<link rel="stylesheet" href="/assets/styles.css"><main class="source-page">'
            f'<h1>Vị trí nguồn</h1><p>{escape(citation)}</p><p>{escape(position(locator))}</p>'
            f'<a id="original" href="{escape(href)}">Mở tệp nguồn</a>'
            f'<blockquote id="quote">{escape(quote)}</blockquote></main></html>')


@app.get("/sources/{record_id}/{i}/original")
def original(record_id: str, i: int):
    locator, _, raw = resolve_proof(record_id, i)
    fmt = locator.get("format", "")
    mime = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "html": "text/plain; charset=utf-8"}.get(fmt, "application/octet-stream")
    stem = active.mapping[record_id]["law_id"].replace("/", "-")
    return FileResponse(raw, media_type=mime, filename=f"{stem}.{fmt or 'bin'}",
                        content_disposition_type="inline" if fmt == "pdf" else "attachment")


app.mount("/assets", StaticFiles(directory=HERE / "web"), name="assets")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8523, type=int)
    args = parser.parse_args()
    if args.port in {8515, 8517, 8518, 8519, 8520, 8522} or not 1024 <= args.port <= 65535:
        parser.error("Chọn cổng thử riêng trong khoảng 1024–65535.")
    with socket.socket() as sock:
        if sys.platform == "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", args.port))
        sock.listen()
        print(f"Demo v9: http://127.0.0.1:{args.port}/", flush=True)
        Thread(target=initialize, daemon=True, name="v9-load").start()
        uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=args.port)).run(sockets=[sock])
