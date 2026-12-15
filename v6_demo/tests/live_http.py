"""Check the live loopback demo against the sealed dataset through its HTTP API."""

import argparse
import json
from pathlib import Path
from time import monotonic
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from v6_demo.backend import PINS

QUERIES = {
    "red_light": "Lái xe ô tô vượt đèn đỏ bị xử lý ra sao?",
    "distance": "Ở tốc độ đúng 60 km/h cần cách xe trước ít nhất bao nhiêu mét?",
    "exam": "Thi trượt trước năm 2025 nhưng đã đỗ một số phần của kỳ sát hạch lái xe thì có được giữ kết quả không?",
}


def request(base, path, payload=None, *, method=None, timeout=235):
    encoded = json.dumps(payload).encode() if payload is not None else None
    req = Request(base + path, data=encoded, method=method, headers={"Content-Type": "application/json"})
    start = monotonic()
    try:
        response = urlopen(req, timeout=timeout)
    except HTTPError as exc:
        response = exc
    with response:
        text = response.read().decode()
        data = json.loads(text) if "json" in response.headers.get("Content-Type", "") else text
        return {"http": response.status, "request_id": response.headers.get("X-Request-ID"),
                "elapsed_ms": round((monotonic() - start) * 1000, 2), "body": data}


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def exam_evidence(response):
    for entry in response["required_read"]["unit_reads"]:
        unit = entry["unit"]
        content = " ".join(unit.get("text_original", "").lower().split())
        cite = unit.get("citation_path", "")
        if cite.endswith("Điều 67") and "bảo lưu" in content and "sát hạch" in content:
            return entry if entry["source_proofs"] else None
    return None


def find_proof(name, response):
    record = response["record"]
    if name == "exam":
        return exam_evidence(response)
    if name == "distance" and response["record_type"] == "table-retrieval.v1":
        cells = record["cells"]
        texts = {c["text"] for c in cells if c.get("source_slices") and c.get("page") == 7}
        wanted = {"V = 60", "35", "Tốc độ lưu hành (V km/h)", "Khoảng cách an toàn (m)"}
        if wanted <= texts and "mặt đường khô ráo" in record["source_original"]:
            return {"page": 7, "cells": sorted(wanted), "conditions": record["source_original"]}
    if name == "red_light" and response["record_type"] == "chunk.v1":
        text = record["text_original"].lower()
        context = " ".join(record["context_text"].lower().split())
        if ("không chấp hành hiệu lệnh của đèn tín hiệu giao thông" in text and "ô tô" in context
                and len(response["required_read"]["unit_reads"]) == 7 and response["source_proofs"]):
            return {"required_reads": 7, "source_count": len(response["source_proofs"])}
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    args.out.mkdir(parents=True)
    home = request(base, "/")
    assert home["http"] == 200 and "search-form" in home["body"] and "hybrid_speed" not in home["body"]
    status = request(base, "/api/status")["body"]
    assert all(status[field] == PINS[field] for field in ("dataset_version", "index_version", "snapshot", "targets"))
    save(args.out / "status.json", status)
    tested = {}
    for mode in ("bm25", "hybrid"):
        status = request(base, f"/api/ready?mode={mode}")
        if status["http"] != 200:
            status = request(base, f"/api/load/{mode}", method="POST")
        save(args.out / f"{mode}-load.json", status)
        if status["http"] != 200:
            assert mode == "hybrid" and status["http"] == 503, status
            failed = request(base, "/api/search", {"mode": mode, "query": QUERIES["red_light"], "top_k": 10})
            assert failed["http"] == 503 and "results" not in failed["body"] and failed["request_id"], failed
            save(args.out / "unavailable.json", failed)
            tested[mode] = {"unavailable_http": 503, "error": failed["body"]}
            continue
        outcome = {}
        for name, query in QUERIES.items():
            result = request(base, "/api/search", {"mode": mode, "query": query, "top_k": 10})
            save(args.out / f"{mode}-{name}-search.json", result)
            assert result["http"] == 200, result
            hits = result["body"]["results"]
            assert len(hits) == 10 and result["body"]["mode"] == mode, result
            for hit in hits:
                rid = hit["record_id"]
                detail = request(base, f"/api/records/{rid}")
                assert detail["http"] == 200, detail
                source = detail["body"]["dataset_response"]
                assert source["record_id"] == rid and source["dataset_version"] == PINS["dataset_version"]
                evidence = find_proof(name, source)
                if evidence:
                    save(args.out / f"{mode}-{name}-detail.json", detail)
                    outcome[name] = {"rank": hit["rank"], "record_id": rid, "locator": hit["citation_path"],
                                     "request_ms": result["elapsed_ms"]}
                    break
            else:
                outcome[name] = {"missing_expected_evidence_in_top_10": True}
        tested[mode] = outcome
    save(args.out / "summary.json", tested)
    print(json.dumps(tested, indent=2, ensure_ascii=False))
    if any(result.get("missing_expected_evidence_in_top_10") for mode in tested.values()
           for result in mode.values() if isinstance(result, dict)):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
