"""Core v10-candidate.4 runtime: bundle pinning, BM25S, VectorRuntime, proof verification, and envelope."""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
from hashlib import sha256
from html import escape
import json
import logging
from pathlib import Path
from api_errors import public_detail
import sys
from time import perf_counter
from types import SimpleNamespace
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from answers import select_answer
from bundle_loader import (
    CONFIG,
    map_source_counts_to_laws,
    resolve_bundle_dir,
    sha256_file,
    verify_bundle_pins,
)
import ranking
from v10_envelope import build_v10_envelope, resolve_allowed_image
from v10_vectors import VectorRuntime

HERE = Path(__file__).resolve().parent
BUILD = CONFIG["demo_build"]
Mode = Literal["bm25", "dense", "hybrid", "hybrid_rerank"]
RecordType = Literal[
    "chunk.v1",
    "source-retrieval.v1",
    "table-retrieval.v1",
    "qcvn-sign-entry.v1",
    "annex-structured-rule.v1",
]
MODES = ("bm25", "dense", "hybrid", "hybrid_rerank")

active = None
vectors: VectorRuntime | None = None
catalog: dict | None = None
bundle_root: Path | None = None
carriers_map: dict[str, list[str]] = {}
failure: str | None = None


def _build_sanction_carriers(consumer, mapping: list[dict]) -> dict[str, list[str]]:
    """Build dynamic NĐ168 Điều 6/7 sanction/deduction carrier mapping for v10-candidate.4."""
    result: dict[str, list[str]] = {}
    for row in mapping:
        if row["law_id"] != "168/2024/NĐ-CP":
            continue
        cit = row["citation_path"]
        if " > Điều 6 > " not in cit and " > Điều 7 > " not in cit:
            continue
        article = cit.split(" > Khoản")[0]
        rec = consumer.frames[row["record_id"]]["record"]
        txt = rec.get("text_original") or rec.get("text_for_search") or ""
        if "trừ điểm giấy phép" in txt.lower() or "tước quyền sử dụng" in txt.lower() or " > Khoản 1 " in cit:
            result.setdefault(article, []).append(row["record_id"])
    return result


def initialize(load_models: bool = True, bundle_dir: Path | str | None = None):
    global active, vectors, catalog, bundle_root, carriers_map, failure
    try:
        start = perf_counter()
        resolved = resolve_bundle_dir(bundle_dir)
        bm25_dir = (resolved / "bm25").resolve()
        dataset_dir = (resolved / "dataset").resolve()
        from bundle_loader import load_bundle_adapter

        adapter, pinned = load_bundle_adapter(resolved)

        state = adapter.open_bm25(bm25_dir, dataset_dir)
        consumer = state["consumer"]
        mapping = state["mapping"]
        ids = [entry["record_id"] for entry in mapping]

        mapped_law_counts, src_to_law = map_source_counts_to_laws(
            consumer.manifest["source_counts"], mapping
        )
        type_counts = dict(sorted(Counter(entry["record_type"] for entry in mapping).items()))

        if (
            len(ids) != CONFIG["targets"]
            or len(set(ids)) != CONFIG["targets"]
            or set(ids) != set(consumer.targets)
            or ids != [r["record_id"] for r in state["projected"]]
            or mapped_law_counts != consumer.manifest.get("law_counts", mapped_law_counts)
            or type_counts != consumer.manifest.get("record_counts", type_counts)
            or consumer.manifest.get("snapshot_date") != CONFIG["snapshot"]
            or consumer.manifest.get("dataset_version") != CONFIG["dataset_version"]
            or state["manifest"].get("index_version") != CONFIG["index_version"]
        ):
            raise ValueError("Corpus, projection hoặc mapping BM25 không đúng binding v10-candidate.4.")

        sources = []
        for entry in CONFIG["sources"]:
            sid = entry["source_id"]
            lid = src_to_law[sid]
            sources.append({
                "source_id": sid,
                "law_id": lid,
                "title": entry["title"],
                "indexed": consumer.manifest["source_counts"][sid],
            })

        active = SimpleNamespace(
            adapter=adapter,
            state=state,
            mapping={entry["record_id"]: entry for entry in mapping},
        )
        bundle_root = resolved
        carriers_map = _build_sanction_carriers(consumer, mapping)
        material.cache_clear()
        source_files.cache_clear()
        source_text.cache_clear()

        vectors = VectorRuntime()
        catalog = {
            "dataset_version": consumer.manifest["dataset_version"],
            "index_version": state["manifest"]["index_version"],
            "targets": len(ids),
            "mapped_unique_ids": len(set(ids)),
            "snapshot": consumer.manifest["snapshot_date"],
            "experimental": True,
            "release_eligible": False,
            "applicability": consumer.manifest.get("applicability", "pending_review"),
            "origin": consumer.manifest.get("origin", "agent_review"),
            "sources": sources,
            "source_counts": dict(consumer.manifest["source_counts"]),
            "law_counts": mapped_law_counts,
            "record_counts": type_counts,
            "source_to_law": src_to_law,
            "filter_law_ids": sorted(mapped_law_counts),
            "filter_record_types": list(CONFIG["record_types"]),
            "record_type_labels": dict(CONFIG["record_type_labels"]),
            "pinned_sha256": pinned,
            "bm25_load_ms": (perf_counter() - start) * 1000.0,
        }
        failure = None
        if load_models:
            vectors.load(active, resolved)
        else:
            vectors.disable(("dense", "hybrid", "hybrid_rerank"), "Worker BM25 không nạp PyTorch.")
    except Exception:
        failure = public_detail("INDEX_UNAVAILABLE")["message"]
        logging.exception("v10 demo startup failed")


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Mode = "bm25"
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=10, ge=1, le=20)
    law_id: str | None = None
    record_type: RecordType | None = None
    reserve_dense: StrictBool = False
    evidence_rerank: StrictBool = False
    condition_revision: Literal[1, 2] | None = None
    guided: Literal[False] = False
    prefer_penalties: Literal[False] = False
    prefer_conditions: Literal[False] = False
    include_answer: bool = True


