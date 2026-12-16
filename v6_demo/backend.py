"""Lazy service over the sealed BM25 runtime and Hoàng's handoff-003 adapter."""
import hashlib
import importlib
import importlib.util
from io import BytesIO
import json
import logging
import os
from pathlib import Path, PurePosixPath
import sys
from tempfile import mkdtemp
from threading import Condition, Lock
from time import perf_counter
from zipfile import ZipFile

from . import answer_selection, condition_rank, precision_rank, public_rank, speed_rank


HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "pins.json").read_bytes())
MODES = ("bm25", "dense", "hybrid", "hybrid_rerank")
DEMO_BUILD = "v6-project2-accuracy.1"
RERANK_DEPTH = 10
RERANK_WEIGHTS_SHA = "d9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286"
HYBRID_ROOT = "v6_hybrid_handoff_v3"
BINDINGS = ("dataset_version", "index_version", "dataset_manifest_sha256", "index_manifest_sha256",
            "queries_manifest_sha256")


class DemoError(Exception):
    """A known error from the package or the model environment."""


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def checked_archive(path, kind):
    if not path.is_file():
        raise DemoError(f"Thiếu gói {PINS[kind + '_zip']}. Kiểm tra đường dẫn theo README.")
    blob = path.read_bytes()
    expected = PINS[kind + "_zip_sha256"]
    if sha(blob) != expected:
        raise DemoError(f"SHA-256 ZIP {kind.upper()} không khớp gói đã ghim.")
    sidecar = path.with_suffix(path.suffix + ".sha256")
    if not sidecar.is_file():
        raise DemoError(f"Thiếu sidecar .sha256 cho {PINS[kind + '_zip']}.")
    if sidecar.read_text(encoding="ascii").split() != [expected, PINS[kind + "_zip"]]:
        raise DemoError(f"Sidecar của ZIP {kind.upper()} không khớp gói đã ghim.")
    return ZipFile(BytesIO(blob))


def unpack_selected(archive, directory, names):
    for name in names:
        ref = PurePosixPath(name)
        if ref.is_absolute() or ".." in ref.parts or "\\" in name:
            raise DemoError("Đường dẫn trong ZIP không hợp lệ.")
        target = (directory / name).resolve()
        if not target.is_relative_to(directory):
            raise DemoError("Tệp ZIP nằm ngoài thư mục nạp riêng.")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write(archive.read(name))


def checked_bm25_zip(path, workdir):
    with checked_archive(path, "bm25") as pack:
        index = pack.read("bm25/index_manifest.json")
        dataset = pack.read("bm25/dataset/dataset_manifest.json")
        manifest, candidate = json.loads(index), json.loads(dataset)
        if (manifest["index_version"] != PINS["index_version"]
                or candidate["dataset_version"] != PINS["dataset_version"]
                or manifest["documents"] != PINS["targets"]
                or manifest["snapshot_date"] != PINS["snapshot"]):
            raise DemoError("Binding dataset/index/snapshot của BM25 không đúng bản v6 đã ghim.")
        if sha(index) != PINS["index_manifest_sha256"] or sha(dataset) != PINS["dataset_manifest_sha256"]:
            raise DemoError("SHA-256 manifest BM25 hoặc dataset không khớp bản đã ghim.")
        unpack_selected(pack, workdir, pack.namelist())
    return workdir / "bm25"


def checked_hybrid_zip(path, workdir):
    with checked_archive(path, "hybrid") as pack:
        handoff = json.loads(pack.read(f"{HYBRID_ROOT}/handoff_manifest.json"))
        if handoff["handoff_version"] != PINS["hybrid_version"] or any(
                handoff["source_bindings"][key] != PINS[key] for key in BINDINGS):
            raise DemoError("Handoff-003 không khớp phiên bản dataset, index hoặc query set đã ghim.")
        dense = pack.read(f"{HYBRID_ROOT}/dense_bge_m3/dense_manifest.json")
        model = handoff["pinned_models"]["dense_encoder"]
        if sha(dense) != PINS["dense_manifest_sha256"] or (
                model["model_id"], model["model_revision"], model["tokenizer_revision"]
        ) != (PINS["model"], PINS["revision"], PINS["revision"]):
            raise DemoError("Manifest vector hoặc revision BGE-M3 sai binding.")
        reranker = handoff["pinned_models"]["cross_encoder_reranker"]
        if (reranker["model_id"], reranker["model_revision"], reranker["tokenizer_revision"]) != (
            PINS["reranker"], PINS["reranker_revision"], PINS["reranker_revision"]
        ):
            raise DemoError("Revision reranker không khớp handoff-003.")
        names = [n for n in pack.namelist() if n.startswith(f"{HYBRID_ROOT}/dense_bge_m3/")]
        unpack_selected(pack, workdir, ["src/hybrid_v6.py", *names])
    return workdir / HYBRID_ROOT / "dense_bge_m3"


