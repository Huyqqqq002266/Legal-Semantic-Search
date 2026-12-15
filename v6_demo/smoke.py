"""Compare live demo responses against the sealed handoff and retain read evidence."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np

from .backend import HYBRID_ROOT, PINS, checked_archive
from .vector_store import sealed_vectors


SAMPLES = {
    "dev-red_light-2": ("c_fcaa52f3e09aa9b0719e84d05d9d13a9bd68343ff44f596fd379553ded82f4c6", 1),
    "dev-driving_age-2": ("c_30a64fc1bea93d7860d4f3821af382006956ca7dcbdc7770e636782e97fb1d9e", 6),
    "V3-D05": ("tr_824017275f85f56315730a69283f12135b509778b1c64c9655d38392ecc83beb", 3),
}
RUNS = {"bm25": "bm25_only", "dense": "dense_only", "hybrid": "hybrid_rrf",
        "hybrid_rerank": "hybrid_rrf_rerank"}
GUARDS = {
    "empty": "",
    "out_of_scope": "Cho tôi công thức làm bánh bông lan.",
    "clarify": "sử dụng xe độ chế tham gia giao thông thì bị gì",
}


def get_jsonl(archive, name):
    return [json.loads(line) for line in archive.read(name).splitlines() if line]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def inspect_packages(bm25_path, hybrid_path):
    rows, vectors = sealed_vectors(bm25_path, hybrid_path)
    with checked_archive(bm25_path, "bm25") as bm25, checked_archive(hybrid_path, "hybrid") as hybrid:
        queries = {}
        for ref in ("old-dev", "new-dev"):
            for row in get_jsonl(bm25, f"bm25/queries/{ref}.queries.jsonl"):
                if row["query_id"] in SAMPLES:
                    require(row["query_id"] not in queries, "Duplicate sample query")
                    queries[row["query_id"]] = row["query"]
        require(queries.keys() == SAMPLES.keys(), "Sample queries missing")
        expected = defaultdict(list)
        for mode, run in RUNS.items():
            for row in get_jsonl(hybrid, f"{HYBRID_ROOT}/runs/{run}.top10.jsonl"):
                if row["query_id"] in SAMPLES:
                    expected[mode, row["query_id"]].append((row["rank"], row["record_id"]))
        for mode in RUNS:
            for query_id, (record_id, rank) in SAMPLES.items():
                hits = expected[mode, query_id]
                require([r for r, _ in hits] == list(range(1, 11)) and len({rid for _, rid in hits}) == 10,
                        f"Reference Top-10 incomplete: {mode}/{query_id}")
                if mode == "hybrid":
                    require(hits[rank - 1] == (rank, record_id), f"Pinned sample differs: {query_id}")
    return queries, expected, {"matched_rows": len(rows), "shape": list(vectors.shape), "dtype": str(vectors.dtype)}


def request(base, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = Request(base + path, data=data, headers={"Content-Type": "application/json"})
    start = perf_counter()
    try:
        response = urlopen(req, timeout=240)
    except HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        result = json.loads(raw) if path.startswith("/api/") else {"has_form": b'id="search-form"' in raw}
        return {"http": response.status, "elapsed_ms": (perf_counter() - start) * 1000, "body": result}


def save(directory, name, payload):
    with (directory / name).open("x", encoding="utf-8", newline="\n") as output:
        json.dump(payload, output, ensure_ascii=False, indent=2)
        output.write("\n")


def detail_checks(query_id, envelope):
    result = envelope["dataset_response"]
    record = result["record"]
    required = result["required_read"]["unit_reads"]
    checks = {
        "record_id": result["record_id"] == SAMPLES[query_id][0],
        "package_binding": envelope["dataset_manifest_sha256"] == PINS["dataset_manifest_sha256"]
        and envelope["index_manifest_sha256"] == PINS["index_manifest_sha256"],
    }
    if query_id == "V3-D05":
        cells = {cell["text"].strip() for cell in record["cells"]}
        proofs = record["source_proof"]
        if isinstance(proofs, str):
            proofs = json.loads(proofs)
        checks.update(
            type=result["record_type"] == "table-retrieval.v1",
            header_and_values={"V = 60", "35", "Tốc độ lưu hành (V km/h)", "Khoảng cách an toàn (m)"} <= cells,
            conditions=all(words in record["source_original"] for words in ("mặt đường khô ráo", "tầm nhìn bảo đảm")),
            page_7=any(proof["locator"].get("page_start") == 7 for proof in proofs)
            and all(cell["page"] == 7 and cell["source_slices"] for cell in record["cells"]),
        )
    else:
        checks.update(
            type=result["record_type"] == "chunk.v1",
            required_read=len(required) == (7 if query_id == "dev-red_light-2" else 16),
            proof=bool(result["source_proofs"]),
            own_text=bool(record["text_original"]),
        )
        if query_id == "dev-red_light-2":
            contexts = json.dumps(result["contexts"], ensure_ascii=False)
            checks["fine_lead"] = "Phạt tiền từ 18.000.000 đồng đến 20.000.000 đồng" in contexts
    return checks


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bm25", required=True, type=Path)
    cli.add_argument("--hybrid", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--url", default="http://127.0.0.1:8502")
    cli.add_argument("--modes", nargs="+", choices=RUNS, default=["bm25", "hybrid"])
    cli.add_argument("--warm-repeats", type=int, default=0)
    args = cli.parse_args()
    if "bm25" not in args.modes or len(set(args.modes)) != len(args.modes) or args.warm_repeats < 0:
        cli.error("Choose unique modes including bm25 and a nonnegative repeat count.")
    queries, expected, artifact = inspect_packages(args.bm25, args.hybrid)
    args.out.mkdir(parents=True, exist_ok=False)
    base = args.url.rstrip("/")
    report = {
        "static_artifact": artifact,
        "shell": request(base, "/"),
        "initial": request(base, "/api/status"),
        "initial_bm25_ready": request(base, "/api/ready?mode=bm25"),
        "guards": {},
        "modes": {},
        "details": {},
    }
    for state, query in GUARDS.items():
        report["guards"][state] = request(base, "/api/search", {"mode": "hybrid", "query": query})
    report["after_guards"] = request(base, "/api/status")
    for mode in args.modes:
        load = request(base, f"/api/load/{mode}", {})
        runs = {}
        for query_id, query in queries.items():
            response = request(base, "/api/search", {"mode": mode, "query": query, "top_k": 10})
            hits = [(hit["rank"], hit["record_id"]) for hit in response["body"].get("results", [])]
            runs[query_id] = {
                "response": response,
                "expected": expected[mode, query_id],
                "top10_matches": hits == expected[mode, query_id] if response["http"] == 200 else None,
            }
        report["modes"][mode] = {"load": load, "queries": runs}
    report["warm_latency"] = {}
    # The parity requests above warm each successful mode. Timings here are sequential.
    for mode, entry in report["modes"].items():
        if not args.warm_repeats or entry["load"]["http"] != 200:
            continue
        samples = []
        for _ in range(args.warm_repeats):
            for query_id, query in queries.items():
                response = request(base, "/api/search", {"mode": mode, "query": query, "top_k": 10})
                samples.append({"query_id": query_id, "http": response["http"], "http_ms": response["elapsed_ms"],
                                "search_ms": response["body"].get("search_ms")})
        successful = [row for row in samples if row["http"] == 200]
        quantiles = {key: np.percentile([row[key] for row in successful], [50, 95]).tolist()
                     for key in ("http_ms", "search_ms")} if successful else {}
        report["warm_latency"][mode] = {"queries": samples, "errors": len(samples) - len(successful),
                                         "p50_p95": quantiles}
    for query_id, (record_id, _) in SAMPLES.items():
        response = request(base, f"/api/records/{record_id}")
        checks = detail_checks(query_id, response["body"]) if response["http"] == 200 else {}
        save(args.out, query_id + ".detail.json", response)
        report["details"][query_id] = {"record_id": record_id, "http": response["http"], "checks": checks}

    report["final"] = request(base, "/api/status")
    report["final_bm25_ready"] = request(base, "/api/ready?mode=bm25")
    report["no_hits_bm25"] = request(base, "/api/search", {"mode": "bm25", "query": "qxvtls20261129zq"})
    save(args.out, "smoke.json", report)
    guards_pass = all(r["http"] == 200 and r["body"]["state"] == state and not r["body"]["results"]
                      for state, r in report["guards"].items())
    modes_pass = all(m["load"]["http"] == 200 and all(q["top10_matches"] for q in m["queries"].values())
                     for m in report["modes"].values())
    detail_pass = all(d["http"] == 200 and d["checks"] and all(d["checks"].values())
                      for d in report["details"].values())
    no_hits = report["no_hits_bm25"]
    no_hits_pass = no_hits["http"] == 200 and no_hits["body"]["state"] == "no_hits" and not no_hits["body"]["results"]
    print(json.dumps({"artifact": artifact, "guards_pass": guards_pass, "no_hits_pass": no_hits_pass,
                      "mode_load_http": {mode: data["load"]["http"] for mode, data in report["modes"].items()},
                      "mode_top10": {mode: {qid: item["top10_matches"] for qid, item in data["queries"].items()}
                                     for mode, data in report["modes"].items()},
                      "details": report["details"]}, ensure_ascii=False, indent=2))
    healthy = report["shell"]["body"]["has_form"] and report["final_bm25_ready"]["http"] == 200
    timings_pass = all(not m["errors"] for m in report["warm_latency"].values())
    return 0 if healthy and guards_pass and no_hits_pass and modes_pass and detail_pass and timings_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())
