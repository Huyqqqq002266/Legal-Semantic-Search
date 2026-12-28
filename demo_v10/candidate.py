"""Grounded answer assembly and enrichment for v10-candidate.5."""
from contextvars import ContextVar
from html import escape
from threading import Lock
from time import perf_counter
from typing import Literal

from fastapi import HTTPException

from answers import fold
from compose import complete, expand, sanction_action_phrases
import demo
from evidence import read

stage_times = ContextVar("stage_times", default=None)
vector_memo = ContextVar("vector_memo", default=None)
instrument_lock = Lock()


def instrument():
    if demo.vectors is None or demo.vectors.hf is None:
        return
    hf = demo.vectors.hf
    with instrument_lock:
        if getattr(hf, "_instrumented", False):
            return
        for name, label in [
            ("encode_query_dense", "encode_ms"),
            ("search_hybrid_rrf", "candidate_total_ms"),
            ("rerank_rrf_candidates", "rerank_ms"),
        ]:
            original = getattr(hf, name)

            def wrapper(*args, _fn=original, _label=label, **kwargs):
                memo = vector_memo.get()
                key = (
                    (id(args[0].get("model")), args[1], kwargs.get("max_length", 512))
                    if _label == "encode_ms" and memo is not None
                    else None
                )
                if key is not None and key in memo:
                    return memo[key].copy()
                start = perf_counter()
                try:
                    value = _fn(*args, **kwargs)
                    if key is not None:
                        memo[key] = value.copy()
                    return value
                finally:
                    times = stage_times.get()
                    if times is not None:
                        times[_label] = times.get(_label, 0) + 1000 * (perf_counter() - start)

            setattr(hf, name, wrapper)
        hf._instrumented = True


class Search(demo.Request):
    answer_profile: Literal["legacy", "grounded"] = "grounded"
    facet_retrieval: bool | None = None
    answer_enrichment: bool = True


def _attach_hit_metadata(hits: list[dict]) -> list[dict]:
    """Ensure hits carry record_type, linked_images, and temporal_split_note flags for UI cards."""
    if not demo.active:
        return hits
    consumer = demo.active.state["consumer"]
    enriched = []
    for hit in hits:
        rid = hit["record_id"]
        frame = consumer.frames.get(rid)
        if frame:
            imgs = [
                {
                    "figure_code": img.get("figure_code"),
                    "caption": img.get("caption"),
                    "gazette_part": img.get("gazette_part"),
                    "pdf_page": img.get("pdf_page"),
                    "image_sha256": img.get("image_sha256"),
                    "image_name": img.get("package_image_relpath", "").split("/")[-1],
                    "image_url": f"/api/images/{rid}/{img.get('package_image_relpath', '').split('/')[-1]}",
                }
                for img in frame.get("linked_images", [])
                if img.get("package_image_relpath")
            ]
            enriched.append({
                **hit,
                "snapshot_warning_flag": frame.get("snapshot_warning_flag", ""),
                "snapshot_warning_note": frame.get("snapshot_warning_note", ""),
                "has_temporal_split": bool(frame.get("temporal_split_note")),
                "linked_images": imgs,
            })
        else:
            enriched.append(hit)
    return enriched