def bm25_adapter(index):
    for name, module in tuple(sys.modules.items()):
        if name == "src" or name.startswith("src."):
            origin = getattr(module, "__file__", "")
            if not origin or not Path(origin).resolve().is_relative_to(index):
                raise DemoError("Tiến trình đã nạp module src khác. Hãy khởi động lại demo trong venv riêng.")
    sys.path.insert(0, str(index))
    adapter = importlib.import_module("src.subset_bm25_v6")
    state = adapter.load_index(index)
    if len(state["mapping"]) != PINS["targets"] or state["manifest"]["dataset_version"] != PINS["dataset_version"]:
        raise DemoError("Index đã nạp có binding hoặc số target khác cấu hình demo.")
    return adapter, state


class Service:
    def __init__(self):
        self.bm25_zip = Path(os.environ.get("VTLS_BM25_ZIP") or HERE.parent / "staging" / PINS["bm25_zip"])
        self.hybrid_zip = Path(os.environ.get("VTLS_HYBRID_ZIP") or HERE.parent / "artifacts" / PINS["hybrid_zip"])
        self.workdir = Path(os.environ.get("VTLS_DEMO_RUNTIME") or HERE.parent / "staging/hybrid-demo-runtime")
        self.vector_backend = os.environ.get("VTLS_VECTOR_BACKEND", "local")
        self.qdrant_url = os.environ.get("VTLS_QDRANT_URL", "http://127.0.0.1:16333")
        self.enable_rerank = os.environ.get("VTLS_ENABLE_RERANK") == "1"
        self.bm25_only = os.environ.get("VTLS_PROFILE") == "bm25"
        self.cv = Condition()
        self.read_lock = Lock()
        self.entries = {mode: {"phase": "idle", "load_ms": None, "message": None} for mode in MODES}
        if not self.enable_rerank:
            self.entries["hybrid_rerank"].update(
                phase="disabled", message="Chế độ BGE Reranker chưa được bật. Bật bằng VTLS_ENABLE_RERANK=1."
            )
        if self.bm25_only:
            for mode in MODES[1:]:
                self.entries[mode].update(phase="disabled", message="Lối mở hiện tại chỉ bật BM25.")
        self.resources = {}
        self.bm25_root = None
        self.condition_catalog = None
        self.public_catalog = None

    def status(self):
        with self.cv:
            return {"modes": {mode: entry.copy() for mode, entry in self.entries.items()},
                    "dataset_version": PINS["dataset_version"], "index_version": PINS["index_version"],
                    "snapshot": PINS["snapshot"], "targets": PINS["targets"],
                    "model": PINS["model"], "revision": PINS["revision"], "rrf_k": PINS["rrf_k"],
                    "vector_backend": self.vector_backend, "reranker": PINS["reranker"],
                    "reranker_revision": PINS["reranker_revision"], "reranker_depth": RERANK_DEPTH,
                    "post_cross_encoder_condition_policy": condition_rank.POLICY,
                    "demo_build": DEMO_BUILD, "profile": "bm25" if self.bm25_only else "full"}

    def workspace(self, mode):
        self.workdir.mkdir(parents=True, exist_ok=True)
        return Path(mkdtemp(prefix=mode + "-", dir=self.workdir)).resolve()

    def start(self, mode):
        if mode == "bm25":
            if self.bm25_root is None:
                self.bm25_root = checked_bm25_zip(self.bm25_zip, self.workspace("bm25"))
            return bm25_adapter(self.bm25_root)
        if mode == "hybrid":
            return self.ensure("dense")
        if mode == "hybrid_rerank":
            hint = os.environ.get("VTLS_RERANKER_SNAPSHOT")
            if not hint:
                from huggingface_hub import try_to_load_from_cache

                cached = try_to_load_from_cache(PINS["reranker"], "model.safetensors",
                                                revision=PINS["reranker_revision"])
                if isinstance(cached, str):
                    hint = str(Path(cached).parent)
            path = Path(hint or "")
            weights = path / "model.safetensors"
            if path.name != PINS["reranker_revision"] or not weights.is_file():
                raise DemoError(f"Thiếu cache {PINS['reranker']} revision {PINS['reranker_revision']}.")
            with weights.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() != RERANK_WEIGHTS_SHA:
                    raise DemoError("SHA-256 trọng số BGE Reranker không khớp revision đã ghim.")
            hybrid, dense, encoder = self.ensure("hybrid")
            reranker = hybrid.load_pinned_reranker(
                model_id=str(path.resolve()), revision=PINS["reranker_revision"], local_files_only=True
            )
            reranker["model_id"] = PINS["reranker"]
            return hybrid, dense, encoder, reranker
        if self.vector_backend not in {"local", "qdrant"}:
            raise DemoError("VTLS_VECTOR_BACKEND phải là local hoặc qdrant.")
        adapter, state = self.ensure("bm25")
        root = self.workspace("hybrid")
        dense_dir = checked_hybrid_zip(self.hybrid_zip, root)
        scores = None
        if self.vector_backend == "qdrant":
            from .vector_store import QdrantScores, sealed_vectors

            rows, vectors = sealed_vectors(self.bm25_zip, self.hybrid_zip)
            scores = QdrantScores(self.qdrant_url, rows, vectors)
            scores.verify()
        spec = importlib.util.spec_from_file_location("sealed_hoang_hybrid_v6", root / "src/hybrid_v6.py")
        hybrid = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hybrid)
        queries = adapter.query_set(state["root"] / state["manifest"]["queries_ref"], PINS["queries_manifest_sha256"])
        binding = hybrid.build_query_binding(state["root"] / state["manifest"]["queries_ref"], state["manifest"], queries)
        dense = hybrid.load_dense_bundle(state, dense_dir, expected_query_binding=binding)
        encoder = hybrid.load_pinned_dense_encoder(
            model_id=PINS["model"], revision=PINS["revision"], local_files_only=True)
        if scores is not None:
            dense["embeddings"] = scores
        probe = hybrid.encode_query_dense(encoder, "Lái xe ô tô vượt đèn đỏ bị xử lý ra sao?")
        if (dense["embeddings"] @ probe).shape != (PINS["targets"],):
            raise DemoError("Kết quả nạp thử encoder/vector không khớp số target.")
        return hybrid, dense, encoder

    def ensure(self, mode):
        with self.cv:
            entry = self.entries[mode]
            while entry["phase"] == "loading":
                self.cv.wait()
            if entry["phase"] == "ready":
                return self.resources[mode]
            # A failed Torch import can leave partial process state. Preserve its first failure.
            if entry["phase"] in {"error", "disabled"}:
                raise DemoError(entry["message"])
            entry.update(phase="loading", message=None, load_ms=None)
        start = perf_counter()
        try:
            result = self.start(mode)
        except Exception as exc:
            logging.getLogger(__name__).exception("Could not load mode %s", mode)
            message = str(exc) if isinstance(exc, DemoError) else f"{type(exc).__name__}: {exc}"
            with self.cv:
                entry.update(phase="error", message=message, load_ms=(perf_counter()-start)*1000)
                self.cv.notify_all()
            raise DemoError(message) from exc
        with self.cv:
            self.resources[mode] = result
            entry.update(phase="ready", load_ms=(perf_counter()-start)*1000)
            self.cv.notify_all()
        return result

    def distance_catalog(self, adapter, state):
        if self.condition_catalog is None:
            self.condition_catalog = speed_rank.build_catalog(
                adapter.read_loaded(state, row["record_id"])["dataset_response"]
                for row in state["mapping"] if row["record_type"] in {"table-retrieval.v1", "source-retrieval.v1"}
            )
        return self.condition_catalog

    def search(self, mode, query, top_k, prefer_conditions=False, explain_conditions=False,
               guided=False, law_id=None, vehicle=None):
        profile = public_rank.classify(query) if guided else None
        route = precision_rank.identify(query) if guided else None
        gate = None
        if guided:
            detected = profile.vehicle if profile else public_rank.detect_vehicle(query)
            if detected and vehicle and detected != vehicle:
                gate = "clarification", "Phương tiện đã chọn khác câu hỏi. Hãy sửa câu hỏi hoặc chọn lại."
            vehicle = vehicle or detected
            gate = gate or public_rank.gate(query, profile, vehicle, route=route)
        result = self.ensure(mode)
        start = perf_counter()
        from .vector_store import VectorStoreError

        try:
            with self.read_lock:
                answer = self.rank(mode, result, query, top_k, prefer_conditions, law_id)
                check = None
                hits = answer["results"]
                wording = speed_rank.normalized(query)
                if speed_rank.DISTANCE.search(wording) and speed_rank.exact_speed(wording) is not None:
                    catalog = self.distance_catalog(*self.resources["bm25"]) if guided or explain_conditions else None
                else:
                    catalog = None
                selection = ("related" if hits else "not_found", None, None)
                if guided:
                    if self.public_catalog is None:
                        adapter, state = self.resources["bm25"]
                        self.public_catalog = [(row, adapter.read_loaded(state, row["record_id"])["dataset_response"])
                                               for row in state["mapping"]]
                    selection = answer_selection.choose(
                        query, hits, mode, profile, vehicle, route, gate, self.public_catalog, law_id, catalog
                    )
                if explain_conditions and catalog:
                    check = speed_rank.explain(query, hits, catalog)
                    if law_id and law_id != "38/2024/TT-BGTVT":
                        check = None
        except VectorStoreError as exc:
            with self.cv:
                for affected in ("dense", "hybrid", "hybrid_rerank"):
                    if self.entries[affected]["phase"] == "ready":
                        self.entries[affected].update(phase="error", message=str(exc))
            raise DemoError(str(exc)) from exc
        status, selected, message = selection
        return {"mode":mode, "query":query, "results":hits, "guided":guided, "law_id":law_id,
                "answer": selected, "answer_status": status, "answer_message": message,
                **({"state": "clarification", "clarification": "vehicle", "message": message} if status == "clarify" else {}),
                **({"ranking": answer["ranking"]} if "ranking" in answer else {}),
                **({"distance_check": check} if check else {}),
                "timings_ms":answer["timings_ms"], "search_ms":(perf_counter()-start)*1000,
                "vector_backend": None if mode == "bm25" else self.vector_backend}

    def rank(self, mode, resource, query, top_k, prefer_conditions=False, law_id=None):
        if mode == "bm25":
            adapter, state = resource
            return adapter.search_loaded(state, query, top_k=top_k, **({"law_id": law_id} if law_id else {}))
        hybrid, dense, encoder = resource[:3]
        adapter, state = self.resources["bm25"]
        pool_size = len(state["mapping"]) if law_id else None

        def filter_law(results):
            return ([dict(hit, rank=index) for index, hit in enumerate(
                (hit for hit in results if hit["law_id"] == law_id), 1)] if law_id else results)

        if mode == "dense":
            answer = hybrid.search_dense_only(state, dense, encoder, query, top_k=pool_size or top_k)
            return {"results": filter_law(answer["results"])[:top_k],
                    "timings_ms": {"total_ms": answer["measured_total_ms"]}}
        wording = speed_rank.normalized(query)
        prefer_distance = (prefer_conditions and bool(speed_rank.DISTANCE.search(wording))
                           and speed_rank.exact_speed(wording) is not None)
        answer = hybrid.search_hybrid_rrf(
            adapter, state, dense, encoder, query, top_k=pool_size or top_k, rrf_k=PINS["rrf_k"],
            **({"rrf_pool_k": pool_size} if pool_size else {})
        )
        if law_id:
            answer["rrf_top_pool"] = filter_law(answer["rrf_top_pool"])
            answer["results"] = answer["rrf_top_pool"][:top_k]
        if mode == "hybrid":
            if prefer_distance:
                return speed_rank.rerank(query, answer, self.distance_catalog(adapter, state), top_k)
            return answer
        candidates = answer["rrf_top_pool"][:RERANK_DEPTH]
        if not candidates:
            return {**answer, "ranking": {"reranked_candidates": 0}}
        ranked = hybrid.rerank_rrf_candidates(state, resource[3], query, candidates,
                                               top_k=len(candidates) if prefer_conditions else min(top_k, len(candidates)))
        ranking = {"reranked_candidates": len(candidates)}
        results = ranked["results"] + answer["rrf_top_pool"][len(candidates):]
        timings = {**answer["timings_ms"], "rerank_only_ms": ranked["rerank_only_ms"]}
        if not prefer_conditions:
            return {"results": results[:top_k], "ranking": ranking, "timings_ms": timings}
        start = perf_counter()
        checked = condition_rank.rerank(
            query, results, lambda rid: adapter.read_loaded(state, rid)["dataset_response"], top_k
        )
        return {"results": checked["results"], "ranking": {**ranking, **checked["condition_policy"]},
                "timings_ms": {**timings, "condition_check_ms": (perf_counter() - start) * 1000}}

    def detail(self, record_id):
        with self.cv:
            resource = self.resources.get("bm25")
        if resource is None:
            raise DemoError("Hãy nạp BM25 hoặc Hybrid trước khi mở căn cứ.")
        adapter, state = resource
        with self.read_lock:
            if record_id not in state["consumer"].targets:
                raise KeyError(record_id)
            envelope = adapter.read_loaded(state, record_id)
            response = envelope["dataset_response"]
            if response["record_type"] == "table-retrieval.v1":
                row = speed_rank.distance_row(response["record"])
                if row:
                    _, rules = self.distance_catalog(adapter, state)
                    envelope["related_distance_rules"] = [rid for rid, owner in rules.items() if owner == row.owner]
            return envelope
