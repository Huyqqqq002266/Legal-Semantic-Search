#!/usr/bin/env python3
"""Create a read-only Long evaluation pack from a sealed 2,374-record baseline.

This script analyzes stored artifacts only. It does not start the demo, run a
retriever, infer labels, or modify the input ZIP. Use a new empty --out folder
for every replay; existing outputs are never overwritten.
"""

from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import hashlib
import io
import json
import math
import re
import shutil
import statistics
import sys
import zipfile
from pathlib import Path
from typing import Any


DEFAULT_BASELINE = Path(r"C:\Users\ADMIN\Downloads\baseline-8529-20261215-195848+0700.zip")
DEFAULT_SHA = Path(r"C:\Users\ADMIN\Downloads\baseline-8529-20261215-195848+0700.zip.sha256")
EXPECTED_DATASET = "vtls-project2-structured.v9-candidate.1"
EXPECTED_TARGETS = 2374
EXPECTED_SNAPSHOT = "2025-01-01"


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def percentile_nearest_rank(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)]


def percentile_median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def read_json(raw: bytes) -> Any:
    return json.loads(raw.decode("utf-8-sig"))


def csv_rows(raw: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def fmt(value: float | int | None, digits: int = 4) -> str:
    if value is None:
        return "null"
    if isinstance(value, int):
        return str(value)
    return f"{value:.{digits}f}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-zip", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--sha256-file", type=Path, default=DEFAULT_SHA)
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()

    baseline_zip = args.baseline_zip.expanduser().resolve()
    sha_file = args.sha256_file.expanduser().resolve()
    out = args.out.expanduser().resolve()
    if not baseline_zip.is_file() or not sha_file.is_file():
        raise FileNotFoundError("Baseline ZIP or its SHA-256 sidecar is missing")
    out.mkdir(parents=True, exist_ok=True)
    existing = {p.name for p in out.iterdir()}
    allowed = {Path(__file__).name} if out == Path(__file__).resolve().parent else set()
    if existing - allowed:
        raise FileExistsError(f"Output is not empty; choose a new run directory: {out}")

    actual_zip_sha = sha256_file(baseline_zip)
    sidecar_text = sha_file.read_text(encoding="utf-8-sig", errors="replace")
    sidecar_hashes = re.findall(r"(?i)\b[0-9a-f]{64}\b", sidecar_text)
    if len(sidecar_hashes) != 1 or sidecar_hashes[0].lower() != actual_zip_sha:
        raise ValueError("Baseline ZIP SHA-256 does not match the supplied sidecar")

    source_dir = out / "source"
    raw_dir = out / "raw"
    source_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(baseline_zip, "r") as outer:
        bad_member = outer.testzip()
        if bad_member is not None:
            raise ValueError(f"ZIP CRC error in {bad_member}")
        names = set(outer.namelist())
        required = {
            "BASELINE.json",
            "evaluation/dev54/dev-queries.csv",
            "evaluation/source-review-v2/qrels-agent-reference.json",
            "evaluation/source-review-v2/manifest.json",
            "evaluation/source-review-v2/disputes.csv",
            "evaluation/source-review-v2/qrels-projection-erratum.json",
            "evidence/baseline/live-runs.jsonl",
            "evidence/baseline/REPORT.md",
            "artifacts/vtls-project2-structured-retrieval-001.zip",
        }
        missing = required - names
        if missing:
            raise ValueError(f"Baseline is missing required members: {sorted(missing)}")

        baseline_raw = outer.read("BASELINE.json")
        baseline = read_json(baseline_raw)
        dev_raw = outer.read("evaluation/dev54/dev-queries.csv")
        qrels_raw = outer.read("evaluation/source-review-v2/qrels-agent-reference.json")
        review_manifest_raw = outer.read("evaluation/source-review-v2/manifest.json")
        disputes_raw = outer.read("evaluation/source-review-v2/disputes.csv")
        erratum_raw = outer.read("evaluation/source-review-v2/qrels-projection-erratum.json")
        live_raw = outer.read("evidence/baseline/live-runs.jsonl")
        baseline_report_raw = outer.read("evidence/baseline/REPORT.md")
        retrieval_zip_raw = outer.read("artifacts/vtls-project2-structured-retrieval-001.zip")

    inner_zip_sha = sha256_bytes(retrieval_zip_raw)
    expected_inner = next(
        (item.get("sha256") for item in baseline.get("packages", []) if item.get("kind") == "retrieval"),
        None,
    )
    if not expected_inner or expected_inner != inner_zip_sha:
        raise ValueError("Nested retrieval ZIP SHA-256 does not match BASELINE.json")

    with zipfile.ZipFile(io.BytesIO(retrieval_zip_raw), "r") as inner:
        inner_bad = inner.testzip()
        if inner_bad is not None:
            raise ValueError(f"Nested retrieval ZIP CRC error in {inner_bad}")
        mapping_raw = inner.read("bm25/document_mapping.jsonl")
        bm25_manifest_raw = inner.read("bm25/index_manifest.json")

    baseline_dataset = baseline.get("dataset", {})
    if baseline_dataset.get("dataset_version") != EXPECTED_DATASET:
        raise ValueError("Dataset version differs from the user-confirmed target")
    if baseline_dataset.get("targets") != EXPECTED_TARGETS:
        raise ValueError("Dataset target count differs from the user-confirmed target")
    if baseline_dataset.get("snapshot_date") != EXPECTED_SNAPSHOT:
        raise ValueError("Snapshot date differs from the locked product snapshot")

    dev_queries = csv_rows(dev_raw)
    if len(dev_queries) != 54 or any(row.get("split") != "dev" for row in dev_queries):
        raise ValueError("Expected exactly 54 Dev queries")
    qrels = read_json(qrels_raw)
    review_manifest = read_json(review_manifest_raw)
    mapping = [json.loads(line) for line in mapping_raw.splitlines() if line.strip()]
    mapping_by_id = {row["record_id"]: row for row in mapping}
    if len(mapping_by_id) != len(mapping) or len(mapping) != EXPECTED_TARGETS:
        raise ValueError("Final retrieval mapping has duplicates or wrong target count")

    qrels_by_query: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)
    qrel_pairs_seen: set[tuple[str, str]] = set()
    qrel_id_missing = 0
    qrel_payload_mismatch = 0
    qrel_ids_seen: set[str] = set()
    for row in qrels:
        pair = (row["query_id"], row["record_id"])
        if pair in qrel_pairs_seen:
            raise ValueError(f"Duplicate qrel pair: {pair}")
        qrel_pairs_seen.add(pair)
        qrels_by_query[row["query_id"]][row["record_id"]] = row
        qrel_ids_seen.add(row["record_id"])
        current = mapping_by_id.get(row["record_id"])
        if current is None:
            qrel_id_missing += 1
        elif current.get("payload_sha256") != row.get("payload_sha256"):
            qrel_payload_mismatch += 1
    if qrel_id_missing or qrel_payload_mismatch:
        raise ValueError("Qrel record binding does not match the final retrieval mapping")

    run_lines = [line for line in live_raw.splitlines() if line.strip()]
    all_runs = [json.loads(line) for line in run_lines]
    expected_qids = [row["query_id"] for row in dev_queries]
    dev_by_id = {row["query_id"]: row for row in dev_queries}
    measurement_runs = [row for row in all_runs if row.get("phase") == "measurement"]
    hybrid_dev = [row for row in measurement_runs if row.get("case") == "dev54"]
    if [row.get("query_id") for row in hybrid_dev] != expected_qids:
        raise ValueError("Stored Hybrid measurement rows do not match Dev54 IDs/order")

    for run in hybrid_dev:
        request = run.get("request", {})
        response = run.get("response", {})
        if request.get("query") != dev_by_id[run["query_id"]].get("query"):
            raise ValueError(f"Query text mismatch for {run['query_id']}")
        if request.get("mode") != "hybrid" or response.get("executed_mode") != "hybrid":
            raise ValueError(f"Hybrid mode mismatch for {run['query_id']}")
        if request.get("top_k") != 10 or response.get("top_k") != 10:
            raise ValueError(f"Top-10 mismatch for {run['query_id']}")
        if response.get("dataset_version") != EXPECTED_DATASET:
            raise ValueError(f"Dataset version mismatch for {run['query_id']}")
        results = response.get("results", [])
        if len(results) != 10:
            raise ValueError(f"Expected ten results for {run['query_id']}")
        ids = [item.get("record_id") for item in results]
        ranks = [item.get("rank") for item in results]
        if len(set(ids)) != 10 or ranks != list(range(1, 11)):
            raise ValueError(f"Invalid ranks or duplicate result IDs for {run['query_id']}")
        if any(record_id not in mapping_by_id for record_id in ids):
            raise ValueError(f"Result ID is not in the locked mapping for {run['query_id']}")

    # Copy exact source bytes needed to review and replay this analysis.
    source_files = {
        "BASELINE.json": baseline_raw,
        "dev-queries.csv": dev_raw,
        "qrels-agent-reference.json": qrels_raw,
        "source-review-manifest.json": review_manifest_raw,
        "disputes.csv": disputes_raw,
        "qrels-projection-erratum.json": erratum_raw,
        "document_mapping.jsonl": mapping_raw,
        "bm25-index-manifest.json": bm25_manifest_raw,
        "baseline-report.md": baseline_report_raw,
    }
    for name, value in source_files.items():
        (source_dir / name).write_bytes(value)
    selected_raw_lines = [line for line in run_lines if json.loads(line).get("case") == "dev54"]
    (raw_dir / "hybrid-dev54-live-runs.jsonl").write_bytes(b"\n".join(selected_raw_lines) + b"\n")

    # Source/provenance binding audit for every proposal, kept explicitly proposed.
    qrel_audit_rows: list[dict[str, Any]] = []
    for row in qrels:
        qrel_audit_rows.append(
            {
                "query_id": row.get("query_id"),
                "record_id": row.get("record_id"),
                "record_type": row.get("record_type"),
                "relevance": row.get("relevance"),
                "relation": row.get("relation"),
                "completeness": row.get("completeness"),
                "payload_sha256": row.get("payload_sha256"),
                "final_index_payload_match": True,
                "origin": row.get("origin"),
                "review_status": row.get("review_status"),
                "reviewer_ref": row.get("reviewer_ref"),
                "evidence_count": len(row.get("evidence", [])),
                "component_count": len(row.get("components", [])),
            }
        )
    write_csv(
        out / "qrels-proposed-audit.csv",
        [
            "query_id",
            "record_id",
            "record_type",
            "relevance",
            "relation",
            "completeness",
            "payload_sha256",
            "final_index_payload_match",
            "origin",
            "review_status",
            "reviewer_ref",
            "evidence_count",
            "component_count",
        ],
        qrel_audit_rows,
    )

    qrel_dev = {qid: qrels_by_query.get(qid, {}) for qid in expected_qids}
    qrel_bearing = [qid for qid in expected_qids if qrel_dev[qid]]
    no_qrel = [qid for qid in expected_qids if not qrel_dev[qid]]
    relation_counts = collections.Counter(row.get("relation") for row in qrels)
    relevance_counts = collections.Counter(str(row.get("relevance")) for row in qrels)
    completeness_counts = collections.Counter(row.get("completeness") for row in qrels)
    origin_counts = collections.Counter(row.get("origin") for row in qrels)
    review_status_counts = collections.Counter(row.get("review_status") for row in qrels)
    explicit_zero_count = sum(1 for row in qrels if row.get("relevance") == 0)

    per_query: list[dict[str, Any]] = []
    metric_rows: list[dict[str, float]] = []
    top10_unreferenced_count = 0
    source_qrel_coverage: collections.Counter[str] = collections.Counter()
    source_dev_total: collections.Counter[str] = collections.Counter()
    for query in dev_queries:
        qid = query["query_id"]
        run = next(row for row in hybrid_dev if row["query_id"] == qid)
        request = run["request"]
        response = run["response"]
        results = response["results"]
        labels = qrel_dev[qid]
        positive = {rid: int(row["relevance"]) for rid, row in labels.items() if int(row["relevance"]) >= 1}
        source_id = query.get("primary_source_id", "")
        source_dev_total[source_id] += 1
        if labels:
            source_qrel_coverage[source_id] += 1
        retrieved_ids = [item["record_id"] for item in results]
        top5_hits = [rid for rid in retrieved_ids[:5] if rid in positive]
        top10_hits = [rid for rid in retrieved_ids[:10] if rid in positive]
        first_rank = next((idx + 1 for idx, rid in enumerate(retrieved_ids[:10]) if rid in positive), None)
        recall5 = len(top5_hits) / len(positive) if positive else None
        recall10 = len(top10_hits) / len(positive) if positive else None
        mrr10 = 1.0 / first_rank if first_rank else (0.0 if positive else None)
        observed_dcg = sum(
            (2 ** positive[rid] - 1) / math.log2(idx + 2)
            for idx, rid in enumerate(retrieved_ids[:10])
            if rid in positive
        )
        ideal_relevances = sorted(positive.values(), reverse=True)[:10]
        idcg = sum((2 ** rel - 1) / math.log2(idx + 2) for idx, rel in enumerate(ideal_relevances))
        observed_ndcg = observed_dcg / idcg if idcg else None
        top10_not_in_reference = [rid for rid in retrieved_ids[:10] if rid not in labels]
        top10_unreferenced_count += len(top10_not_in_reference)
        if positive:
            metric_rows.append(
                {
                    "recall_at5": float(recall5),
                    "recall_at10": float(recall10),
                    "mrr_at10": float(mrr10),
                    "observed_ndcg_at10": float(observed_ndcg),
                }
            )
        top = results[0]
        timing = response.get("timings") or {}
        hit_details = [
            {
                "rank": idx + 1,
                "record_id": item["record_id"],
                "relevance": positive[item["record_id"]],
                "relation": labels[item["record_id"]].get("relation"),
            }
            for idx, item in enumerate(results)
            if item["record_id"] in positive
        ]
        per_query.append(
            {
                "query_id": qid,
                "intent_group_id": query.get("intent_group_id"),
                "source_id": source_id,
                "law_id": query.get("primary_law_id"),
                "topic": query.get("topic"),
                "query_type": query.get("query_type"),
                "query": query.get("query"),
                "review_status_from_input": query.get("review_status"),
                "qrel_proposal_count": len(labels),
                "known_positive_count": len(positive),
                "top10_not_in_qrel_count": len(top10_not_in_reference),
                "known_positive_hits_top5": len(top5_hits),
                "known_positive_hits_top10": len(top10_hits),
                "first_known_positive_rank": first_rank,
                "proposed_pool_recall_at5": recall5,
                "proposed_pool_recall_at10": recall10,
                "proposed_pool_mrr_at10": mrr10,
                "proposed_pool_observed_ndcg_at10": observed_ndcg,
                "qrel_hits": json.dumps(hit_details, ensure_ascii=False, separators=(",", ":")),
                "top10_record_ids": json.dumps(retrieved_ids, ensure_ascii=False, separators=(",", ":")),
                "top1_law_id": top.get("law_id"),
                "top1_citation_path": top.get("citation_path"),
                "top1_record_id": top.get("record_id"),
                "http_status": run.get("http_status"),
                "http_ms": run.get("http_ms"),
                "server_ms": response.get("server_ms"),
                "search_ms": response.get("search_ms"),
                "encode_ms": timing.get("encode_ms"),
                "answer_status": response.get("answer_status"),
                "requested_mode": request.get("mode"),
                "executed_mode": response.get("executed_mode"),
                "top_k": request.get("top_k"),
                "guided": request.get("guided"),
                "prefer_penalties": request.get("prefer_penalties"),
                "prefer_conditions": request.get("prefer_conditions"),
                "evidence_rerank": request.get("evidence_rerank"),
                "answer_enrichment": request.get("answer_enrichment"),
            }
        )
    per_query_fields = list(per_query[0])
    write_csv(out / "hybrid-dev54-per-query.csv", per_query_fields, per_query)

    if len(metric_rows) != len(qrel_bearing):
        raise ValueError("Unexpected query eligibility mismatch in proposed-pool diagnostic")
    pool_metrics = {
        key: (sum(row[key] for row in metric_rows) / len(metric_rows) if metric_rows else None)
        for key in ("recall_at5", "recall_at10", "mrr_at10", "observed_ndcg_at10")
    }

    phase_counts: collections.Counter[str] = collections.Counter(row.get("phase") for row in all_runs)
    mode_phase_counts: dict[tuple[str, str], int] = collections.Counter(
        (row.get("request", {}).get("mode", ""), row.get("phase", "")) for row in all_runs
    )
    modes = ["bm25", "dense", "hybrid", "hybrid_rerank"]
    mode_rows = []
    for mode in modes:
        mode_rows.append(
            {
                "mode": mode,
                "warmup_rows": mode_phase_counts[(mode, "warmup")],
                "smoke_rows": mode_phase_counts[(mode, "smoke")],
                "dev54_measurement_rows": sum(
                    1
                    for row in all_runs
                    if row.get("phase") == "measurement"
                    and row.get("case") == "dev54"
                    and row.get("request", {}).get("mode") == mode
                ),
                "all_measurement_rows": mode_phase_counts[(mode, "measurement")],
                "stored_requested_mode_matches_executed": all(
                    row.get("request", {}).get("mode") == row.get("response", {}).get("executed_mode")
                    for row in all_runs
                    if row.get("request", {}).get("mode") == mode
                ),
            }
        )
    write_csv(
        out / "mode-coverage.csv",
        ["mode", "warmup_rows", "smoke_rows", "dev54_measurement_rows", "all_measurement_rows", "stored_requested_mode_matches_executed"],
        mode_rows,
    )

    http_values = [float(row["http_ms"]) for row in hybrid_dev]
    search_values = [float(row["response"]["search_ms"]) for row in hybrid_dev]
    server_values = [float(row["response"]["server_ms"]) for row in hybrid_dev]
    encode_values = [float(row["response"]["timings"]["encode_ms"]) for row in hybrid_dev]
    status_counts = collections.Counter(row["response"].get("answer_status") for row in hybrid_dev)
    http_counts = collections.Counter(str(row.get("http_status")) for row in hybrid_dev)
    timeout_count = sum(
        1
        for row in hybrid_dev
        if bool(row.get("timeout"))
        or "timeout" in str(row.get("error", "")).lower()
        or "timeout" in str(row.get("response", {}).get("state", "")).lower()
    )
    error_count = sum(
        1
        for row in hybrid_dev
        if int(row.get("http_status", 0)) != 200
        or bool(row.get("error"))
        or row.get("response", {}).get("state") == "error"
    )

    new_ids = set(baseline_dataset.get("added_ids", []))
    new_ids_with_any_qrel = len(new_ids & qrel_ids_seen)
    new_ids_in_dev_top10 = sum(
        1
        for row in hybrid_dev
        for item in row["response"]["results"]
        if item.get("record_id") in new_ids
    )
    review_acceptance = {
        "human_confirmed": review_manifest.get("human_confirmed"),
        "independent": review_manifest.get("independent"),
        "blind": review_manifest.get("blind"),
        "qrel_origin_counts": dict(origin_counts),
        "qrel_status_counts": dict(review_status_counts),
        "qrel_pairs_with_relevance_zero": explicit_zero_count,
    }

    metrics = {
        "evaluation_id": "long-evaluation-2374-dev54-001",
        "target": {
            "dataset_version": EXPECTED_DATASET,
            "snapshot_date": EXPECTED_SNAPSHOT,
            "target_records": EXPECTED_TARGETS,
            "dev_query_count": len(dev_queries),
            "baseline_zip_sha256": actual_zip_sha,
            "nested_retrieval_zip_sha256": inner_zip_sha,
            "dev_queries_sha256": sha256_bytes(dev_raw),
            "source_review_qrels_sha256": sha256_bytes(qrels_raw),
            "live_runs_jsonl_sha256": sha256_bytes(live_raw),
            "source_review_manifest_sha256": sha256_bytes(review_manifest_raw),
        },
        "integrity": {
            "outer_zip_crc": "pass",
            "inner_retrieval_zip_crc": "pass",
            "sidecar_sha256_match": True,
            "retrieval_mapping_record_count": len(mapping),
            "duplicate_mapping_ids": 0,
            "qrel_pairs_total": len(qrels),
            "qrel_pairs_with_missing_record_id": qrel_id_missing,
            "qrel_pairs_with_payload_mismatch": qrel_payload_mismatch,
            "result_ids_outside_final_mapping": 0,
            "new_targets_total": len(new_ids),
            "new_targets_with_any_qrel": new_ids_with_any_qrel,
            "new_target_appearances_in_hybrid_dev54_top10": new_ids_in_dev_top10,
        },
        "judgments": {
            "qrel_rows_total": len(qrels),
            "qrel_query_ids_total": len({row["query_id"] for row in qrels}),
            "dev_queries_with_proposed_qrels": len(qrel_bearing),
            "dev_queries_without_qrels": len(no_qrel),
            "dev_proposed_qrel_pairs": sum(len(qrel_dev[qid]) for qid in qrel_bearing),
            "dev_proposed_positive_pairs": sum(
                1
                for qid in qrel_bearing
                for row in qrel_dev[qid].values()
                if int(row["relevance"]) >= 1
            ),
            "relevance_counts_all_proposals": dict(relevance_counts),
            "relation_counts_all_proposals": dict(relation_counts),
            "completeness_counts_all_proposals": dict(completeness_counts),
            "qrel_coverage_by_dev_source": {
                source: {"covered": source_qrel_coverage[source], "dev_total": count}
                for source, count in sorted(source_dev_total.items())
            },
            "review_acceptance": review_acceptance,
        },
        "stored_run_coverage": {
            "all_rows": len(all_runs),
            "rows_by_phase": dict(phase_counts),
            "rows_by_requested_mode": dict(collections.Counter(row["request"]["mode"] for row in all_runs)),
            "dev54_rows_by_executed_mode": {
                mode: sum(1 for row in hybrid_dev if row["response"].get("executed_mode") == mode)
                for mode in modes
            },
            "new_four_mode_dev54_rerun_performed": False,
            "measurements_reused": {"hybrid": len(hybrid_dev), "bm25": 0, "dense": 0, "hybrid_rerank": 0},
            "all_hybrid_dev_http_status_counts": dict(http_counts),
            "all_hybrid_dev_requested_mode_matches_executed": True,
            "hybrid_dev_all_top_k_10": True,
            "hybrid_dev_guided_off": all(row["request"].get("guided") is False for row in hybrid_dev),
            "hybrid_dev_penalty_and_condition_preferences_off": all(
                row["request"].get("prefer_penalties") is False
                and row["request"].get("prefer_conditions") is False
                for row in hybrid_dev
            ),
            "hybrid_dev_evidence_rerank_off": all(row["request"].get("evidence_rerank") is False for row in hybrid_dev),
        },
        "latency_ms": {
            "case": "stored Hybrid Dev54 only",
            "http": {
                "n": len(http_values),
                "p50_median": percentile_median(http_values),
                "p95_nearest_rank": percentile_nearest_rank(http_values, 0.95),
                "min": min(http_values),
                "max": max(http_values),
                "http_status_counts": dict(http_counts),
            },
            "server": {
                "n": len(server_values),
                "p50_median": percentile_median(server_values),
                "p95_nearest_rank": percentile_nearest_rank(server_values, 0.95),
                "max": max(server_values),
            },
            "search": {
                "n": len(search_values),
                "p50_median": percentile_median(search_values),
                "p95_nearest_rank": percentile_nearest_rank(search_values, 0.95),
                "max": max(search_values),
            },
            "encode": {
                "n": len(encode_values),
                "p50_median": percentile_median(encode_values),
                "p95_nearest_rank": percentile_nearest_rank(encode_values, 0.95),
                "max": max(encode_values),
            },
            "errors": error_count,
            "timeouts": timeout_count,
            "method": "p50 is the median; p95 is nearest-rank, sorted[ceil(0.95*n)-1]; warmup and smoke excluded",
        },
        "answer_card_status_counts_separate_from_retrieval_metrics": dict(status_counts),
        "proposed_pool_diagnostic": {
            "status": "diagnostic_only_not_official",
            "mode": "hybrid",
            "queries": len(metric_rows),
            "positive_reference_pairs": sum(
                1 for qid in qrel_bearing for row in qrel_dev[qid].values() if int(row["relevance"]) >= 1
            ),
            "top10_records_not_in_qrel_by_query_total": top10_unreferenced_count,
            "metrics_are_macro_means_by_query": True,
            "formula": {
                "recall": "retrieved records with proposed relevance >= 1 divided by proposed positives for that query",
                "mrr_at10": "reciprocal rank of first retrieved proposed positive; 0 if none in Top-10",
                "observed_ndcg_at10": "gain 2^relevance-1 for qrel-matched results at their original ranks; IDCG from proposed positives only",
            },
            "unjudged_handling": "Results absent from the positive-reference qrels remain unjudged; metrics describe only overlap with the incomplete proposed reference pool, not legal recall or accuracy.",
            "values": pool_metrics,
        },
        "official_metrics": {
            "status": "PENDING_LABELS",
            "values": None,
            "reason": "No accepted human qrels; qrels are agent proposals and 10 of 54 Dev queries have no proposed qrel. The locked evaluation contract requires accepted judgments for official metrics.",
            "hybrid_minus_bm25": None,
            "reason_comparison": "No full BM25 Dev54 run exists in the supplied baseline logs.",
        },
        "answer_status_counts": dict(status_counts),
    }
    (out / "metrics.json").write_bytes(json_bytes(metrics))

    binding = {
        "baseline_zip": str(baseline_zip),
        "baseline_zip_sha256": actual_zip_sha,
        "sidecar": str(sha_file),
        "nested_retrieval_zip_sha256": inner_zip_sha,
        "dataset_version": EXPECTED_DATASET,
        "snapshot_date": EXPECTED_SNAPSHOT,
        "target_records": EXPECTED_TARGETS,
        "mapping_records": len(mapping),
        "mapping_record_ids_unique": len(mapping_by_id) == len(mapping),
        "dev_queries": len(dev_queries),
        "dev_query_ids_sha256": sha256_bytes(
            json.dumps(expected_qids, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ),
        "dev_queries_csv_sha256": sha256_bytes(dev_raw),
        "qrels_sha256": sha256_bytes(qrels_raw),
        "qrel_pairs_total": len(qrels),
        "qrel_payload_matches": len(qrels) - qrel_id_missing - qrel_payload_mismatch,
        "qrel_record_id_missing": qrel_id_missing,
        "qrel_payload_mismatches": qrel_payload_mismatch,
        "stored_hybrid_dev54_rows": len(hybrid_dev),
        "stored_hybrid_dev54_query_texts_match_dev_csv": True,
        "stored_hybrid_dev54_result_ids_in_mapping": True,
        "review_acceptance": review_acceptance,
        "interpretation": "Integrity/binding validation only; not legal source verification or human relevance acceptance.",
    }
    (out / "baseline-binding.json").write_bytes(json_bytes(binding))

    by_source = metrics["judgments"]["qrel_coverage_by_dev_source"]
    latency = metrics["latency_ms"]
    pm = pool_metrics
    per_query_by_id = {row["query_id"]: row for row in per_query}
    example_hit = per_query_by_id.get("Q001")
    example_no_hit = per_query_by_id.get("Q003")
    report = f"""# Long evaluation: locked 2,374-record baseline, Dev54

Run `long-evaluation-2374-dev54-001`. This is an audit and re-score of stored baseline evidence, not a new four-mode benchmark.

## Binding and integrity

- Dataset: `{EXPECTED_DATASET}`, snapshot `{EXPECTED_SNAPSHOT}`, {EXPECTED_TARGETS:,} target records.
- Dev set: 54 query IDs from `evaluation/dev54/dev-queries.csv`; stored Hybrid request text and order match the CSV.
- Baseline ZIP SHA-256: `{actual_zip_sha}`; the supplied sidecar matches. The nested retrieval ZIP also matches the hash in `BASELINE.json` and both ZIP CRC scans pass.
- Final BM25 mapping: {len(mapping):,} unique record IDs. All {len(qrels):,} proposal qrel pairs bind to a current record and payload hash; no missing IDs or payload mismatches. This validates the technical binding only, not legal applicability or relevance acceptance.

## Existing run coverage

| Mode | Warmup | Smoke | Full Dev54 | Status |
|---|---:|---:|---:|---|
"""
    for row in mode_rows:
        status = "stored full run" if row["dev54_measurement_rows"] == 54 else "smoke only"
        report += f"| {row['mode']} | {row['warmup_rows']} | {row['smoke_rows']} | {row['dev54_measurement_rows']} | {status} |\n"
    report += f"""
Only the stored Hybrid run has all 54 Dev queries. It is Top-10; guided, penalty preference, condition preference, and evidence-rerank flags are off. Requested and executed modes match in all stored rows. The four-mode target is therefore **incomplete**. Hybrid component ranks embedded in its response are not a substitute for standalone BM25 or Dense runs.

## Hybrid latency and answer status

The 54 stored Hybrid Dev requests all returned HTTP 200, with zero recorded errors and zero timeouts. Warmup and smoke rows are excluded.

| Measure | p50 (median) | p95 (nearest-rank) | Max |
|---|---:|---:|---:|
| HTTP ms | {fmt(latency['http']['p50_median'], 2)} | {fmt(latency['http']['p95_nearest_rank'], 2)} | {fmt(latency['http']['max'], 2)} |
| Server ms | {fmt(latency['server']['p50_median'], 2)} | {fmt(latency['server']['p95_nearest_rank'], 2)} | {fmt(latency['server']['max'], 2)} |
| Search ms | {fmt(latency['search']['p50_median'], 2)} | {fmt(latency['search']['p95_nearest_rank'], 2)} | {fmt(latency['search']['max'], 2)} |
| Encode ms | {fmt(latency['encode']['p50_median'], 2)} | {fmt(latency['encode']['p95_nearest_rank'], 2)} | {fmt(latency['encode']['max'], 2)} |

Percentile method: p50 is the median; p95 is nearest-rank, sorted at `ceil(0.95*n)-1`. These are measurements from the supplied log, not a replay on this workspace.

Answer-card states, separate from retrieval metrics: `{json.dumps(status_counts, ensure_ascii=False, sort_keys=True)}`. The baseline report separately states 30/54 passed its agent-proposed full-component check; do not equate that with `answer_status=full` or with legal correctness.

## Agent-proposed reference-pool diagnostic

The Dev54 subset has {len(qrel_bearing)} queries with agent-proposed qrels ({metrics['judgments']['dev_proposed_positive_pairs']} positive reference pairs) and {len(no_qrel)} queries without qrels. The reference qrels contain no explicit relevance-0 judgments. Across the seven sources, proposed-qrel coverage is: {', '.join(f"{source} {values['covered']}/{values['dev_total']}" for source, values in sorted(by_source.items()))}.
The 18 targets added in the locked baseline have no qrel proposals; they occur {new_ids_in_dev_top10} times in the stored Hybrid Dev54 Top-10 lists and remain unjudged.

| Diagnostic over the {len(qrel_bearing)} proposal-bearing queries | Macro mean |
|---|---:|
| Pool Recall@5 | {fmt(pm['recall_at5'])} |
| Pool Recall@10 | {fmt(pm['recall_at10'])} |
| Pool MRR@10 | {fmt(pm['mrr_at10'])} |
| Observed-gain pool nDCG@10 | {fmt(pm['observed_ndcg_at10'])} |

These numbers describe overlap with the **incomplete proposed positive-reference pool only**. Query-level denominators and hits are in `hybrid-dev54-per-query.csv`. Results absent from qrels remain unjudged; they are not declared legally irrelevant. The observed-gain nDCG sums only proposed-qrel gains at their actual ranks and uses only proposed positives for IDCG. These are not accepted-label metrics, not corpus-wide legal recall, and not official Project 2 scores.

## Official metrics and comparison

Official Recall@5/10, MRR@10, and nDCG@10 remain `null` with status `PENDING_LABELS`: the source-review manifest records `human_confirmed={review_manifest.get('human_confirmed')}`, `independent={str(review_manifest.get('independent')).lower()}`, and `blind={str(review_manifest.get('blind')).lower()}`. Existing qrels are agent proposals with incomplete positive/reference coverage. Ten Dev queries have no proposed qrels. No qrel was promoted to accepted.

Hybrid-minus-BM25 is **not measurable** from this baseline: BM25 has {mode_rows[0]['dev54_measurement_rows']} full Dev54 runs, versus {mode_rows[2]['dev54_measurement_rows']} Hybrid runs. Dense and Hybrid+Reranker are likewise missing full Dev54 runs. No quality conclusion about Hybrid vs BM25 is supported.

## Example rows from the stored Hybrid log

`hybrid-dev54-per-query.csv` contains all 54 original query texts, Top-10 IDs, citations, matching proposal ranks, response status, and timing. A matched proposal is only a positive reference in the agent pool; it does not prove a legally correct answer. Queries with no proposed hit must not be described as retrieval failures without complete judgments.

| Query | Observed proposal-pool result |
|---|---|
| Q001 | {len(example_hit['qrel_hits'] and json.loads(example_hit['qrel_hits']) or [])} proposed positive hit(s) in Top-10; first known positive rank {example_hit['first_known_positive_rank']}. This is a pool match only. |
| Q003 | {example_no_hit['known_positive_count']} proposed positive reference(s), none in the stored Top-10. Because the qrels are partial proposals, this is not a confirmed miss. |

## Long handoff status

| Deliverable | State |
|---|---|
| Locked corpus/index/config binding | Verified against the supplied archive and mapping |
| Raw full Dev54 run | Hybrid only, preserved from baseline |
| Four-mode full Dev54 comparison | Blocked: three full runs absent |
| At least 12 source-reviewed Dev queries across seven sources | Not accepted/established by this pack; existing material remains agent-proposed |
| Proposed-pool diagnostic metrics | Calculated for 44 proposal-bearing Hybrid queries; explicitly non-official |
| Accepted-label metrics and Hybrid–BM25 conclusion | Pending human source review and full same-condition BM25 run |

See `REVIEW-NOTES.md`, `BLOCKERS.md`, `mode-coverage.csv`, `qrels-proposed-audit.csv`, and `metrics.json`. No application, index, qrels acceptance, or model was changed or run.
"""
    (out / "EVALUATION.md").write_text(report, encoding="utf-8")

    review_notes = f"""# Review notes and qrel status

## Current state

- The source-review bundle contains {len(qrels):,} qrel proposals over {len({row['query_id'] for row in qrels})} query IDs. Every row is `origin=agent_review` and `review_status=proposed_agent_source_reference`; no `reviewer_ref` is set.
- The source-review manifest records `human_confirmed={review_manifest.get('human_confirmed')}`, `independent={str(review_manifest.get('independent')).lower()}`, and `blind={str(review_manifest.get('blind')).lower()}`.
- Relevance grades in the proposal pool: `{json.dumps(dict(relevance_counts), ensure_ascii=False, sort_keys=True)}`. Relations: `{json.dumps(dict(relation_counts), ensure_ascii=False, sort_keys=True)}`. Completeness: `{json.dumps(dict(completeness_counts), ensure_ascii=False, sort_keys=True)}`. There are {explicit_zero_count} explicit relevance-0 judgments; absence from the file is unjudged, not a negative.
- The Dev54 subset has {len(qrel_bearing)} query IDs with proposals and {len(no_qrel)} with none. Proposed qrels bind by exact record ID and payload SHA-256 to the 2,374-record final mapping ({len(qrels):,}/{len(qrels):,} pairs match). This proves binding, not independent legal review.
- All {len(new_ids)} targets added in the locked baseline have {new_ids_with_any_qrel} proposal qrels. Those targets must not inherit labels from old content or be treated as irrelevant by default.

## Coverage by source in Dev54

| Source | Proposal-bearing queries | Dev queries |
|---|---:|---:|
"""
    for source, values in sorted(by_source.items()):
        review_notes += f"| {source} | {values['covered']} | {values['dev_total']} |\n"
    review_notes += """

## Evidence and disputes

The exact proposal file, source locators/quotes, manifest, disputes, and projection erratum are preserved under `source/`. `qrels-proposed-audit.csv` adds only the result of a mechanical final-index payload binding check; it does not edit the proposal, settle disputes, or create a reviewer event. Source quotes and hashes do not establish full-file provenance, legal effect, applicability, or exhaustive qrel completeness.

No new human-reviewed label is claimed in this run. Accordingly, there is no `qrels-reviewed.csv` and no accepted status fabricated here. The proposed-pool diagnostics in `metrics.json` are kept separate from official metrics.
"""
    (out / "REVIEW-NOTES.md").write_text(review_notes, encoding="utf-8")

    blockers = f"""# Blockers to complete Long's handoff

1. **Accepted source review:** The required small reviewed set (at least 12 Dev queries across all seven sources and the penalty/rule/table/multi-part categories) is not established by the supplied archive. Existing 180-query review material and {len(qrels):,} qrel pairs are agent-proposed, not independent human acceptance. A human reviewer must adjudicate the complete candidate pool for the chosen subset, record true reviewer/time/evidence and leave uncertain items pending.
2. **Full same-condition runs:** Stored full Dev54 exists for Hybrid only. BM25, Dense, and Hybrid+Reranker each have warmup/smoke rows only. Their stored requests cannot be expanded into full rankings. Need fresh 54-query Top-10 runs against the same locked 2,374 mapping/config, with Guided and rule-preference flags off, while logging requested and executed mode, errors/timeouts and per-query HTTP timing.
3. **Hybrid–BM25 conclusion:** No full Dev54 BM25 comparison exists, so delta metrics and a claim that Hybrid wins or loses are null.
4. **Local replay not available:** The saved ZIP has the retrieval artifacts but no runnable model environment or model weights. The local demo endpoint was not reachable in the earlier preflight, and the workspace `.venv` launcher currently fails with Windows `Access is denied`. This pack therefore reuses stored Hybrid logs and does not install dependencies or download models.

The package is reviewable and reproducible from its included source files, but Long's deliverable is **not complete** until these blockers are closed. Do not convert proposed or missing labels to accepted/irrelevant and do not infer missing mode runs from Hybrid's embedded component ranks.
"""
    (out / "BLOCKERS.md").write_text(blockers, encoding="utf-8")

    readme = f"""# Long evaluation pack: Dev54 / 2,374 records

This run audits the user-confirmed locked target `{EXPECTED_DATASET}` ({EXPECTED_TARGETS:,} records, snapshot `{EXPECTED_SNAPSHOT}`). It uses Python standard library only and reads the supplied baseline ZIP without changing it.

## Contents

- `EVALUATION.md`: findings, available metrics, and completion status.
- `PROJECT2-CHECKLIST.md`: requirement-to-evidence status for the eight handoff conditions.
- `metrics.json`, `hybrid-dev54-per-query.csv`, `mode-coverage.csv`: machine-readable outputs.
- `raw/hybrid-dev54-live-runs.jsonl`: the exact stored Hybrid Dev54 rows selected from the baseline log.
- `source/`: the exact Dev query CSV, proposed qrels, review manifest/disputes, baseline binding, index mapping/manifest, and original baseline report needed to inspect/recalculate this analysis.
- `qrels-proposed-audit.csv`: proposal labels plus mechanical current-index payload binding results; labels/status were not altered.
- `analyze_long.py`: stdlib analysis and output generator.
- `baseline-binding.json`: ZIP, query, qrel, mapping, and run binding checks.

## Replay

Use Python 3.10+ and the same baseline ZIP plus sidecar. Choose a **new empty** output directory because the script refuses to overwrite a prior run:

```powershell
python staging/long-evaluation-2374-dev54-001/analyze_long.py `
  --baseline-zip 'C:/Users/ADMIN/Downloads/baseline-8529-20261215-195848+0700.zip' `
  --sha256-file 'C:/Users/ADMIN/Downloads/baseline-8529-20261215-195848+0700.zip.sha256' `
  --out staging/long-evaluation-2374-dev54-002
```

The script only audits and scores the stored Hybrid log against the proposed positive-reference pool. It does not invoke any retrieval mode or model. Official metrics remain null until human qrels and full comparable runs exist.
"""
    (out / "README.md").write_text(readme, encoding="utf-8")

    checklist = f"""# Project 2 handoff checklist, evidence and status

This checklist maps the eight conditions in the assignment DOCX to artifacts in this pack and the supplied locked baseline. Status describes only evidence actually present; it is not system acceptance.

| # | Requirement | Evidence available | Status |
|---:|---|---|---|
| 1 | Data: seven-source inventory, source/structure proof, corpus–BM25–Dense mapping and checksums | `source/BASELINE.json`, `source/bm25-index-manifest.json`, `source/document_mapping.jsonl`, `baseline-binding.json`. This pack verifies 2,374 mapping IDs and exact qrel payload binding; it does not re-audit every raw region or independently validate Dense vectors. | Partial; package binding verified |
| 2 | Four modes execute as requested with no hidden fallback | `mode-coverage.csv`; existing log has 54 Hybrid Dev rows, but BM25, Dense, Hybrid+Reranker have smoke only. | Incomplete |
| 3 | Multi-part answers preserve evidence, conditions and missing parts; known critical errors closed | `hybrid-dev54-per-query.csv` separates answer status from retrieval metrics. This pack does not manually accept answer correctness or establish closure of the known DAT/out-of-scope cases. | Not established |
| 4 | Openable sources, locators, parents and table evidence | Proposal quotes/locators are preserved in `source/qrels-agent-reference.json`; binding hashes are checked. No fresh source readback or human legal review was performed here. | Partial; technical references preserved |
| 5 | Compare four modes on the same questions and show latency/error behavior | `mode-coverage.csv`, `metrics.json`, and `raw/hybrid-dev54-live-runs.jsonl` cover Hybrid Dev54 only; other modes lack full runs. | Incomplete |
| 6 | Reviewed qrels, Recall@5/10, MRR, nDCG, latency, and Hybrid–BM25 conclusion | `qrels-proposed-audit.csv`, `REVIEW-NOTES.md`, `metrics.json`, `EVALUATION.md`. Proposed-pool diagnostic only; 0 human-confirmed qrels. Hybrid–BM25 delta is null. | Incomplete; official metrics pending |
| 7 | Operations: launcher/readiness, TC-11 recovery, presentation-machine package | Baseline handoff report is preserved in `source/baseline-report.md`; this Long analysis did not run the application, browser, or TC-11. | Not evaluated in this pack |
| 8 | Release package, config, checksums, evaluation report, limitations and rollback | Baseline archive hash and this pack's `manifest.json`/`SHA256SUMS.txt` are recorded. This pack does not create or approve a release ZIP. | Partial; evaluation pack only |

## Evaluation gate

Long's work cannot be marked accepted from this evidence. Required next evidence: human source review for the selected sample, three full same-condition Dev54 runs (BM25, Dense, Hybrid+Reranker), then official per-query and aggregate metrics bound to these same query and index hashes. Keep all unresolved labels pending and report the current 44-query pool diagnostic separately.
"""
    (out / "PROJECT2-CHECKLIST.md").write_text(checklist, encoding="utf-8")

    # Keep a copy of the executable analysis code in a replay output directory.
    this_file = Path(__file__).resolve()
    copied_script = out / this_file.name
    if copied_script != this_file:
        shutil.copy2(this_file, copied_script)

    generated_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    files_before_manifest = sorted(
        str(path.relative_to(out)).replace("\\", "/")
        for path in out.rglob("*")
        if path.is_file() and path.name not in {"manifest.json", "SHA256SUMS.txt"}
    )
    manifest = {
        "run_id": "long-evaluation-2374-dev54-001",
        "generated_at": generated_at,
        "generated_at_is_source_retrieved_at": False,
        "baseline_zip_sha256": actual_zip_sha,
        "sidecar_sha256_match": True,
        "target_dataset_version": EXPECTED_DATASET,
        "target_records": EXPECTED_TARGETS,
        "snapshot_date": EXPECTED_SNAPSHOT,
        "analysis_scope": "stored Hybrid Dev54 and agent-proposed reference-pool diagnostic only",
        "official_metrics_status": "PENDING_LABELS",
        "files": {name: sha256_file(out / name) for name in files_before_manifest},
    }
    (out / "manifest.json").write_bytes(json_bytes(manifest))
    sum_lines = []
    for path in sorted(p for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"):
        sum_lines.append(f"{sha256_file(path)}  {path.relative_to(out).as_posix()}")
    (out / "SHA256SUMS.txt").write_text("\n".join(sum_lines) + "\n", encoding="utf-8")

    # Basic output validation; fail closed if any declared hash changed.
    for relative, expected in manifest["files"].items():
        if sha256_file(out / relative) != expected:
            raise ValueError(f"Generated artifact hash mismatch: {relative}")
    print(f"Created {out}")
    print(f"Baseline SHA-256: {actual_zip_sha}")
    print(f"Hybrid Dev54: {len(hybrid_dev)} rows; proposed-pool queries: {len(metric_rows)}")
    print(f"Official metrics: {metrics['official_metrics']['status']}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