def ensure(mode: str = "bm25"):
    if failure or catalog is None:
        code = "INDEX_UNAVAILABLE" if mode == "bm25" else "MODE_UNAVAILABLE"
        raise HTTPException(503, public_detail(code))
    if mode == "bm25":
        return
    if vectors is None or vectors.statuses[mode]["phase"] != "ready":
        raise HTTPException(503, public_detail("MODE_UNAVAILABLE"))


def status():
    phase = "disabled" if failure else "loading"
    loading = {"phase": phase, "message": failure or "Đang kiểm dữ liệu và nạp mô hình v10."}
    modes = {"bm25": {"phase": "ready", "load_ms": catalog["bm25_load_ms"]} if catalog else loading}
    modes.update({
        mode: (
            vectors.statuses[mode]
            if vectors and vectors.statuses[mode]["phase"] != "loading"
            else loading
        )
        for mode in MODES[1:]
    })
    return {
        "demo_build": BUILD,
        **(catalog or {}),
        "modes": modes,
        "dense_binding": vectors.provenance if vectors else None,
        "experimental": True,
        "release_eligible": False,
        "applicability": "pending_review",
        "default_reserve_dense": False,
        "evidence_rerank_profile": ranking.PROFILE,
        "default_evidence_rerank": False,
    }


def reserve_dense(ordered, *, depth=10, dense_depth=4):
    original = ordered[:depth]
    original_ids = {row["record_id"] for row in original}
    dense_top = sorted(ordered, key=lambda row: row["dense_rank"])[:dense_depth]
    extras = [row for row in dense_top if row["record_id"] not in original_ids]
    retained = len(original) - len(extras)
    final = original[:retained] + extras

    def trace(rows):
        return [{key: row[key] for key in ("record_id", "rrf_rank", "dense_rank")} for row in rows]

    return final, {
        "original": trace(original),
        "dense_top4": trace(dense_top),
        "added": trace(extras),
        "dropped": trace(original[retained:]),
        "input": trace(final),
    }


def rank_with_reserved_dense(query: str, top_k: int, law: str | None, record_type: str | None = None):
    state = active.state
    with vectors.compute_lock:
        size = len(state["mapping"])
        all_hits = vectors.hf.search_hybrid_rrf(
            active.adapter, state, vectors.dense, vectors.encoder, query,
            top_k=top_k, rrf_pool_k=size, rrf_k=CONFIG["models"]["rrf_k"],
        )["rrf_top_pool"]
        scoped = [
            row for row in all_hits
            if (not law or row["law_id"] == law) and (not record_type or row["record_type"] == record_type)
        ]
        candidates, trace = reserve_dense(scoped)
        ranked = (
            vectors.hf.rerank_rrf_candidates(state, vectors.reranker, query, candidates, top_k=len(candidates))["results"]
            if candidates
            else []
        )
        if {h["record_id"] for h in ranked} != {h["record_id"] for h in candidates} or len(ranked) != len(candidates):
            raise ValueError("Reranker không trả về đúng pool đã gửi.")
        candidate_ids = {row["record_id"] for row in candidates}
        tail = [row for row in scoped if row["record_id"] not in candidate_ids]
        return [dict(hit, rank=i) for i, hit in enumerate((ranked + tail)[:top_k], 1)], trace


