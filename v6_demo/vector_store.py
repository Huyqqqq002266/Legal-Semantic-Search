"""Read-only Qdrant runtime and operator seeding for the pinned v6 vector mapping."""
import argparse
from io import BytesIO
import json
import math
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

import numpy as np

from .backend import BINDINGS, HYBRID_ROOT, PINS, checked_archive, sha


COLLECTION = "vtls_subset_v6_handoff003_b940c193b28b"
DIM = 1024
KEYS = ("internal_doc_id", "record_id", "record_type", "unit_id", "content_sha256", "payload_sha256")


class VectorStoreError(RuntimeError):
    """The configured vector store cannot prove the pinned binding or return scores."""


def sealed_vectors(bm25_path, hybrid_path):
    """Check rank input independently of Torch, for seeding and smoke."""
    with checked_archive(bm25_path, "bm25") as bm25, checked_archive(hybrid_path, "hybrid") as hybrid:
        root = f"{HYBRID_ROOT}/dense_bge_m3"
        index = bm25.read("bm25/index_manifest.json")
        dataset = bm25.read("bm25/dataset/dataset_manifest.json")
        manifest = hybrid.read(f"{root}/dense_manifest.json")
        if (sha(index), sha(dataset), sha(manifest)) != tuple(
            PINS[key] for key in ("index_manifest_sha256", "dataset_manifest_sha256", "dense_manifest_sha256")
        ):
            raise VectorStoreError("SHA-256 manifest vector/dataset/index không khớp.")
        dense = json.loads(manifest)
        if any(dense[k] != PINS[k] for k in BINDINGS):
            raise VectorStoreError("Binding vector, dataset, index hoặc query không khớp.")
        raw_vectors = hybrid.read(f"{root}/embeddings.npy")
        raw_rows = hybrid.read(f"{root}/records.jsonl")
        if (sha(raw_vectors), sha(raw_rows)) != (
            dense["embeddings_npy_sha256"], dense["records_jsonl_sha256"]
        ):
            raise VectorStoreError("SHA-256 ma trận hoặc mapping vector không khớp.")
        mapping = [json.loads(line) for line in bm25.read("bm25/document_mapping.jsonl").splitlines()]
        rows = [json.loads(line) for line in raw_rows.splitlines()]
    vectors = np.load(BytesIO(raw_vectors), allow_pickle=False)
    count = PINS["targets"]
    if len(mapping) != count or len(rows) != count or len({r["record_id"] for r in rows}) != count:
        raise VectorStoreError("Số lượng ID vector không khớp hoặc có ID trùng.")
    if (vectors.shape != (count, DIM) or vectors.dtype != np.float32 or not np.isfinite(vectors).all()
            or not np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-4)):
        raise VectorStoreError("Shape, dtype, finiteness hoặc chuẩn L2 của vector không hợp lệ.")
    for i, (observed, expected) in enumerate(zip(rows, mapping, strict=True)):
        if (observed["internal_doc_id"] != i or any(observed[k] != expected[k] for k in KEYS)
                or sha(vectors[i].tobytes()) != observed["row_vector_sha256"]):
            raise VectorStoreError(f"Hàng vector/mapping không khớp tại index {i}.")
    return rows, vectors