def search(payload: Search):
    start = perf_counter()
    demo.ensure(payload.mode)
    if payload.mode != "bm25":
        instrument()
    times: dict[str, float] = {}
    stage_times.set(times)
    vector_memo.set({})
    extended = payload.evidence_rerank if payload.facet_retrieval is None else payload.facet_retrieval
    if extended and not payload.evidence_rerank:
        raise HTTPException(422, "Tra bổ sung chỉ áp dụng với cấu hình thử của Reranker.")
    query = payload.query.strip()
    import os
    from v10_vectors import card_pool_trace_var
    card_pool_trace_var.set(None)
    base = demo.search(
        demo.Request(
            **payload.model_dump(exclude={"answer_profile", "facet_retrieval", "include_answer", "answer_enrichment"}),
            include_answer=payload.include_answer and payload.answer_profile == "legacy",
        )
    )
    active_card_trace = base["rerank_trace"] or card_pool_trace_var.get()
    card_pool_depth = int(os.environ.get("VTLS_CARD_POOL_DEPTH", "60"))
    hits = base["results"]
    extra = (
        expand(
            query, hits, base["rerank_trace"], demo.active.mapping, demo.carriers_map,
            law=payload.law_id, record_type=payload.record_type,
        )
        if extended and base["rerank_trace"]
        else []
    )
    enrichment_calls = []
    if payload.answer_enrichment and payload.include_answer and payload.answer_profile == "grounded":
        from enrichment import collect

        added, enrichment_calls = collect(
            query, hits, payload.mode, payload.law_id, demo.active, demo.vectors,
            active_card_trace, demo.carriers_map, record_type=payload.record_type,
            card_pool_depth=card_pool_depth,
        )
        seen = {h["record_id"] for h in extra}
        extra.extend(h for h in added if h["record_id"] not in seen)
    if payload.include_answer and payload.answer_profile == "grounded":
        def timed_read(rid):
            started = perf_counter()
            try:
                return read(rid)
            finally:
                times["source_read_ms"] = times.get("source_read_ms", 0) + 1000 * (perf_counter() - started)

        from coverage_parts import resolve, finalize
        if payload.answer_enrichment:
            resolve(query, hits, extra, demo.active, payload, timed_read, enrichment_calls)
        assembled = perf_counter()
        answer = complete(query, hits, extra, timed_read)
        phrases = sanction_action_phrases(fold(query))
        if (not answer["excerpts"] and answer["status"] == "related" and phrases
                and payload.answer_enrichment and payload.law_id in (None, "168/2024/NĐ-CP")
                and payload.record_type in (None, "chunk.v1")):
            # Retrieve the expressed actions without question framing. These
            # records are evidence-only and cannot change requested-mode ranks.
            action_query = " ".join(phrases)
            seen = {h["record_id"] for h in hits + extra}
            rows = demo.active.adapter.search_loaded(
                demo.active.state, action_query, top_k=len(demo.active.mapping),
            )["results"]
            added = [
                dict(row, rank=None, channel="sanction_action_bm25", retrieval_query=action_query)
                for row in rows if row["record_id"] not in seen and row["law_id"] == "168/2024/NĐ-CP"
                and row["record_type"] == "chunk.v1"
            ][:6]
            if added:
                extra.extend(added)
                enrichment_calls.append(dict(channel="sanction_action_bm25", query=action_query, top_k=6))
                answer = complete(query, hits, extra, timed_read)
        from scope_notes import supplement, guard_actions
        supplement(query, answer, hits, extra, demo.active, payload, timed_read, enrichment_calls)
        guard_actions(query, answer)
        answer = finalize(query,answer,hits,extra,timed_read)
        times["assembly_total_ms"] = 1000 * (perf_counter() - assembled)
        base.update(answer=answer, answer_status=answer["status"])
    times["candidate_without_encode_ms"] = max(0, times.get("candidate_total_ms", 0) - times.get("encode_ms", 0))
    times["assembly_without_source_ms"] = max(0, times.get("assembly_total_ms", 0) - times.get("source_read_ms", 0))
    return {
        **base,
        "results": _attach_hit_metadata(hits),
        "demo_build": demo.BUILD,
        "requested_mode": payload.mode,
        "answer_profile": payload.answer_profile,
        "evidence_pool": _attach_hit_metadata(extra),
        "facet_retrieval": extended,
        "answer_enrichment": payload.answer_enrichment,
        "enrichment_calls": enrichment_calls,
        "server_ms": 1000 * (perf_counter() - start),
        "timings": times,
    }


def source(record_id: str, i: int) -> str:
    response = demo.source_html(record_id, i)
    path = demo.active.mapping[record_id]["citation_path"]
    for unit in read(record_id):
        if any(x["href"] == f"/sources/{record_id}/{i}" for x in unit["body"]):
            return response.replace(f"<p>{escape(path)}</p>", f"<p>{escape(unit['path'])}</p>", 1)
    return response
