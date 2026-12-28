"""Dense BGE-M3 and Cross-Encoder Reranker runtime for v10-candidate.4 (2,830 records)."""
from __future__ import annotations

from contextvars import ContextVar
import json
from hashlib import sha256
import logging
import os
from pathlib import Path
from threading import Lock, Thread
from time import perf_counter
from typing import Any

from bundle_loader import CONFIG, resolve_model_caches, state_dir, verify_bundle_pins, verify_inventory
from api_errors import public_detail

VECTOR_MODES = ("dense", "hybrid", "hybrid_rerank")
PROBE = "Người điều khiển xe phải giữ khoảng cách an toàn như thế nào?"
card_pool_trace_var: ContextVar[dict | None] = ContextVar("card_pool_trace", default=None)


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def check_dense(bundle_dir: Path, state):
    """Validate the sealed association of each vector with its source record."""
    import numpy as np

    pins = verify_bundle_pins(bundle_dir)
    dense = bundle_dir / "dense"
    path = dense / "dense_manifest.json"
    encoded = path.read_bytes()
    manifest_sha = sha256(encoded).hexdigest()
    if (dense / "dense_manifest.sha256").read_text(encoding="ascii").split()[0] != manifest_sha:
        raise ValueError("Wrong Dense manifest SHA-256")
    manifest = json.loads(encoded)
    index = state["manifest"]
    models = CONFIG["models"]
    expected = dict(
        dense_version=CONFIG["dense_version"], dataset_version=CONFIG["dataset_version"],
        index_version=CONFIG["index_version"], dataset_manifest_sha256=pins["dataset/candidate_manifest.json"],
        index_manifest_sha256=pins["bm25/index_manifest.json"], search_inputs_sha256=index["search_inputs_sha256"],
        membership_sha256=index["membership_sha256"], num_docs=CONFIG["targets"], embedding_dim=1024,
        model_id=models["dense"], model_revision=models["dense_revision"], dtype="float32", normalized=True,
        pooling="cls", max_length=models["max_length_dense"],
    )
    if any(manifest.get(key) != value for key, value in expected.items()):
        raise ValueError("Dense manifest has the wrong dataset, index, model or encoding binding")
    verify_inventory(dense, manifest, ("embeddings.npy", "records.jsonl", "tokenizer_audit.jsonl"))
    for name in ("embeddings.npy", "records.jsonl"):
        if manifest[name.replace(".", "_") + "_sha256"] != manifest["files"][name]["sha256"]:
            raise ValueError(f"Dense payload digest differs from inventory for {name}")
    vectors = np.load(dense / "embeddings.npy", allow_pickle=False)
    if (vectors.shape != (CONFIG["targets"], 1024) or vectors.dtype != np.dtype("float32")
            or not np.isfinite(vectors).all() or not np.allclose(np.linalg.norm(vectors, axis=1), 1, rtol=0, atol=1e-5)):
        raise ValueError("Invalid Dense matrix shape, dtype, finite values or unit norm")
    records = _read_jsonl(dense / "records.jsonl")
    mapping = state["mapping"]
    ids = [row["record_id"] for row in records]
    fields = ("record_id", "internal_doc_id", "record_type", "source_id", "law_id",
              "unit_id", "citation_path", "content_sha256", "payload_sha256")
    if (len(ids) != CONFIG["targets"] or len(ids) != len(set(ids))
            or set(ids) != set(state["consumer"].targets) or ids != [row["record_id"] for row in mapping]
            or any(any(v[k] != m[k] for k in fields) for m, v in zip(mapping, records, strict=True))):
        raise ValueError("Dense records do not match the authenticated BM25 mapping")
    order = []
    for i, (row, vector) in enumerate(zip(records, vectors, strict=True)):
        digest = sha256(vector.tobytes(order="C")).hexdigest()
        if row["internal_doc_id"] != i or row.get("row_vector_sha256") != digest:
            raise ValueError(f"Wrong Dense vector hash or position at row {i}")
        order.append(dict(internal_doc_id=i, record_id=row["record_id"], row_vector_sha256=digest))
    encoded_order = json.dumps(order, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if not (sha256(encoded_order).hexdigest() == manifest.get("row_order_sha256") == CONFIG["dense_row_order_sha256"]):
        raise ValueError("Wrong Dense row_order_sha256")
    return manifest, manifest_sha, vectors, records


class _HybridOps:
    """Retrieval primitives matching eval_c2_transfer.py and ranking.py contracts."""

    def __init__(self, torch_mod, np_mod):
        self.torch = torch_mod
        self.np = np_mod

    def encode_query_dense(self, encoder: dict, query: str, max_length: int = 512):
        torch = self.torch
        np = self.np
        tokenizer = encoder["tokenizer"]
        model = encoder["model"]
        device = encoder["device"]
        with torch.inference_mode():
            enc = tokenizer([query], padding=True, truncation=True, max_length=max_length, return_tensors="pt").to(device)
            cls = model(**enc).last_hidden_state[:, 0]
            q_vec = torch.nn.functional.normalize(cls, p=2, dim=1)[0].cpu().numpy().astype(np.float32)
        return q_vec

    def search_dense_only(self, state: dict, dense: dict, encoder: dict, query: str, top_k: int = 10) -> dict:
        np = self.np
        q_vec = self.encode_query_dense(encoder, query, max_length=CONFIG["models"]["max_length_dense"])
        scores = dense["embeddings"] @ q_vec
        mapping = state["mapping"]
        order = sorted(range(len(mapping)), key=lambda idx: (-float(scores[idx]), mapping[idx]["record_id"]))
        k = min(max(int(top_k), 1), len(mapping))
        results = []
        for rank, idx in enumerate(order[:k], 1):
            row = mapping[idx]
            results.append({
                **row,
                "rank": rank,
                "dense_rank": rank,
                "score": float(scores[idx]),
                "score_type": "bge_m3_cosine",
            })
        return {"query": query, "results": results}

    def search_hybrid_rrf(
        self,
        adapter,
        state: dict,
        dense: dict,
        encoder: dict,
        query: str,
        top_k: int = 10,
        rrf_pool_k: int | None = None,
        rrf_k: int = 60,
    ) -> dict:
        q_vec = self.encode_query_dense(encoder, query, max_length=CONFIG["models"]["max_length_dense"])
        d_scores = dense["embeddings"] @ q_vec
        mapping = state["mapping"]
        num_docs = len(mapping)
        d_order = sorted(range(num_docs), key=lambda idx: (-float(d_scores[idx]), mapping[idx]["record_id"]))
        d_rank = {mapping[idx]["record_id"]: rk for rk, idx in enumerate(d_order, 1)}

        b_res = adapter.search_loaded(state, query, top_k=num_docs)
        b_rank = {h["record_id"]: int(h["rank"]) for h in b_res["results"]}

        fused = []
        for idx, row in enumerate(mapping):
            rid = row["record_id"]
            br = b_rank.get(rid)
            dr = d_rank[rid]
            rrf = (1.0 / (rrf_k + br) if br is not None else 0.0) + (1.0 / (rrf_k + dr))
            fused.append({
                **row,
                "bm25_rank": br,
                "dense_rank": dr,
                "dense_score": float(d_scores[idx]),
                "rrf_score": float(rrf),
            })
        fused.sort(
            key=lambda x: (
                -x["rrf_score"],
                x["dense_rank"],
                x["bm25_rank"] if x["bm25_rank"] is not None else 999999,
                x["record_id"],
            )
        )
        pool_n = len(fused) if rrf_pool_k is None else min(max(int(rrf_pool_k), 1), len(fused))
        pool = [
            {
                **item,
                "rrf_rank": rk,
                "rank": rk,
                "score": item["rrf_score"],
                "score_type": f"rrf_k{rrf_k}",
            }
            for rk, item in enumerate(fused[:pool_n], 1)
        ]
        return {"query": query, "rrf_top_pool": pool, "results": pool[:top_k]}

    def rerank_rrf_candidates(
        self,
        state: dict,
        reranker: dict,
        query: str,
        candidates: list[dict],
        top_k: int | None = None,
        batch_size: int = 4,
    ) -> dict:
        if not candidates:
            return {"query": query, "results": []}
        torch = self.torch
        tokenizer = reranker["tokenizer"]
        model = reranker["model"]
        device = reranker["device"]
        projected = state["projected"]
        max_len = CONFIG["models"]["max_length_reranker"]

        texts = [projected[h["internal_doc_id"]]["text_for_search"] for h in candidates]
        uniq = sorted(set(texts), key=len)
        pair_scores: dict[str, float] = {}
        with torch.inference_mode():
            for s in range(0, len(uniq), batch_size):
                bt = uniq[s : s + batch_size]
                inp = tokenizer(
                    [(query, t) for t in bt],
                    padding=True,
                    truncation=True,
                    max_length=max_len,
                    return_tensors="pt",
                ).to(device)
                logits = model(**inp, return_dict=True).logits.view(-1).float().cpu().tolist()
                for t, lg in zip(bt, logits, strict=True):
                    pair_scores[t] = float(lg)

        scored = []
        for hit in candidates:
            txt = projected[hit["internal_doc_id"]]["text_for_search"]
            sc = pair_scores[txt]
            scored.append({
                **hit,
                "reranker_logit": sc,
                "score": sc,
                "score_type": "bge_reranker_v2_m3_logit",
            })
        scored.sort(key=lambda x: (-x["reranker_logit"], x.get("rrf_rank", 999999), x["record_id"]))
        limit = len(scored) if top_k is None else min(int(top_k), len(scored))
        return {"query": query, "results": [{**row, "rank": i} for i, row in enumerate(scored[:limit], 1)]}


class VectorRuntime:
    def __init__(self):
        self.statuses = {
            mode: {"phase": "loading", "message": "Đang kiểm tra dense/ và nạp mô hình v10."}
            for mode in VECTOR_MODES
        }
        self.compute_lock = Lock()
        self.provenance: dict[str, Any] | None = None
        self.hf: _HybridOps | None = None
        self.dense: dict[str, Any] | None = None
        self.encoder: dict[str, Any] | None = None
        self.reranker: dict[str, Any] | None = None
        self.state: dict[str, Any] | None = None
        self.adapter = None

    def begin(self, base, bundle_dir: Path, enabled: bool):
        if not enabled:
            self.disable(VECTOR_MODES, "Chế độ chỉ chạy BM25 được chọn khi khởi chạy.")
            return
        Thread(target=self.load, args=(base, bundle_dir), name="v10-model-preload", daemon=True).start()

    def disable(self, modes, message: str):
        for mode in modes:
            self.statuses[mode] = {"phase": "disabled", "message": message}

    def load(self, base, bundle_dir: Path):
        bundle_dir = Path(bundle_dir).resolve()
        dense_dir = bundle_dir / "dense"
        try:
            started = perf_counter()
            if not dense_dir.is_dir() or not (dense_dir / "dense_manifest.json").is_file():
                raise FileNotFoundError("Chưa có thư mục dense/ khớp v10-candidate.4.")

            # Keep HF_HOME isolated under .runtime/v10/hf-home so sitecustomize.py never blocks writes
            hf_home = state_dir() / "hf-home"
            hf_home.mkdir(parents=True, exist_ok=True)
            os.environ["HF_HOME"] = str(hf_home)
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
            os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
            os.environ.setdefault("OMP_NUM_THREADS", "4")
            os.environ.setdefault("MKL_NUM_THREADS", "4")

            state = base.state
            models_cfg = CONFIG["models"]
            d_manifest, manifest_sha, emb, records = check_dense(bundle_dir, state)
            ids = [row["record_id"] for row in records]

            import numpy as np
            try:
                import torch
                from transformers import AutoModel, AutoModelForSequenceClassification, AutoTokenizer
            except Exception as exc:
                raise RuntimeError(f"Không nạp được PyTorch/Transformers: {type(exc).__name__}: {exc}") from exc

            torch.set_num_threads(min(4, os.cpu_count() or 4))
            device = torch.device("cpu")

            caches = resolve_model_caches(bundle_dir)
            dense_snap = caches["dense_snapshot"]
            if dense_snap is None:
                raise FileNotFoundError(
                    f"Không tìm thấy cache {models_cfg['dense']}@{models_cfg['dense_revision']} "
                    f"(đặt VTLS_MODEL_CACHE hoặc HF_HUB_CACHE)."
                )

            d_tok = AutoTokenizer.from_pretrained(str(dense_snap), local_files_only=True)
            d_mod = AutoModel.from_pretrained(str(dense_snap), local_files_only=True).to(device)
            d_mod.eval()

            hf = _HybridOps(torch, np)
            dense = {
                "manifest": d_manifest,
                "embeddings": emb,
                "records": records,
                "record_id_to_idx": {r["record_id"]: i for i, r in enumerate(records)},
            }
            encoder = {"tokenizer": d_tok, "model": d_mod, "device": device, "model_id": models_cfg["dense"]}

            dense_probe = hf.search_dense_only(state, dense, encoder, PROBE, top_k=1)["results"]
            hybrid_probe = hf.search_hybrid_rrf(
                base.adapter, state, dense, encoder, PROBE, top_k=1, rrf_pool_k=1, rrf_k=models_cfg["rrf_k"]
            )["rrf_top_pool"]
            if (
                not dense_probe
                or not hybrid_probe
                or any(x["record_id"] not in dense["record_id_to_idx"] or not np.isfinite(x["score"]) for x in dense_probe + hybrid_probe)
            ):
                raise ValueError("Smoke probe Dense/Hybrid không hợp lệ.")

            self.state = state
            self.adapter = base.adapter
            self.hf = hf
            self.dense = dense
            self.encoder = encoder
            self.provenance = {
                "dense_version": d_manifest["dense_version"],
                "dense_manifest_sha256": manifest_sha,
                "model_id": models_cfg["dense"],
                "model_revision": models_cfg["dense_revision"],
                "vector_shape": list(emb.shape),
                "vector_dtype": str(emb.dtype),
                "matched_records": len(ids),
                "mapping_order_verified": True,
                "row_order_sha256": d_manifest["row_order_sha256"],
                "rrf_k": models_cfg["rrf_k"],
                "reranker_revision": models_cfg["reranker_revision"],
                "torch_version": str(torch.__version__),
            }
            load_ms = (perf_counter() - started) * 1000.0
            for mode in ("dense", "hybrid"):
                self.statuses[mode] = {"phase": "ready", "load_ms": load_ms}
        except Exception:
            logging.exception("Could not load v10 Dense and Hybrid")
            self.disable(VECTOR_MODES, public_detail("MODE_UNAVAILABLE")["message"])
            return

        # Load Reranker independently so Dense/Hybrid can still serve if only reranker is missing
        try:
            started = perf_counter()
            reranker_snap = caches["reranker_snapshot"]
            if reranker_snap is None:
                raise FileNotFoundError(
                    f"Không tìm thấy cache {models_cfg['reranker']}@{models_cfg['reranker_revision']} "
                    f"(đặt VTLS_MODEL_CACHE hoặc VTLS_RERANKER_SNAPSHOT)."
                )
            r_tok = AutoTokenizer.from_pretrained(str(reranker_snap), local_files_only=True)
            r_mod = AutoModelForSequenceClassification.from_pretrained(str(reranker_snap), local_files_only=True).to(device)
            r_mod.eval()
            reranker = {"tokenizer": r_tok, "model": r_mod, "device": device, "model_id": models_cfg["reranker"]}
            with self.compute_lock:
                smoke = hf.rerank_rrf_candidates(state, reranker, PROBE, hybrid_probe, top_k=1)
            if not smoke["results"] or smoke["results"][0]["record_id"] != hybrid_probe[0]["record_id"] or not np.isfinite(smoke["results"][0]["score"]):
                raise ValueError("Smoke probe Reranker không hợp lệ.")
            self.reranker = reranker
            self.statuses["hybrid_rerank"] = {"phase": "ready", "load_ms": (perf_counter() - started) * 1000.0}
        except Exception:
            logging.exception("Could not load v10 Reranker")
            self.disable(("hybrid_rerank",), public_detail("MODE_UNAVAILABLE")["message"])

    def search(self, mode: str, query: str, top_k: int, law: str | None, record_type: str | None = None):
        with self.compute_lock:
            return self.rank(mode, query, top_k, law, record_type)

    def rank(self, mode: str, query: str, top_k: int, law: str | None, record_type: str | None = None):
        def scoped(hits):
            filtered = [
                hit for hit in hits
                if (not law or hit["law_id"] == law) and (not record_type or hit["record_type"] == record_type)
            ]
            return [dict(hit, rank=i) for i, hit in enumerate(filtered, 1)]

        hf, state, dense, encoder = self.hf, self.state, self.dense, self.encoder
        assert hf is not None and state is not None and dense is not None and encoder is not None
        rrf_k = CONFIG["models"]["rrf_k"]
        has_filter = bool(law or record_type)
        count = len(state["mapping"]) if has_filter else top_k

        if mode == "dense":
            res = hf.search_dense_only(state, dense, encoder, query, top_k=count)
            return scoped(res["results"])[:top_k], None

        pool_size = len(state["mapping"]) if has_filter else max(top_k, 10)
        from intent import understand, fuse
        from legal_match import assess_record_fit, is_reserve_mismatch

        rerank_pool_n = int(os.environ.get("VTLS_RERANK_POOL", "10"))
        card_pool_depth = int(os.environ.get("VTLS_CARD_POOL_DEPTH", "60"))
        use_legal_match = os.environ.get("VTLS_LEGAL_MATCH", "1") != "0"
        use_reserve_filter = os.environ.get("VTLS_RESERVE_FILTER", "1") != "0"
        use_hybrid_demote = os.environ.get("VTLS_HYBRID_DEMOTE", "1") != "0"
        reserve_n = 0 if has_filter else int(os.environ.get("VTLS_RRF_RESERVE", "4"))
        view_weight = float(os.environ.get("VTLS_VIEW_WEIGHT", "1.0"))
        rerank_batch = int(os.environ.get("VTLS_RERANK_BATCH", "4"))

        def retrieve(text):
            return hf.search_hybrid_rrf(self.adapter, state, dense, encoder, text,
                                        top_k=count, rrf_pool_k=None, rrf_k=rrf_k)["rrf_top_pool"]

        facts = understand(query)
        original = retrieve(query)
        views = facts["views"][-1:]
        frames = state["consumer"].frames

        def _skip_reserve(row):
            if not use_reserve_filter:
                return False
            fr = frames.get(row["record_id"])
            if not fr:
                return False
            bad, _ = is_reserve_mismatch(facts, row, fr["record"])
            return bad

        # Keep native filtered order when reserving from a global Dense list would
        # replace an in-scope result with a record outside the selected document.
        pool = scoped(fuse(original, [retrieve(t) for t in views], view_weight, reserve_n, skip_reserve=_skip_reserve if reserve_n else None))
        # Demote provably mismatched records only within the top candidate window
        # (fast <10ms, covers max top_k / rerank pool / card pool cleanly).
        if use_hybrid_demote and pool:
            window_n = min(len(pool), max(60, rerank_pool_n, card_pool_depth))
            head = pool[:window_n]
            good_rows, bad_rows = [], []
            for row in head:
                if _skip_reserve(row):
                    bad_rows.append(row)
                else:
                    good_rows.append(row)
            if bad_rows:
                pool = [dict(row, rank=i) for i, row in enumerate(good_rows + bad_rows + pool[window_n:], 1)]
        from legal_match import direct_first
        if use_legal_match:
            pool = direct_first(pool[:60],frames,facts)+pool[60:]
        card_pool_trace = {
            "rrf_top20": [
                {"record_id": h["record_id"], "rrf_rank": h["rank"], "dense_rank": h["dense_rank"], "bm25_rank": h["bm25_rank"]}
                for h in pool[:card_pool_depth]
            ],
            "dense_top20": [
                {"record_id": h["record_id"], "rrf_rank": h["rank"], "dense_rank": h["dense_rank"], "bm25_rank": h["bm25_rank"]}
                for h in sorted(pool, key=lambda x: x["dense_rank"])[:card_pool_depth]
            ],
        }
        card_pool_trace_var.set(card_pool_trace)
        if mode == "hybrid" or not pool:
            return pool[:top_k], None

        candidates = pool[:max(top_k, rerank_pool_n)]
        scored = hf.rerank_rrf_candidates(state, self.reranker, query, candidates, top_k=len(candidates), batch_size=rerank_batch)
        if len(scored["results"]) != len(candidates):
            raise ValueError("Reranker trả sai số lượng ứng viên Hybrid.")
        if use_legal_match:
            adjusted = []
            for hit in scored["results"]:
                fr = frames.get(hit["record_id"])
                delta, tags = assess_record_fit(facts, hit, fr["record"]) if fr else (0.0, [])
                adjusted.append({
                    **hit,
                    "model_rank": hit["rank"],
                    "match_adjustment": delta,
                    "decision_score": hit["reranker_logit"] + delta,
                    "match_reasons": tags,
                })
            adjusted.sort(key=lambda x: (-x["decision_score"], x["model_rank"]))
            final_reranked = [{**row, "rank": i} for i, row in enumerate(adjusted, 1)]
        else:
            final_reranked = scored["results"]
        if use_legal_match:
            final_reranked = direct_first(final_reranked,frames,facts)
        trace = {
            "candidate_mode": "hybrid",
            "candidate_depth": len(candidates),
            "legal_match_enabled": use_legal_match,
            "reserve_filter_enabled": use_reserve_filter,
            "hybrid_demote_enabled": use_hybrid_demote,
            "card_pool_depth": card_pool_depth,
            "rerank_batch_size": rerank_batch,
            "hybrid_candidate_ids": [hit["record_id"] for hit in candidates],
            "rrf_top20": card_pool_trace["rrf_top20"],
            "dense_top20": card_pool_trace["dense_top20"],
        }
        return (final_reranked + pool[len(candidates):])[:top_k], trace