class QdrantScores:
    """Provide exact Qdrant cosine scores in the row order expected by handoff-003."""

    def __init__(self, url, rows, vectors):
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or (
            parsed.username or parsed.password or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
        ):
            raise VectorStoreError("VTLS_QDRANT_URL phải là URL gốc HTTP(S) của Qdrant.")
        self.url = url.rstrip("/")
        self.endpoint = f"/collections/{COLLECTION}"
        self.vectors = vectors
        self.payloads = {}
        for row in rows:
            point = str(uuid5(NAMESPACE_URL, f'{PINS["dataset_version"]}/{PINS["index_version"]}/{row["record_id"]}'))
            self.payloads[point] = {
                **{key: row[key] for key in KEYS},
                "row_vector_sha256": row["row_vector_sha256"],
                "dense_manifest_sha256": PINS["dense_manifest_sha256"],
            }
        if len(self.payloads) != len(rows):
            raise VectorStoreError("Va chạm UUID của Qdrant.")

    def request(self, path, body=None, *, method=None):
        data = None if body is None else json.dumps(body, allow_nan=False).encode("utf-8")
        req = Request(self.url + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=10) as response:
                payload = json.load(response)
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            raise VectorStoreError(f"Qdrant không đáp ứng {req.get_method()} {path}: {exc}") from exc
        if payload.get("status") != "ok":
            raise VectorStoreError(f"Qdrant báo lỗi {req.method} {path}.")
        return payload["result"]

    def exists(self):
        return self.request(f"{self.endpoint}/exists")["exists"]

    def bound_payload(self, point, seen):
        point_id = point["id"]
        expected = self.payloads.get(point_id)
        if not expected or point_id in seen or point["payload"] != expected:
            raise VectorStoreError(f"Sai hoặc trùng binding record_id trong Qdrant tại point {point_id}.")
        seen.add(point_id)
        return expected["internal_doc_id"]

    def verify(self):
        info = self.request(self.endpoint)
        config = info["config"]["params"]["vectors"]
        if (config["size"], config["distance"]) != (DIM, "Cosine") or (
            self.request(f"{self.endpoint}/points/count", {"exact": True})["count"] != len(self.payloads)
        ):
            raise VectorStoreError("Collection Qdrant sai dimension/distance/count.")
        result = self.request(f"{self.endpoint}/points/scroll", {
            "limit": len(self.payloads), "with_payload": True, "with_vector": True,
        })
        seen = set()
        for point in result["points"]:
            i = self.bound_payload(point, seen)
            # Qdrant can normalize a cosine vector again at upload.
            observed = np.asarray(point["vector"], dtype=np.float32)
            if (observed.shape != (DIM,) or not np.isfinite(observed).all()
                    or not np.allclose(observed, self.vectors[i], rtol=0, atol=1e-6)):
                raise VectorStoreError(f"Giá trị vector Qdrant không khớp hàng đã niêm phong tại {i}.")
        if len(seen) != len(self.payloads) or result["next_page_offset"] is not None:
            raise VectorStoreError("Qdrant không cung cấp đúng toàn bộ các hàng đã ghim.")
        return {"collection": COLLECTION, "points": len(seen), "dimension": DIM, "distance": "Cosine"}

    def seed(self):
        if self.exists():
            return {**self.verify(), "created": False}
        self.request(self.endpoint, {"vectors": {"size": DIM, "distance": "Cosine"}}, method="PUT")
        points = [{"id": point, "payload": payload, "vector": self.vectors[payload["internal_doc_id"]].tolist()}
                  for point, payload in self.payloads.items()]
        self.request(f"{self.endpoint}/points?wait=true", {"points": points}, method="PUT")
        return {**self.verify(), "created": True}

    def __matmul__(self, query):
        result = self.request(f"{self.endpoint}/points/query", {
            "query": query.tolist(), "params": {"exact": True}, "limit": len(self.payloads), "with_payload": True,
        })
        scores = np.empty(len(self.payloads), dtype=np.float32)
        seen = set()
        for point in result["points"]:
            i = self.bound_payload(point, seen)
            if not math.isfinite(point["score"]):
                raise VectorStoreError(f"Điểm cosine Qdrant không hữu hạn ở hàng {i}.")
            scores[i] = point["score"]
        if len(seen) != len(self.payloads):
            raise VectorStoreError("Qdrant không trả đủ các hàng cần xếp hạng.")
        return scores


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("seed", "validate"))
    cli.add_argument("--bm25", type=Path, required=True)
    cli.add_argument("--hybrid", type=Path, required=True)
    cli.add_argument("--url", required=True)
    args = cli.parse_args()
    rows, vectors = sealed_vectors(args.bm25, args.hybrid)
    store = QdrantScores(args.url, rows, vectors)
    print(json.dumps(store.seed() if args.action == "seed" else store.verify()))


if __name__ == "__main__":
    main()
