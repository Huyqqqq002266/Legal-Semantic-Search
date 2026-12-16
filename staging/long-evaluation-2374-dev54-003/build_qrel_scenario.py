#!/usr/bin/env python3
"""Audit proposal bindings and build a user-assumption Dev54 qrel scenario.

The output never records a fictitious human reviewer event. All assumption
labels are scoped to the diagnostic pool evaluation requested by the user.
Use a new empty --out directory for every run; existing files are not replaced.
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
DEFAULT_OUT = Path(__file__).resolve().parent
EXPECTED_ZIP_SHA = "c144c924cc90a2dbb4b38daa494bf6f278db4e33d3d89120984804300b98318d"
EXPECTED_DATASET = "vtls-project2-structured.v9-candidate.1"
EXPECTED_RECORDS = 2374


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(raw: bytes) -> Any:
    return json.loads(raw.decode("utf-8-sig"))


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def read_csv(raw: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def percentile_nearest_rank(values: list[float], p: float) -> float | None:
    if not values:
        return None
    a = sorted(values)
    return a[max(0, math.ceil(p * len(a)) - 1)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-zip", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--sha256-file", type=Path, default=DEFAULT_SHA)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    baseline_path = args.baseline_zip.expanduser().resolve()
    sidecar_path = args.sha256_file.expanduser().resolve()
    out = args.out.expanduser().resolve()
    if not baseline_path.is_file() or not sidecar_path.is_file():
        raise FileNotFoundError("Baseline ZIP or SHA-256 sidecar not found")
    out.mkdir(parents=True, exist_ok=True)
    allowed = {Path(__file__).name} if out == Path(__file__).resolve().parent else set()
    unexpected = {p.name for p in out.iterdir()} - allowed
    if unexpected:
        raise FileExistsError(f"Output directory is not empty; choose a new run directory: {out}")

    zip_sha = sha256_file(baseline_path)
    sidecar = sidecar_path.read_text(encoding="utf-8-sig", errors="replace")
    sidecar_hashes = re.findall(r"(?i)\b[0-9a-f]{64}\b", sidecar)
    if zip_sha != EXPECTED_ZIP_SHA or len(sidecar_hashes) != 1 or sidecar_hashes[0].lower() != zip_sha:
        raise ValueError("Baseline SHA-256 does not match the confirmed archive and sidecar")

    source_dir = out / "source"
    raw_dir = out / "raw"
    source_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(baseline_path, "r") as outer:
        if outer.testzip() is not None:
            raise ValueError("Baseline ZIP failed CRC validation")
        baseline_raw = outer.read("BASELINE.json")
        dev_raw = outer.read("evaluation/dev54/dev-queries.csv")
        qrels_raw = outer.read("evaluation/source-review-v2/qrels-agent-reference.json")
        review_manifest_raw = outer.read("evaluation/source-review-v2/manifest.json")
        disputes_raw = outer.read("evaluation/source-review-v2/disputes.csv")
        important_disputes_raw = outer.read("evaluation/source-review-v2/IMPORTANT_DISPUTES.md")
        erratum_raw = outer.read("evaluation/source-review-v2/qrels-projection-erratum.json")
        live_raw = outer.read("evidence/baseline/live-runs.jsonl")
        nested_corpus_raw = outer.read("artifacts/vtls-project2-structured-corpus-001.zip")
        nested_retrieval_raw = outer.read("artifacts/vtls-project2-structured-retrieval-001.zip")

    baseline = read_json(baseline_raw)
    review_manifest = read_json(review_manifest_raw)
    erratum = read_json(erratum_raw)
    dev = read_csv(dev_raw)
    qrels = read_json(qrels_raw)
    if baseline.get("dataset", {}).get("dataset_version") != EXPECTED_DATASET:
        raise ValueError("Wrong dataset version")
    if baseline.get("dataset", {}).get("targets") != EXPECTED_RECORDS:
        raise ValueError("Wrong target record count")
    if len(dev) != 54 or any(row.get("split") != "dev" for row in dev):
        raise ValueError("Dev query file does not contain exactly 54 Dev queries")

    retrieval_expected = next(
        (row.get("sha256") for row in baseline.get("packages", []) if row.get("kind") == "retrieval"), None
    )
    corpus_expected = next(
        (row.get("sha256") for row in baseline.get("packages", []) if row.get("kind") == "corpus"), None
    )
    if sha256_bytes(nested_retrieval_raw) != retrieval_expected or sha256_bytes(nested_corpus_raw) != corpus_expected:
        raise ValueError("Nested corpus/retrieval ZIP hash differs from BASELINE.json")

    with zipfile.ZipFile(io.BytesIO(nested_retrieval_raw), "r") as retrieval:
        if retrieval.testzip() is not None:
            raise ValueError("Nested retrieval ZIP failed CRC validation")
        mapping_raw = retrieval.read("bm25/document_mapping.jsonl")
        mapping = [json.loads(line) for line in mapping_raw.splitlines() if line.strip()]
    mapping_by_id = {row["record_id"]: row for row in mapping}
    if len(mapping) != EXPECTED_RECORDS or len(mapping_by_id) != EXPECTED_RECORDS:
        raise ValueError("Locked mapping is not 2,374 unique records")

    dev_ids = {row["query_id"] for row in dev}
    dev_by_id = {row["query_id"]: row for row in dev}
    qrel_pairs: set[tuple[str, str]] = set()
    qrels_by_query: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)
    pair_evidence: dict[tuple[str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    relation_grade_counts: collections.Counter[tuple[str, int]] = collections.Counter()
    mapping_missing = 0
    payload_mismatch = 0
    for label in qrels:
        qid = label["query_id"]
        rid = label["record_id"]
        pair = (qid, rid)
        if pair in qrel_pairs:
            raise ValueError(f"Duplicate proposal pair: {pair}")
        qrel_pairs.add(pair)
        current = mapping_by_id.get(rid)
        if current is None:
            mapping_missing += 1
        elif current.get("payload_sha256") != label.get("payload_sha256"):
            payload_mismatch += 1
        relation_grade_counts[(str(label.get("relation")), int(label.get("relevance")))] += 1
        for evidence in label.get("evidence", []):
            pair_evidence[pair].append(evidence)
    if mapping_missing or payload_mismatch:
        raise ValueError(f"qrel binding failed: missing={mapping_missing}, payload_mismatch={payload_mismatch}")

    # Validate raw bytes, quote hashes, normalized object identity, and source spans.
    with zipfile.ZipFile(io.BytesIO(nested_corpus_raw), "r") as corpus:
        if corpus.testzip() is not None:
            raise ValueError("Nested corpus ZIP failed CRC validation")
        corpus_names = set(corpus.namelist())
        raw_cache: dict[str, bool] = {}
        text_cache: dict[str, tuple[str, bool]] = {}
        evidence_rows: list[dict[str, Any]] = []
        exact_span_count = 0
        raw_hash_exact_count = 0
        normalized_hash_exact_count = 0
        quote_hash_exact_count = 0
        for label in qrels:
            qid = label["query_id"]
            rid = label["record_id"]
            for evidence in label.get("evidence", []):
                raw_ref = str(evidence.get("raw_ref", ""))
                raw_hash = raw_ref.rsplit("/", 1)[-1]
                raw_path = f"dataset/objects/{raw_hash}"
                if raw_hash not in raw_cache:
                    raw_cache[raw_hash] = raw_path in corpus_names and sha256_bytes(corpus.read(raw_path)) == raw_hash
                raw_ok = raw_cache[raw_hash]

                normalized_ref = str(evidence.get("normalized_ref", ""))
                normalized_hash = normalized_ref.rsplit("/", 1)[-1]
                normalized_path = f"dataset/objects/{normalized_hash}"
                if normalized_hash not in text_cache:
                    if normalized_path not in corpus_names:
                        text_cache[normalized_hash] = ("", False)
                    else:
                        normalized_bytes = corpus.read(normalized_path)
                        hash_ok = sha256_bytes(normalized_bytes) == normalized_hash
                        try:
                            normalized_text = normalized_bytes.decode("utf-8-sig")
                        except UnicodeDecodeError:
                            normalized_text = ""
                            hash_ok = False
                        text_cache[normalized_hash] = (normalized_text, hash_ok)
                normalized_text, normalized_ok = text_cache[normalized_hash]

                quote = str(evidence.get("quote", ""))
                quote_hash_ok = sha256_bytes(quote.encode("utf-8")) == evidence.get("quote_sha256")
                span = evidence.get("span") or []
                span_ok = (
                    normalized_ok
                    and len(span) == 2
                    and isinstance(span[0], int)
                    and isinstance(span[1], int)
                    and normalized_text[span[0] : span[1]] == quote
                )
                if raw_ok:
                    raw_hash_exact_count += 1
                if normalized_ok:
                    normalized_hash_exact_count += 1
                if quote_hash_ok:
                    quote_hash_exact_count += 1
                if span_ok:
                    exact_span_count += 1
                evidence_rows.append(
                    {
                        "query_id": qid,
                        "record_id": rid,
                        "record_payload_sha256": label.get("payload_sha256"),
                        "evidence_role": evidence.get("role"),
                        "locator_format": (evidence.get("locator") or {}).get("format"),
                        "locator_json": json.dumps(evidence.get("locator"), ensure_ascii=False, separators=(",", ":")),
                        "raw_sha256": raw_hash,
                        "raw_object_hash_exact": raw_ok,
                        "normalized_sha256": normalized_hash,
                        "normalized_object_hash_exact": normalized_ok,
                        "span_start": span[0] if len(span) == 2 else None,
                        "span_end": span[1] if len(span) == 2 else None,
                        "quote_sha256": evidence.get("quote_sha256"),
                        "quote_hash_exact": quote_hash_ok,
                        "span_quote_exact": span_ok,
                        "quote": quote,
                    }
                )
        evidence_total = len(evidence_rows)
        if not (
            evidence_total == 2738
            and raw_hash_exact_count == evidence_total
            and normalized_hash_exact_count == evidence_total
            and quote_hash_exact_count == evidence_total
            and exact_span_count == evidence_total
        ):
            raise ValueError(
                "Source evidence self-audit failed: "
                f"n={evidence_total}, raw={raw_hash_exact_count}, normalized={normalized_hash_exact_count}, "
                f"quote={quote_hash_exact_count}, span={exact_span_count}"
            )

    # A user-directed assumption for metrics only; preserve the original status in every derived row.
    dev_proposals = [label for label in qrels if label["query_id"] in dev_ids]
    qrels_by_query_dev: dict[str, dict[str, dict[str, Any]]] = collections.defaultdict(dict)
    for label in dev_proposals:
        qrels_by_query_dev[label["query_id"]][label["record_id"]] = label
    labeled_qids = [row["query_id"] for row in dev if qrels_by_query_dev.get(row["query_id"])]
    unlabeled_qids = [row["query_id"] for row in dev if not qrels_by_query_dev.get(row["query_id"])]
    if len(labeled_qids) != 44 or len(unlabeled_qids) != 10 or len(dev_proposals) != 233:
        raise ValueError("Unexpected Dev54 qrel pool coverage")

    live_lines = [line for line in live_raw.splitlines() if line.strip()]
    live_runs = [json.loads(line) for line in live_lines]
    hybrid_dev = [row for row in live_runs if row.get("phase") == "measurement" and row.get("case") == "dev54"]
    if [row.get("query_id") for row in hybrid_dev] != [row["query_id"] for row in dev]:
        raise ValueError("Stored Hybrid Dev54 log does not match the frozen query order")
    for run in hybrid_dev:
        if run.get("request", {}).get("query") != dev_by_id[run["query_id"]].get("query"):
            raise ValueError(f"Query text mismatch for {run['query_id']}")
        if run.get("request", {}).get("mode") != "hybrid" or run.get("response", {}).get("executed_mode") != "hybrid":
            raise ValueError(f"Unexpected mode in {run['query_id']}")
        results = run.get("response", {}).get("results", [])
        if len(results) != 10:
            raise ValueError(f"Top-10 is absent for {run['query_id']}")
        for result in results:
            if result.get("record_id") not in mapping_by_id:
                raise ValueError(f"Run result not in locked mapping: {run['query_id']}")

    assumed_qrels: list[dict[str, Any]] = []
    trec_lines: list[str] = []
    for label in dev_proposals:
        qid = label["query_id"]
        rid = label["record_id"]
        evidence = pair_evidence[(qid, rid)]
        assumed_qrels.append(
            {
                "query_id": qid,
                "chunk_id": rid,
                "relevance": label["relevance"],
                "relation": label.get("relation"),
                "completeness": label.get("completeness"),
                "payload_sha256": label.get("payload_sha256"),
                "payload_matches_locked_mapping": True,
                "source_evidence_count": len(evidence),
                "all_source_spans_exact": True,
                "original_origin": label.get("origin"),
                "original_review_status": label.get("review_status"),
                "scenario_status": "assumed_confirmed_for_pool_diagnostic",
                "actual_human_confirmation_event": False,
                "assumption_basis": "explicit_user_instruction_in_current_turn",
            }
        )
        trec_lines.append(f"{qid} 0 {rid} {int(label['relevance'])}")

    qrel_fields = list(assumed_qrels[0])
    write_csv(out / "qrels-assumed-confirmed-dev54.csv", qrel_fields, assumed_qrels)
    (out / "qrels-dev54-assumed-pool.trec").write_text("\n".join(trec_lines) + "\n", encoding="utf-8")
    evidence_fields = list(evidence_rows[0])
    write_csv(out / "source-evidence-audit.csv", evidence_fields, evidence_rows)

    pair_review_rows = []
    for label in qrels:
        qid, rid = label["query_id"], label["record_id"]
        ev = pair_evidence[(qid, rid)]
        pair_review_rows.append(
            {
                "query_id": qid,
                "record_id": rid,
                "record_type": label.get("record_type"),
                "relevance": label.get("relevance"),
                "relation": label.get("relation"),
                "completeness": label.get("completeness"),
                "payload_sha256": label.get("payload_sha256"),
                "locked_mapping_payload_match": True,
                "source_evidence_count": len(ev),
                "all_raw_hashes_exact": all(
                    row["raw_object_hash_exact"]
                    for row in evidence_rows
                    if row["query_id"] == qid and row["record_id"] == rid
                ),
                "all_source_spans_exact": all(
                    row["span_quote_exact"] and row["normalized_object_hash_exact"] and row["quote_hash_exact"]
                    for row in evidence_rows
                    if row["query_id"] == qid and row["record_id"] == rid
                ),
                "original_origin": label.get("origin"),
                "original_review_status": label.get("review_status"),
                "scenario_assumption_applied": qid in dev_ids,
            }
        )
    write_csv(
        out / "record-review-audit.csv",
        list(pair_review_rows[0]),
        pair_review_rows,
    )

    qrels_by_query: dict[str, dict[str, dict[str, Any]]] = qrels_by_query_dev
    metric_rows: list[dict[str, float]] = []
    per_query: list[dict[str, Any]] = []
    first_rank_counts: collections.Counter[str] = collections.Counter()
    for query in dev:
        qid = query["query_id"]
        labels = qrels_by_query.get(qid, {})
        run = next(row for row in hybrid_dev if row["query_id"] == qid)
        results = run["response"]["results"]
        ids = [item["record_id"] for item in results]
        positives = {rid: int(row["relevance"]) for rid, row in labels.items() if int(row["relevance"]) >= 1}
        if not positives:
            per_query.append(
                {
                    "query_id": qid,
                    "source_id": query.get("primary_source_id"),
                    "topic": query.get("topic"),
                    "query": query.get("query"),
                    "assumed_qrel_count": 0,
                    "pool_metrics_included": False,
                    "excluded_reason": "NO_QREL; left unjudged per pool definition",
                    "positive_reference_count": 0,
                    "known_positive_hits_at5": None,
                    "known_positive_hits_at10": None,
                    "first_positive_rank": None,
                    "pool_recall_at5": None,
                    "pool_recall_at10": None,
                    "pool_mrr_at10": None,
                    "pool_observed_ndcg_at10": None,
                    "answer_status": run["response"].get("answer_status"),
                    "http_ms": run.get("http_ms"),
                }
            )
            continue

        hits5 = [rid for rid in ids[:5] if rid in positives]
        hits10 = [rid for rid in ids[:10] if rid in positives]
        first_rank = next((i + 1 for i, rid in enumerate(ids[:10]) if rid in positives), None)
        recall5 = len(hits5) / len(positives)
        recall10 = len(hits10) / len(positives)
        mrr10 = 1 / first_rank if first_rank else 0.0
        dcg = sum(
            (2**positives[rid] - 1) / math.log2(i + 2)
            for i, rid in enumerate(ids[:10])
            if rid in positives
        )
        ideal = sorted(positives.values(), reverse=True)[:10]
        idcg = sum((2**grade - 1) / math.log2(i + 2) for i, grade in enumerate(ideal))
        ndcg = dcg / idcg if idcg else 0.0
        first_rank_counts[str(first_rank) if first_rank else "no_hit"] += 1
        metric_rows.append(
            {"recall_at5": recall5, "recall_at10": recall10, "mrr_at10": mrr10, "observed_ndcg_at10": ndcg}
        )
        per_query.append(
            {
                "query_id": qid,
                "source_id": query.get("primary_source_id"),
                "topic": query.get("topic"),
                "query": query.get("query"),
                "assumed_qrel_count": len(labels),
                "pool_metrics_included": True,
                "excluded_reason": "",
                "positive_reference_count": len(positives),
                "known_positive_hits_at5": len(hits5),
                "known_positive_hits_at10": len(hits10),
                "first_positive_rank": first_rank,
                "pool_recall_at5": recall5,
                "pool_recall_at10": recall10,
                "pool_mrr_at10": mrr10,
                "pool_observed_ndcg_at10": ndcg,
                "answer_status": run["response"].get("answer_status"),
                "http_ms": run.get("http_ms"),
            }
        )
    write_csv(out / "pool-metrics-per-query.csv", list(per_query[0]), per_query)

    pool_metrics = {
        key: statistics.mean(row[key] for row in metric_rows)
        for key in ("recall_at5", "recall_at10", "mrr_at10", "observed_ndcg_at10")
    }
    parent_metrics_path = Path(__file__).resolve().parents[1] / "long-evaluation-2374-dev54-001" / "metrics.json"
    if parent_metrics_path.is_file():
        parent_metrics = json.loads(parent_metrics_path.read_text(encoding="utf-8"))
        parent_pool = parent_metrics["proposed_pool_diagnostic"]["values"]
        key_map = {
            "recall_at5": "recall_at5",
            "recall_at10": "recall_at10",
            "mrr_at10": "mrr_at10",
            "observed_ndcg_at10": "observed_ndcg_at10",
        }
        for key, parent_key in key_map.items():
            if abs(pool_metrics[key] - float(parent_pool[parent_key])) > 1e-12:
                raise ValueError(f"Scenario metrics do not reproduce parent pool value: {key}")
        parent_manifest_sha = sha256_file(parent_metrics_path.parent / "manifest.json")
    else:
        parent_manifest_sha = None

    source_counts = collections.Counter(row.get("primary_source_id") for row in dev)
    qrel_source_counts = collections.Counter(
        dev_by_id[qid].get("primary_source_id") for qid in labeled_qids
    )
    qrel_relation_counts = collections.Counter((str(row.get("relation")), int(row.get("relevance"))) for row in dev_proposals)
    dispute_rows = read_csv(disputes_raw)
    dev_dispute_ids = sorted({row.get("query_id") for row in dispute_rows if row.get("query_id") in dev_ids})
    important_disputes_text = important_disputes_raw.decode("utf-8-sig", errors="replace")
    highlighted_dev_disputes = [qid for qid in ("Q152", "Q153") if qid in important_disputes_text]

    metrics = {
        "scenario_id": "long-evaluation-2374-dev54-002-user-assumed-pool-qrels",
        "target": {
            "dataset_version": EXPECTED_DATASET,
            "snapshot_date": baseline["dataset"]["snapshot_date"],
            "records": EXPECTED_RECORDS,
            "dev_queries": len(dev),
            "baseline_zip_sha256": zip_sha,
            "retrieval_zip_sha256": retrieval_expected,
            "corpus_zip_sha256": corpus_expected,
            "parent_run_id": "long-evaluation-2374-dev54-001",
            "parent_manifest_sha256": parent_manifest_sha,
        },
        "assumption": {
            "user_requested_assumption_applied": True,
            "statement": "Treat existing Dev54 agent-proposed qrel labels as confirmed for this pool diagnostic.",
            "actual_human_review_event_present": False,
            "actual_origin_and_status_rewritten": False,
            "assumption_scope": "The 233 existing positive qrel pairs across 44 Dev queries only.",
            "negative_labels_created": 0,
            "unjudged_items_converted_to_zero": False,
            "10_unlabeled_dev_queries_excluded": True,
        },
        "source_self_audit": {
            "qrel_pairs_all_sources": len(qrels),
            "qrel_payload_matches_locked_index": len(qrels) - mapping_missing - payload_mismatch,
            "source_evidence_rows": len(evidence_rows),
            "raw_object_hash_exact": raw_hash_exact_count,
            "normalized_object_hash_exact": normalized_hash_exact_count,
            "quote_hash_exact": quote_hash_exact_count,
            "span_equals_quote_exact": exact_span_count,
            "mismatches": 0,
            "scope": "Source artifact, quote, span, and payload binding verification. Does not establish edition provenance, legal effect, applicability, or exhaustive relevance.",
        },
        "pool": {
            "queries_total": 54,
            "queries_with_assumed_qrels": len(labeled_qids),
            "queries_without_qrels_excluded": len(unlabeled_qids),
            "qrel_coverage_percent": len(labeled_qids) / len(dev) * 100,
            "assumed_positive_qrel_pairs": len(dev_proposals),
            "explicit_relevance_zero_pairs": sum(1 for row in dev_proposals if int(row["relevance"]) == 0),
            "grades": dict(collections.Counter(str(int(row["relevance"])) for row in dev_proposals)),
            "relation_grade_counts": {f"{relation}:rel{grade}": count for (relation, grade), count in sorted(qrel_relation_counts.items())},
            "qrel_coverage_by_source": {
                source: {"labeled_queries": qrel_source_counts[source], "dev_queries": count}
                for source, count in sorted(source_counts.items())
            },
            "top10_first_positive_rank_distribution": dict(first_rank_counts),
            "first_positive_rank_median_when_hit": statistics.median(
                [int(rank) for rank, n in first_rank_counts.items() if rank != "no_hit" for _ in range(n)]
            ),
            "first_positive_rank_mean_when_hit": statistics.mean(
                [int(rank) for rank, n in first_rank_counts.items() if rank != "no_hit" for _ in range(n)]
            ),
            "macro_metrics": pool_metrics,
            "metrics_scope": "Pool diagnostic only, not corpus-wide legal recall or final acceptance. Uses known positive qrel gains; absent results remain unjudged.",
        },
        "label_provenance": {
            "original_manifest_human_confirmed": review_manifest.get("human_confirmed"),
            "original_manifest_independent": review_manifest.get("independent"),
            "original_manifest_blind": review_manifest.get("blind"),
            "original_qrel_origins": dict(collections.Counter(row.get("origin") for row in qrels)),
            "original_qrel_statuses": dict(collections.Counter(row.get("review_status") for row in qrels)),
            "projection_erratum_relevance_and_pairs_identical": erratum.get("relevance_and_pairs_identical"),
            "projection_erratum_corrected_pair_relations": erratum.get("corrected_pair_relations"),
            "unresolved_dev_dispute_rows": dev_dispute_ids,
            "dev_disputes_highlighted_in_important_disputes": highlighted_dev_disputes,
        },
        "run_coverage": {
            "stored_full_hybrid_dev54": len(hybrid_dev),
            "stored_full_bm25_dev54": 0,
            "stored_full_dense_dev54": 0,
            "stored_full_hybrid_rerank_dev54": 0,
            "four_mode_comparison_complete": False,
            "official_metrics_status": "PENDING_HUMAN_REVIEW_AND_FULL_MODE_RUNS",
        },
    }
    (out / "metrics-under-user-assumption.json").write_bytes(json_bytes(metrics))

    # Exact inputs used, preserved byte-for-byte for review.
    source_files = {
        "BASELINE.json": baseline_raw,
        "dev-queries.csv": dev_raw,
        "qrels-agent-reference.json": qrels_raw,
        "source-review-manifest.json": review_manifest_raw,
        "disputes.csv": disputes_raw,
        "IMPORTANT_DISPUTES.md": important_disputes_raw,
        "qrels-projection-erratum.json": erratum_raw,
        "document_mapping.jsonl": mapping_raw,
    }
    for name, raw in source_files.items():
        (source_dir / name).write_bytes(raw)
    selected_lines = [line for line in live_lines if json.loads(line).get("case") == "dev54"]
    (raw_dir / "hybrid-dev54-live-runs.jsonl").write_bytes(b"\n".join(selected_lines) + b"\n")
    assumption = {
        "scenario_id": metrics["scenario_id"],
        "assumption_source": "explicit user instruction in current turn",
        "assumption": "Treat all existing Dev54 qrel proposals as confirmed for the pool diagnostic.",
        "not_a_human_event": True,
        "actual_human_confirmed_in_source_manifest": review_manifest.get("human_confirmed"),
        "original_qrel_origin_and_review_status_preserved": True,
        "queries_in_dev54": 54,
        "queries_with_assumed_qrels": 44,
        "queries_excluded_because_no_qrel": 10,
        "qrel_rows": len(dev_proposals),
        "negative_qrels_created": 0,
        "unjudged_retrieval_results_relabelled_as_zero": False,
        "diagnostic_values": pool_metrics,
        "important_scope": "The assumption authorizes a scenario calculation, not a statement that a human actually reviewed these labels or that the labels are legally verified.",
    }
    (out / "qrel-assumption.json").write_bytes(json_bytes(assumption))

    addendum = f"""# Dev54 qrel and metric addendum under the user's assumption