def bm25_search(query: str, top_k: int, law_id: str | None = None, record_type: str | None = None) -> list[dict]:
    state = active.state
    if not law_id and not record_type:
        return active.adapter.search_loaded(state, query, top_k=top_k)["results"]
    raw = active.adapter.search_loaded(state, query, top_k=len(state["mapping"]))["results"]
    filtered = [
        hit for hit in raw
        if (not law_id or hit["law_id"] == law_id) and (not record_type or hit["record_type"] == record_type)
    ]
    return [dict(hit, rank=i) for i, hit in enumerate(filtered[:top_k], 1)]


def search(payload: Request):
    ensure(payload.mode)
    query = payload.query.strip()
    if not query:
        raise HTTPException(422, "Thiếu câu hỏi.")
    if payload.law_id and payload.law_id not in catalog["filter_law_ids"]:
        raise HTTPException(422, "Văn bản không nằm trong corpus v10.")
    if payload.record_type and payload.record_type not in catalog["filter_record_types"]:
        raise HTTPException(422, "Loại bản ghi không nằm trong corpus v10.")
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
            ranked = bm25_search(query, payload.top_k, payload.law_id, payload.record_type)
        elif payload.evidence_rerank:
            ranked, trace = ranking.execute(
                vectors, active.state, query, payload.top_k,
                payload.law_id, material, checked_proof, condition_revision,
                record_type=payload.record_type,
            )
        elif payload.reserve_dense:
            ranked, trace = rank_with_reserved_dense(query, payload.top_k, payload.law_id, payload.record_type)
        else:
            ranked, trace = vectors.search(payload.mode, query, payload.top_k, payload.law_id, payload.record_type)
    except HTTPException:
        raise
    except Exception as error:
        logging.exception("v10 query failed")
        code = "INDEX_UNAVAILABLE" if payload.mode == "bm25" else "MODE_UNAVAILABLE"
        raise HTTPException(503, public_detail(code)) from error
    retrieval_ms = (perf_counter() - start) * 1000.0
    answer = select_answer(query, ranked, material, checked_proof, link_for) if payload.include_answer else None
    return {
        "mode": payload.mode,
        "executed_mode": payload.mode,
        "query": query,
        "law_id": payload.law_id,
        "record_type": payload.record_type,
        "top_k": payload.top_k,
        "reserve_dense": payload.reserve_dense,
        "evidence_rerank": payload.evidence_rerank,
        "executed_profile": (
            trace["profile"] if payload.evidence_rerank else ("reserve-dense-top4" if payload.reserve_dense else
            ("semantic-v5-rrf60-dense4" if payload.mode.startswith("hybrid") else "original"))
        ),
        "dataset_version": catalog["dataset_version"],
        "index_version": catalog["index_version"],
        "snapshot": catalog["snapshot"],
        "state": "results" if ranked else "no_hits",
        "results": ranked,
        "rerank_trace": trace,
        "answer": answer,
        "answer_status": answer["status"] if answer else None,
        "search_ms": retrieval_ms,
        "server_ms": (perf_counter() - start) * 1000.0,
        "experimental": True,
        "legal_verified": False,
        "release_eligible": False,
    }


def position(locator: dict) -> str:
    page = locator.get("page_start", locator.get("page"))
    if page:
        return f"PDF · trang tệp {page}" + (f" · ô {locator['cell_id']}" if "cell_id" in locator else "")
    return locator.get("xpath") or locator.get("selector") or locator.get("path") or str(locator)


@lru_cache(maxsize=2048)
def source_files(root: Path, path: str, digest: str) -> Path:
    found = (root / path).resolve()
    if not found.is_relative_to(root) or sha256_file(found) != digest:
        raise ValueError(f"Sai binding tệp nguồn {path}")
    return found


@lru_cache(maxsize=512)
def source_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


