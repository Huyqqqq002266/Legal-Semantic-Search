"""Verified v8 vectors and the pinned local inference used by the demo."""
import json
import logging
import os
from pathlib import Path
from threading import Lock, Thread
from time import perf_counter


HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
PINS = json.loads((STAGING / "project2-frontend-001/demo/v6_demo/pins.json").read_bytes())
RERANK_WEIGHTS_SHA = "d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286"
RERANK_DEPTH = 10
VECTOR_MODES = ("dense", "hybrid", "hybrid_rerank")
PROBE = "Người điều khiển xe phải giữ khoảng cách an toàn như thế nào?"


class VectorRuntime:
    def __init__(self):
        self.statuses = {mode: {"phase": "loading", "message": "Đang kiểm gói v8 và nạp mô hình."}
                         for mode in VECTOR_MODES}
        self.compute_lock = Lock()
        self.provenance = None

    def begin(self, base, directory, enabled):
        if not enabled:
            self.disable(VECTOR_MODES, "Chế độ chỉ chạy BM25 được chọn khi mở demo.")
            return
        Thread(target=self.load, args=(base, directory), name="v8-model-preload", daemon=True).start()

    def disable(self, modes, message):
        for mode in modes:
            self.statuses[mode] = {"phase": "disabled", "message": message}

    def load(self, base, directory):
        try:
            started = perf_counter()
            if not (directory / "dense_manifest.json").is_file():
                raise FileNotFoundError(f"Thiếu manifest bundle Dense v8 tại {directory}")
            os.environ.setdefault("HF_HOME", str(STAGING / "huy-hybrid-v6-qa-001/model-cache"))
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
            os.environ.setdefault("OMP_NUM_THREADS", "4")
            os.environ.setdefault("MKL_NUM_THREADS", "4")
            import numpy as np
            import torch
            import rebuild

            torch.set_num_threads(4)
            self.state = base.state
            self.adapter = base.adapter
            runtime_path = Path(rebuild.__file__).resolve().parent
            if runtime_path != self.state["root"].parent:
                raise ValueError("Runtime Dense nằm ngoài gói BM25 v8.")
            hf = rebuild.new_hybrid(len(self.state["mapping"]))
            if (hf.DENSE_MODEL_ID, hf.DENSE_MODEL_REVISION, hf.RERANKER_MODEL_ID,
                    hf.RERANKER_MODEL_REVISION, hf.RRF_K) != (
                    PINS["model"], PINS["revision"], PINS["reranker"],
                    PINS["reranker_revision"], PINS["rrf_k"]):
                raise ValueError("Runtime v8 và các revision mô hình đã ghim khác nhau.")
            manifest = self.state["manifest"]
            queries = self.state["root"] / manifest["queries_ref"]
            expected = manifest["queries_manifest_sha256"]
            query_binding = hf.build_query_binding(queries, manifest, self.adapter.query_set(queries, expected))
            dense = hf.load_dense_bundle(self.state, directory, expected_query_binding=query_binding)
            mapping = self.state["mapping"]
            records = dense["records"]
            ids = [row["record_id"] for row in records]
            fields = ("record_id", "internal_doc_id", "record_type", "source_id", "law_id", "unit_id",
                      "citation_path", "content_sha256", "payload_sha256")
            if (len(ids) != len(set(ids)) or ids != [row["record_id"] for row in mapping]
                    or set(ids) != set(self.state["consumer"].targets)
                    or any(any(vector[key] != row[key] for key in fields)
                           for row, vector in zip(mapping, records, strict=True))):
                raise ValueError("Vector Dense không khớp ID, thứ tự hoặc metadata của corpus và BM25 v8.")
            audit = hf.read_jsonl(directory / "tokenizer_audit.jsonl")
            if [row["record_id"] for row in audit] != ids:
                raise ValueError("Thứ tự báo cáo token Dense không khớp mapping.")
            retained = self.state["consumer"].base.targets
            if any(row["record_id"] not in retained and row["exceeds_512"] for row in audit):
                raise ValueError("Bản ghi mới vượt ngưỡng 512 token của Dense.")
            encoder = hf.load_pinned_dense_encoder(local_files_only=True)
            dense_probe = hf.search_dense_only(self.state, dense, encoder, PROBE, top_k=1)["results"]
            hybrid_probe = hf.search_hybrid_rrf(self.adapter, self.state, dense, encoder, PROBE,
                                                 top_k=1, rrf_pool_k=1, rrf_k=PINS["rrf_k"])["rrf_top_pool"]
            if (not dense_probe or not hybrid_probe
                    or any(x["record_id"] not in dense["record_id_to_idx"] or not np.isfinite(x["score"])
                           for x in dense_probe + hybrid_probe)):
                raise ValueError("Truy vấn kiểm tra Dense/Hybrid v8 sai binding hoặc điểm.")
            self.hf, self.dense, self.encoder = hf, dense, encoder
            self.provenance = {
                "dense_version": dense["manifest"]["dense_version"],
                "dense_manifest_sha256": hf.sha256_file(directory / "dense_manifest.json"),
                "model_id": hf.DENSE_MODEL_ID, "model_revision": hf.DENSE_MODEL_REVISION,
                "tokenizer_revision": dense["manifest"]["tokenizer_revision"],
                "vector_shape": list(dense["embeddings"].shape),
                "vector_dtype": str(dense["embeddings"].dtype), "matched_records": len(ids),
                "mapping_order_verified": True, "rrf_k": PINS["rrf_k"],
                "reranker_revision": PINS["reranker_revision"], "reranker_depth": RERANK_DEPTH,
                "torch_version": str(torch.__version__),
            }
            for mode in ("dense", "hybrid"):
                self.statuses[mode] = {"phase": "ready", "load_ms": (perf_counter() - started) * 1000}
        except Exception as error:
            logging.exception("Could not load v8 Dense and Hybrid")
            self.disable(VECTOR_MODES, f"{type(error).__name__} · {error}")
            return

        try:
            started = perf_counter()
            snapshot = Path(os.environ.get("VTLS_RERANKER_SNAPSHOT") or (
                STAGING / "qdrant-general-ranking-001/hf-reranker/hub/models--BAAI--bge-reranker-v2-m3/snapshots"
                / PINS["reranker_revision"]
            )).resolve()
            if snapshot.name != PINS["reranker_revision"] or not (snapshot / "model.safetensors").is_file():
                raise FileNotFoundError(f"Thiếu cache reranker revision {PINS['reranker_revision']}")
            if hf.sha256_file(snapshot / "model.safetensors") != RERANK_WEIGHTS_SHA:
                raise ValueError("SHA-256 trọng số reranker khác bản đã ghim.")
            reranker = hf.load_pinned_reranker(model_id=str(snapshot), revision=PINS["reranker_revision"],
                                                local_files_only=True)
            reranker["model_id"] = PINS["reranker"]
            with self.compute_lock:
                smoke = hf.rerank_rrf_candidates(self.state, reranker, PROBE, hybrid_probe, top_k=1)
            if (not smoke["results"] or smoke["results"][0]["record_id"] != hybrid_probe[0]["record_id"]
                    or not np.isfinite(smoke["results"][0]["score"])):
                raise ValueError("Truy vấn kiểm tra reranker v8 sai ID ứng viên Hybrid hoặc điểm.")
            self.reranker = reranker
            self.statuses["hybrid_rerank"] = {"phase": "ready", "load_ms": (perf_counter() - started) * 1000}
        except Exception as error:
            logging.exception("Could not load v8 reranker")
            self.disable(("hybrid_rerank",), f"{type(error).__name__} · {error}")

    def search(self, mode, query, top_k, law):
        with self.compute_lock:
            return self.rank(mode, query, top_k, law)

    def rank(self, mode, query, top_k, law):
        def scoped(hits):
            return [dict(hit, rank=i) for i, hit in enumerate(
                (hit for hit in hits if not law or hit["law_id"] == law), 1)]

        hf, state, dense, encoder = self.hf, self.state, self.dense, self.encoder
        count = len(state["mapping"]) if law else top_k
        if mode == "dense":
            result = hf.search_dense_only(state, dense, encoder, query, top_k=count)
            return scoped(result["results"])[:top_k], None
        pool_size = count if law else max(top_k, RERANK_DEPTH)
        result = hf.search_hybrid_rrf(self.adapter, state, dense, encoder, query, top_k=count,
                                      rrf_pool_k=pool_size, rrf_k=PINS["rrf_k"])
        pool = scoped(result["rrf_top_pool"])
        if mode == "hybrid" or not pool:
            return pool[:top_k], None
        candidates = pool[:RERANK_DEPTH]
        scored = hf.rerank_rrf_candidates(state, self.reranker, query, candidates, top_k=len(candidates))
        if len(scored["results"]) != len(candidates):
            raise ValueError("Reranker trả sai số lượng ứng viên Hybrid v8.")
        trace = {"candidate_mode": "hybrid", "candidate_depth": len(candidates),
                 "hybrid_candidate_ids": [hit["record_id"] for hit in candidates]}
        return (scored["results"] + pool[len(candidates):])[:top_k], trace