This is a new, separate scenario run bound to the 2,374-record baseline. It applies the user's instruction to treat existing proposed labels as confirmed **for the shared-pool diagnostic only**. It does not alter the sealed baseline, original qrels, reviewer status, or historical run.

## Self-review performed

- Verified all {len(qrels):,} proposal pairs against the 2,374-record mapping and record payload SHA-256.
- Rechecked all {len(evidence_rows):,} cited source evidence slices across raw and normalized source objects. All raw object hashes, normalized object hashes, quote hashes, and `[start:end]` quote spans matched: {raw_hash_exact_count}/{len(evidence_rows)}, {normalized_hash_exact_count}/{len(evidence_rows)}, {quote_hash_exact_count}/{len(evidence_rows)}, {exact_span_count}/{len(evidence_rows)}.
- The audit is a technical source-bound check. It does not establish whole-file provenance, legal effect, scope/applicability, or exhaustive relevance. Original labels remain `agent_review` / `proposed_agent_source_reference` in the source files and audit ledger.

## Qrel scenario

- Dev54 contains {len(labeled_qids)} queries with {len(dev_proposals)} existing proposed positive qrel pairs and {len(unlabeled_qids)} queries with no qrels. The 10 unlabeled queries are excluded from the pool metrics, as in the supplied image.
- `qrels-dev54-assumed-pool.trec` contains the 233 existing positive judgments (`qid 0 chunk_id relevance`). `qrels-assumed-confirmed-dev54.csv` preserves original status and adds `scenario_status=assumed_confirmed_for_pool_diagnostic`; it explicitly records `actual_human_confirmation_event=false`.
- No negative judgments were invented. Retrieved IDs absent from the qrel remain unjudged.