@lru_cache(maxsize=2048)
def material(record_id: str):
    consumer = active.state["consumer"]
    detail = consumer.read(record_id)
    allowed = []
    for item in detail.get("source_proofs", []):
        if item.get("package_locator"):
            allowed.append((item["original_locator"], item["package_locator"]))
    if detail["record_type"] == "table-retrieval.v1":
        record = detail["record"]
        proofs = record.get("source_proof")
        if proofs:
            owners = json.loads(proofs) if isinstance(proofs, str) else proofs
            for owner in owners:
                allowed.append((
                    {**owner, "use": "table_owner"},
                    {
                        **owner,
                        "raw_ref": f"objects/{owner['raw_sha256']}",
                        "text_ref": f"objects/{owner['text_sha256']}",
                    },
                ))
            for cell in record.get("cells", []):
                if not cell.get("source_slices"):
                    continue
                owner = next(
                    (
                        p for p in owners
                        if p["extraction_id"] == cell["extraction_id"] and p["raw_sha256"] == cell["source_pdf_sha256"]
                    ),
                    None,
                )
                if not owner:
                    continue
                for sl in cell["source_slices"]:
                    origin = {
                        **owner,
                        **sl,
                        "use": "table_cell",
                        "locator": {**sl["locator"], "bbox": cell["bbox"], "cell_id": cell["cell_id"]},
                    }
                    allowed.append((
                        origin,
                        {
                            **origin,
                            "raw_ref": f"objects/{owner['raw_sha256']}",
                            "text_ref": f"objects/{owner['text_sha256']}",
                        },
                    ))
    if detail["record_type"] == "table-retrieval.v1" and allowed:
        from table_notes import exact_notes
        allowed.extend(exact_notes(record, allowed, active.state["consumer"].root))
    return detail, allowed


def checked_proof(item):
    origin, binding = item
    root = active.state["consumer"].root.resolve()
    raw_ref = binding.get("raw_ref") or binding.get("package_raw_ref")
    txt_ref = binding.get("text_ref") or binding.get("package_text_ref")
    raw = source_files(root, raw_ref, origin["raw_sha256"]) if raw_ref and origin.get("raw_sha256") else None
    text = source_files(root, txt_ref, origin["text_sha256"])
    start, end = binding["char_start"], binding["char_end"]
    normalized = source_text(text)
    if not 0 <= start < end <= len(normalized):
        raise ValueError("Offsets nằm ngoài extraction.")
    quote = normalized[start:end]
    if origin.get("quote_sha256") and sha256(quote.encode("utf-8")).hexdigest() != origin["quote_sha256"]:
        raise ValueError("Trích đoạn không khớp checksum nguồn.")
    if origin.get("locator") != binding.get("locator"):
        raise ValueError("Locator không khớp binding nguồn.")
    return quote, raw


def link_for(record_id: str, law: str, item, i: int) -> dict:
    origin, _ = item
    loc = origin.get("locator", {})
    return {
        "use": origin.get("use", "target"),
        "file": law,
        "locator": loc,
        "position": position(loc),
        "href": f"/sources/{record_id}/{i}",
    }


def read_record(record_id: str) -> dict:
    ensure("bm25")
    if record_id not in active.mapping:
        raise HTTPException(404, "Bản ghi không thuộc corpus v10.")
    detail, items = material(record_id)
    law_id = active.mapping[record_id]["law_id"]
    source_links = [link_for(record_id, law_id, item, i) for i, item in enumerate(items)]
    return build_v10_envelope(detail, active.mapping[record_id], source_links)


def resolve_proof(record_id: str, i: int):
    ensure("bm25")
    if record_id not in active.mapping:
        raise HTTPException(404, "Bản ghi không thuộc corpus v10.")
    _, items = material(record_id)
    if not 0 <= i < len(items):
        raise HTTPException(404, "Vị trí nguồn không tồn tại.")
    try:
        quote, raw = checked_proof(items[i])
    except (ValueError, OSError, KeyError) as error:
        logging.exception("Source proof could not be verified")
        raise HTTPException(409, public_detail("SOURCE_PROOF_INVALID")) from error
    return items[i][0]["locator"], quote, raw


def source_html(record_id: str, i: int) -> str:
    locator, quote, _ = resolve_proof(record_id, i)
    citation = active.mapping[record_id]["citation_path"]
    page = locator.get("page_start", locator.get("page"))
    href = f"/sources/{record_id}/{i}/original" + (f"#page={page}" if page else "")
    return (
        '<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width, initial-scale=1"><title>Vị trí nguồn</title>'
        '<link rel="stylesheet" href="/assets/styles.css"><main class="source-page">'
        f"<h1>Vị trí nguồn</h1><p>{escape(citation)}</p><p>{escape(position(locator))}</p>"
        f'<a id="original" href="{escape(href)}">Mở tệp nguồn</a>'
        f'<blockquote id="quote">{escape(quote)}</blockquote></main></html>'
    )


def resolve_image(record_id: str, image_name: str) -> dict:
    ensure("bm25")
    if record_id not in active.mapping:
        raise HTTPException(404, "Bản ghi không thuộc corpus v10.")
    detail = active.state["consumer"].read(record_id)
    content, meta = resolve_allowed_image(active.state["consumer"].root, detail, record_id, image_name)
    return {"content": content, "image_sha256": meta["image_sha256"]}
