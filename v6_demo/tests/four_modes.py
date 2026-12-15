"""Live four-mode runs and evidence checks for the workspace demo."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import time
from zipfile import ZipFile

from v6_demo.backend import BINDINGS, DEMO_BUILD, PINS, RERANK_DEPTH
from v6_demo.tests.live_http import find_proof, request, save

MODES = ("bm25", "dense", "hybrid", "hybrid_rerank")
CASES = {
    "red": "Lái xe ô tô vượt đèn đỏ bị xử lý ra sao?",
    "distance60": "Ở tốc độ đúng 60 km/h cần cách xe trước ít nhất bao nhiêu mét?",
    "rain60": "Trời mưa, chạy đúng 60 km/h thì phải giữ khoảng cách an toàn thế nào?",
    "distance80_81": "Chạy 81 km/h thì khoảng cách an toàn khác lúc chạy 80 thế nào?",
    "motorcycle_age": "Bao nhiêu tuổi mới được điều khiển xe mô tô?",
    "licence_b": "Bao nhiêu tuổi mới được dự sát hạch lái xe để thi bằng B?",
    "night_horn": "Tôi lái ô tô qua khu đông dân lúc 23 giờ và bấm còi, quy định nào áp dụng?",
}
DISTANCE_ROWS = {"V = 60": "35", "60 < V ≤ 80": "55", "80 < V ≤ 100": "70"}


def read_rows(bundle, filename):
    return [json.loads(line) for line in bundle.read(filename).splitlines()]


def mapping(bm25, hybrid):
    for key, path in (("bm25", bm25), ("hybrid", hybrid)):
        with path.open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == PINS[key + "_zip_sha256"]
    with ZipFile(bm25) as sparse, ZipFile(hybrid) as dense:
        a = read_rows(sparse, "bm25/document_mapping.jsonl")
        prefix = "v6_hybrid_handoff_v3/dense_bge_m3/"
        b = read_rows(dense, prefix + "records.jsonl")
        manifest = json.loads(dense.read(prefix + "dense_manifest.json"))
        assert all(manifest[k] == PINS[k] for k in BINDINGS)
    keys = ("internal_doc_id", "record_id", "record_type", "unit_id", "content_sha256", "payload_sha256")
    assert len(a) == len(b) == len({r["record_id"] for r in a}) == PINS["targets"]
    assert all(x[k] == y[k] for x, y in zip(a, b, strict=True) for k in keys)
    return {r["record_id"]: r for r in a}


def evidence_types(response):
    record = response["record"]
    path = response["membership"]["canonical_path"]
    law = response["membership"]["law_id"]
    proof = response["source_proofs"]
    if response["record_type"] == "table-retrieval.v1":
        texts = {c["text"] for c in record["cells"] if c.get("source_slices") and c.get("page") == 7}
        if {"Tốc độ lưu hành (V km/h)", "Khoảng cách an toàn (m)"} <= texts:
            for speed, metres in DISTANCE_ROWS.items():
                if {speed, metres} <= texts and "mặt đường khô ráo" in record["source_original"]:
                    yield f"{speed} → {metres} m (PDF 7)"
    if not proof:
        return
    text = " ".join(record.get("text_original", "").lower().split())
    if law == "38/2024/TT-BGTVT" and "trời mưa" in text and "sương mù" in text:
        # Read the typed source record, which includes the table-owner dependency.
        if record.get("source_record", {}).get("explicit_dependency_unit_id"):
            yield "Điều kiện bất lợi (TT38 Điều 11)"
    if find_proof("red_light", response):
        yield "NĐ168 Điều 6 khoản 9 điểm b, 7 mục đọc kèm"
    if law == "36/2024/QH15" and "người đủ 18 tuổi" in text and "hạng a1, a, b1, b, c1" in text:
        yield "Luật 36 Điều 59 khoản 1 điểm b"
    if law == "35/2024/TT-BGTVT" and "đủ tuổi (tính đến ngày dự sát hạch" in text:
        yield "TT35 Điều 28 khoản 1"
    if law == "36/2024/QH15" and "không sử dụng còi" in text and "22 giờ" in text and "05 giờ" in text:
        yield "Luật 36 Điều 21 khoản 2"
    if law == "168/2024/NĐ-CP" and "sử dụng còi" in text and "22 giờ" in text and "điều 6" in path.lower():
        yield "NĐ168 Điều 6 khoản 1 điểm đ"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--bm25", type=Path, required=True)
    parser.add_argument("--hybrid", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    base = args.base_url.rstrip("/")
    bound = mapping(args.bm25, args.hybrid)
    health = request(base, "/healthz")["body"]
    assert health["demo_build"] == DEMO_BUILD and health["profile"] == "full"
    deadline = time.monotonic() + 240
    while True:
        status = request(base, "/api/status", timeout=6)["body"]
        if all(entry["phase"] in {"ready", "error", "disabled"} for entry in status["modes"].values()):
            break
        if time.monotonic() >= deadline:
            break
        time.sleep(1)
    save(args.out / "status.json", status)
    assert status["targets"] == PINS["targets"] and status["snapshot"] == PINS["snapshot"]
    detail_cache = {}
    report = {"mode_status": status["modes"], "checks": {}, "outside_scope": {}}

    def detail(rid):
        if rid not in detail_cache:
            answer = request(base, f"/api/records/{rid}")
            assert answer["http"] == 200, answer
            response = answer["body"]["dataset_response"]
            assert response["record_id"] == rid and response["record_type"] == bound[rid]["record_type"]
            assert response["dataset_version"] == PINS["dataset_version"]
            detail_cache[rid] = response
            save(args.out / f"detail-{rid}.json", answer["body"])
        return detail_cache[rid]

    def run(label, mode, query, prefer=False, top_k=10):
        answer = request(base, "/api/search", {"mode": mode, "query": query, "top_k": top_k,
                                                "prefer_conditions": prefer}, timeout=45)
        save(args.out / f"{label}-{mode}.json", answer)
        result = {"http": answer["http"], "elapsed_ms": answer["elapsed_ms"]}
        if answer["http"] != 200:
            result["error"] = answer["body"]
        else:
            body = answer["body"]
            assert body["mode"] == mode
            hits = body["results"]
            assert [h["rank"] for h in hits] == list(range(1, len(hits) + 1))
            assert len(hits) == len({h["record_id"] for h in hits})
            evidence = []
            for hit in hits:
                rid = hit["record_id"]
                assert math.isfinite(hit["score"]) and bound[rid]["record_type"] == hit["record_type"]
                names = list(evidence_types(detail(rid)))
                if names:
                    evidence.append({"rank": hit["rank"], "record_id": rid, "evidence": names})
            result.update(state=body["state"], top3=[{"rank": h["rank"], "record_id": h["record_id"],
                          "citation": h["citation_path"]} for h in hits[:3]], evidence=evidence)
            if body.get("ranking"):
                result["ranking"] = body["ranking"]
            if mode == "hybrid_rerank" and hits:
                assert body["ranking"]["reranked_candidates"] == RERANK_DEPTH
                assert body["timings_ms"]["rerank_only_ms"] > 0
                assert all(h["reranker_model_revision"] == PINS["reranker_revision"]
                           and h["score_type"] == "bge_reranker_v2_m3_logit" for h in hits[:RERANK_DEPTH])
                result["rerank_ms"] = body["timings_ms"]["rerank_only_ms"]
        print(label, mode, result["http"], result["elapsed_ms"], flush=True)
        return result

    for mode in MODES:
        report["outside_scope"][mode] = run("outside", mode, "Cách làm bánh bông lan?")
        assert report["outside_scope"][mode]["state"] == "out_of_scope"
    for label, q in CASES.items():
        contexts = report["checks"][label] = {}
        for mode in MODES:
            if mode == "hybrid_rerank" and status["modes"][mode]["phase"] != "ready":
                contexts[mode] = run(label, mode, q) if label == "red" else {"skipped": "Reranker not ready"}
            elif status["modes"][mode]["phase"] == "ready":
                if mode == "hybrid_rerank" and any(
                        row.get(mode, {}).get("http") == 504 for row in report["checks"].values()):
                    contexts[mode] = {"skipped": "Previous request timed out and reset the model worker"}
                else:
                    contexts[mode] = run(label, mode, q)
            else:
                contexts[mode] = run(label, mode, q) if label == "red" else {"skipped": "Mode not ready"}
        if label in {"distance60", "rain60", "distance80_81"} and contexts["hybrid"].get("http") == 200:
            contexts["hybrid_conditions"] = run(label + "-conditions", "hybrid", q, prefer=True)
        save(args.out / "summary.json", report)

    if status["modes"]["bm25"]["phase"] == "ready":
        report["motorcycle_age_bm25_top20"] = run("motorcycle_age-top20", "bm25", CASES["motorcycle_age"], top_k=20)
    save(args.out / "summary.json", report)
    for label, need in (("distance60", {"V = 60 → 35 m (PDF 7)"}),
                        ("rain60", {"Điều kiện bất lợi (TT38 Điều 11)"}),
                        ("distance80_81", {"60 < V ≤ 80 → 55 m (PDF 7)", "80 < V ≤ 100 → 70 m (PDF 7)"})):
        condition = report["checks"][label].get("hybrid_conditions")
        if condition is None:
            continue
        actual = {name for hit in condition["evidence"] if label == "distance80_81" or hit["rank"] == 1
                  for name in hit["evidence"]}
        assert need <= actual, (label, need, actual)
    print(f"Verified source mapping: {len(bound)} records. Opened {len(detail_cache)} unique details.")


if __name__ == "__main__":
    main()