## Hybrid pool metrics

| Metric | Macro mean over 44 labeled queries |
|---|---:|
| Recall@5 | {pool_metrics['recall_at5']:.4%} |
| Recall@10 | {pool_metrics['recall_at10']:.4%} |
| MRR@10 | {pool_metrics['mrr_at10']:.4f} |
| nDCG@10 (observed gains from the proposed pool) | {pool_metrics['observed_ndcg_at10']:.4f} |

Coverage is {len(labeled_qids)}/54 ({len(labeled_qids)/54:.1%}); {len(unlabeled_qids)}/54 ({len(unlabeled_qids)/54:.1%}) remain out of the formula. First known-positive rank distribution among the 44 is `{json.dumps(dict(first_rank_counts), ensure_ascii=False, sort_keys=True)}`; the median rank when a known positive appears is {metrics['pool']['first_positive_rank_median_when_hit']}, and the mean among those hits is {metrics['pool']['first_positive_rank_mean_when_hit']:.2f}. MRR is the mean reciprocal rank, not mean rank.

As the image explains, this is a **shared candidate-pool diagnostic** for tracking retrieval behavior. It is not final acceptance or legal recall. The run does not assert that unjudged Top-10 records are irrelevant. The separate full-run blockers remain: only Hybrid has the stored full Dev54 run; BM25, Dense, and Hybrid+Reranker do not.

