"""Worker adapter for the v10-candidate.4 consumer and retrieval pipeline."""
import json
import os
import time
from pathlib import Path
from fastapi import HTTPException

HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / "data_config.json").read_text("utf8"))


def initial():
    return {
        "demo_build": CONFIG["demo_build"],
        "retrieval_profile": "semantic-v5",
        "rerank_pool": int(__import__("os").environ.get("VTLS_RERANK_POOL",10)),
        "card_pool_per_channel": int(__import__("os").environ.get("VTLS_CARD_POOL_DEPTH",60)),
        "dataset_version": CONFIG["dataset_version"],
        "index_version": CONFIG["index_version"],
        "dense_version": CONFIG["dense_version"],
        "targets": CONFIG["targets"],
        "mapped_unique_ids": CONFIG["targets"],
        "snapshot": CONFIG["snapshot"],
        "experimental": True,
        "release_eligible": False,
        "applicability": CONFIG["applicability"],
        "origin": CONFIG["origin"],
        "sources": [
            {
                "source_id": s["source_id"],
                "law_id": s["law_id"],
                "title": s["title"],
                "indexed": s["expected_count"],
            }
            for s in CONFIG["sources"]
        ],
        "source_counts": {s["source_id"]: s["expected_count"] for s in CONFIG["sources"]},
        "law_counts": {s["law_id"]: s["expected_count"] for s in CONFIG["sources"]},
        "source_to_law": dict(CONFIG["source_to_law"]),
        "filter_law_ids": sorted(s["law_id"] for s in CONFIG["sources"]),
        "filter_record_types": list(CONFIG["record_types"]),
        "record_type_labels": dict(CONFIG["record_type_labels"]),
        "binding_origin": "pinned_expected; workers validate before ready",
        "modes": {
            m: {"phase": "loading", "message": "Đang kiểm SHA-256 và nạp worker v10."}
            for m in CONFIG["modes"]
        },
    }


class Service:
    def load_lane(self, mode):
        import demo

        if demo.active is None:
            demo.initialize(load_models=(mode != "bm25"))

    def ensure(self, mode):
        import demo

        if demo.active is None:
            demo.initialize(load_models=(mode != "bm25"))
        demo.ensure(mode)

    def status(self):
        import demo

        return {**initial(), **demo.status()} if demo.catalog or demo.failure else initial()

    def search(self, mode, payload):
        import candidate

        try:
            return candidate.search(candidate.Search(**payload))
        except HTTPException as exc:
            return {"_http_error": {"status": exc.status_code, "detail": exc.detail}}

    def detail(self, operation, rid, arg=None):
        self.ensure("bm25")
        import candidate
        import demo

        try:
            if operation == "record":
                return demo.read_record(rid)
            if operation == "source":
                return candidate.source(rid, arg)
            if operation == "original":
                locator, _, path = demo.resolve_proof(rid, arg)
                return {
                    "path": str(path),
                    "format": locator.get("format", ""),
                    "law": demo.active.mapping[rid]["law_id"],
                }
            if operation == "image":
                return demo.resolve_image(rid, arg)
            raise KeyError(operation)
        except HTTPException as exc:
            return {"_http_error": {"status": exc.status_code, "detail": exc.detail}}


class FixtureService:
    """Synthetic operation for testing the actual production deadline transport (TC-11)."""

    def load_lane(self, mode):
        pass

    def ensure(self, mode):
        pass

    def status(self):
        return {
            **initial(),
            "modes": {m: {"phase": "ready"} for m in CONFIG["modes"]},
            "fixture": True,
        }

    def search(self, mode, payload):
        folder = Path(os.environ["VTLS_TC11_DIR"])
        if payload["query"] == "__tc11_slow__":
            (folder / "victim.pid").write_text(str(os.getpid()), encoding="utf-8")
            time.sleep(40)
            (folder / "completed").write_text("unexpected completion", encoding="utf-8")
        return {
            "fixture": True,
            "pid": os.getpid(),
            "executed_mode": mode,
            "results": [],
            "answer": None,
            "state": "no_hits",
        }

    def detail(self, *args):
        return {}
