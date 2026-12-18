"""Recompute scoped metrics from the original Long ZIP supplied separately on Drive."""
import argparse
from collections import defaultdict
import csv
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import statistics
import zipfile

ZIP_SHA256 = "7e1446a772513789aa0354f3ee0697a9ddc1c222d1d9d9dce2a6cc7d761c49a8"

def evaluate(path):
    data = Path(path).read_bytes()
    if sha256(data).hexdigest() != ZIP_SHA256:
        raise ValueError("Wrong Long handoff ZIP hash")
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        manifest = json.loads(package.read("input-manifest.json"))
        raw = package.read("dev54_raw_http_logs.jsonl")
        expected = json.loads(package.read("metrics.json"))["ranking_metrics"]
        qrels = defaultdict(dict)
        pending = 0
        for row in csv.DictReader(io.StringIO(package.read("qrels-reviewed.csv").decode("utf-8-sig"))):
            if row["source_review_status"] != "accepted":
                pending += 1
                continue
            qrels[row["query_id"]][row["record_id"]] = int(row["relevance_grade"])
    if sha256(raw).hexdigest() != manifest["raw_log_sha256"]:
        raise ValueError("HTTP log hash mismatch")
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    result = {"quality_queries": len(qrels), "pending_components_excluded": pending,
              "human_reviewed": False, "reviewer_type": "AI agent", "modes": {}}
    common = None
    for mode in ("bm25", "dense", "hybrid", "hybrid_rerank"):
        selected = [row for row in rows if row["mode"] == mode]
        identities = {r["query_id"]: r["request_payload"]["query"] for r in selected}
        if len(selected) != 54 or len(identities) != 54 or (common is not None and identities != common):
            raise ValueError("Query set mismatch")
        common = identities
        values = []
        for row in selected:
            if row["request_payload"]["top_k"] != 10:
                raise ValueError("Mixed Top-K")
            success = row["http_status"] == 200
            response = row.get("response_raw") or {}
            if success:
                if response["executed_mode"] != mode:
                    raise ValueError("Executed mode mismatch")
                for name in ("dataset_version", "index_version"):
                    if response[name] != manifest[name]:
                        raise ValueError("Mixed dataset/index")
            relevant = qrels.get(row["query_id"])
            if not relevant:
                continue
            ids = [r["record_id"] for r in response.get("results", [])[:10]] if success else []
            if len(ids) != len(set(ids)):
                raise ValueError("Duplicate result")
            first = next((i for i, rid in enumerate(ids, 1) if rid in relevant), None)
            dcg = sum((2 ** relevant.get(rid, 0) - 1) / math.log2(i + 2) for i, rid in enumerate(ids))
            ideal = sum((2 ** grade - 1) / math.log2(i + 2)
                        for i, grade in enumerate(sorted(relevant.values(), reverse=True)[:10]))
            values.append((len(set(ids[:5]) & relevant.keys()) / len(relevant),
                           len(set(ids) & relevant.keys()) / len(relevant),
                           1 / first if first else 0, dcg / ideal if ideal else 0))
        names = ("recall_at_5_macro", "recall_at_10_macro", "mrr_at_10_macro", "ndcg_at_10_macro")
        summary = {name: statistics.mean(v[i] for v in values) for i, name in enumerate(names)}
        times = sorted(r["elapsed_ms"] for r in selected)
        summary.update(requests=len(selected), errors_or_timeouts=sum(r["http_status"] != 200 for r in selected),
                       request_p50_ms_nearest_rank=times[math.ceil(.5 * len(times)) - 1],
                       request_p95_ms_nearest_rank=times[math.ceil(.95 * len(times)) - 1])
        for name, value in summary.items():
            if not math.isclose(value, expected[mode][name], abs_tol=1e-10, rel_tol=1e-10):
                raise ValueError("Metric mismatch: " + mode + "/" + name)
        result["modes"][mode] = summary
    result["handoff_metrics_match"] = True
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff-zip", type=Path, default=Path("artifacts/evaluation/Long-20261217.zip"))
    args = parser.parse_args()
    print(json.dumps(evaluate(args.handoff_zip), indent=2, ensure_ascii=False))