## Disputes and provenance

The 36 corrected pair relations in the projection erratum did not change the positive pairs or relevance grades; they are preserved as supplied. The issue file highlights Q152/Q153 on speed limits and built-up-area applicability; this scenario applies the requested qrel assumption but does not resolve those interpretation/applicability questions. Original `human_confirmed=0`, `independent=false`, and `blind=false` remain recorded in `metrics-under-user-assumption.json`.

Files `source-evidence-audit.csv`, `record-review-audit.csv`, `pool-metrics-per-query.csv`, and the exact source files under `source/` allow row-level inspection. This addendum does not change the status of the earlier run.
"""
    (out / "ASSUMPTION-ADDENDUM.md").write_text(addendum, encoding="utf-8")

    readme = """# Long Dev54 user-assumption addendum

Separate staging run applying the user's explicit assumption to the existing proposed qrels for a shared-pool diagnostic.

- `qrels-dev54-assumed-pool.trec`: 233 positive qrels for 44 of 54 Dev queries.
- `qrels-assumed-confirmed-dev54.csv`: qrel rows with original proposal status plus an assumption-only status.
- `source-evidence-audit.csv`: all source evidence object hashes, quote hashes, locators, and spans checked.
- `record-review-audit.csv`: qrel pair payload/source evidence audit across all 1,030 proposals.
- `pool-metrics-per-query.csv` and `metrics-under-user-assumption.json`: metrics and per-query denominators.
- `qrel-assumption.json`: states the assumption and explicitly says no real human review event is recorded.
- `source/` and `raw/`: exact inputs used to build the qrels and recalculate the stored Hybrid pool metrics.

Reproduce with Python 3.10+ and the supplied ZIP plus SHA sidecar. Use a new empty output directory:

```powershell
python staging/long-evaluation-2374-dev54-002/build_qrel_scenario.py `
  --baseline-zip 'C:/Users/ADMIN/Downloads/baseline-8529-20261215-195848+0700.zip' `
  --sha256-file 'C:/Users/ADMIN/Downloads/baseline-8529-20261215-195848+0700.zip.sha256' `
  --out staging/long-evaluation-2374-dev54-003
```

The assumption is for pool diagnostics only. Original label provenance, 10 missing queries, unjudged Top-10 results, and incomplete full-mode coverage remain explicit.
"""
    (out / "README.md").write_text(readme, encoding="utf-8")

    generated_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    script_copy = out / Path(__file__).name
    if script_copy.resolve() != Path(__file__).resolve():
        shutil.copy2(Path(__file__).resolve(), script_copy)
    file_paths = sorted(
        p for p in out.rglob("*") if p.is_file() and p.name not in {"manifest.json", "SHA256SUMS.txt"}
    )
    manifest = {
        "run_id": metrics["scenario_id"],
        "generated_at": generated_at,
        "generated_at_is_source_retrieved_at": False,
        "baseline_zip_sha256": zip_sha,
        "parent_run_manifest_sha256": parent_manifest_sha,
        "user_assumption_applied_for_pool_diagnostic_only": True,
        "actual_human_review_event_recorded": False,
        "files": {p.relative_to(out).as_posix(): sha256_file(p) for p in file_paths},
    }
    (out / "manifest.json").write_bytes(json_bytes(manifest))
    sum_files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt")
    (out / "SHA256SUMS.txt").write_text(
        "\n".join(f"{sha256_file(p)}  {p.relative_to(out).as_posix()}" for p in sum_files) + "\n",
        encoding="utf-8",
    )
    for relative, expected in manifest["files"].items():
        if sha256_file(out / relative) != expected:
            raise ValueError(f"Output hash mismatch: {relative}")

    print(f"Created: {out}")
    print(f"Source evidence checked exactly: {exact_span_count}/{evidence_total}")
    print(f"Dev54 qrels: {len(dev_proposals)} pairs / {len(labeled_qids)} queries; {len(unlabeled_qids)} queries excluded")
    print("Pool metrics:", json.dumps(pool_metrics, sort_keys=True))
    print("Actual human review event recorded: false")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
