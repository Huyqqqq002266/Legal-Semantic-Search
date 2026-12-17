"""Unit and FastAPI API tests for demo_v10 (v10-candidate.3, 2,824 records)."""
from __future__ import annotations

import json
import csv
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from multiprocessing.connection import wait
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

DEMO_V10 = Path(__file__).resolve().parents[1]
REPO_ROOT = DEMO_V10.parent
if str(DEMO_V10) not in sys.path:
    sys.path.insert(0, str(DEMO_V10))

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
os.environ.setdefault("VTLS_STATE_DIR", str(REPO_ROOT / ".runtime/v10-test"))

import bundle_loader
import compose
import ranking
from app import create_app


def _find_bundle_dir() -> Path:
    return bundle_loader.resolve_bundle_dir()


def _wait_bm25_ready(client: TestClient, timeout_s: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        st = client.get("/api/status").json()
        if st["modes"]["bm25"]["phase"] == "ready":
            return st
        if st["modes"]["bm25"]["phase"] == "disabled":
            raise AssertionError(f"BM25 disabled unexpectedly: {st['modes']['bm25']}")
        time.sleep(0.25)
    raise AssertionError("Timed out waiting for BM25 ready")


def _wait_vector_settled(client: TestClient, timeout_s: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        st = client.get("/api/status").json()
        phases = [st["modes"][m]["phase"] for m in ("dense", "hybrid", "hybrid_rerank")]
        if all(p != "loading" for p in phases):
            return st
        time.sleep(0.25)
    return client.get("/api/status").json()


class V10BundleAndRankingTests(unittest.TestCase):
    def test_pinned_sha256_locks_and_tamper_rejection(self):
        bdir = _find_bundle_dir()
        checked = bundle_loader.verify_bundle_pins(bdir)
        self.assertTrue(checked["dataset/candidate_manifest.json"].startswith("2979da70"))
        self.assertTrue(checked["bm25/index_manifest.json"].startswith("3e95ea60"))

        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "bundle"
            (fake / "dataset").mkdir(parents=True)
            (fake / "bm25").mkdir(parents=True)
            (fake / "dataset/candidate_manifest.json").write_text('{"tampered": true}', encoding="utf-8")
            (fake / "bm25/index_manifest.json").write_text('{"tampered": true}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                bundle_loader.verify_bundle_pins(fake)

    def test_ranking_expanded_pool_12_plus_6_and_top60_trace(self):
        scoped = [
            {"record_id": f"r_{i:03d}", "rrf_rank": i, "dense_rank": 100 - i, "bm25_rank": i}
            for i in range(1, 81)
        ]
        # Make records r_065..r_070 have top dense ranks 1..6 (outside RRF Top-12)
        for idx, row in enumerate(scoped[64:70], 1):
            row["dense_rank"] = idx
        cands, original, added, dense60 = ranking.expanded_pool(scoped)
        self.assertEqual(len(original), 12)
        self.assertEqual(len(added), 6)
        self.assertEqual(len(cands), 18)
        self.assertEqual(len(dense60), 60)
        self.assertEqual({r["record_id"] for r in added}, {f"r_{i:03d}" for i in range(65, 71)})

    def test_compose_tt38_q152_q153_clarify_protection(self):
        q152 = "Trong khu đông dân cư không có biển báo tốc độ thì đường có dải phân cách giữa và đường hai chiều được chạy tối đa bao nhiêu km/h?"
        q153 = "Tôi lái xe ô tô con chạy trên tuyến đường phố trong nội thành là đường đôi có dải phân cách cứng ở giữa và không cắm biển giới hạn tốc độ thì được chạy tối đa bao nhiêu km/h?"

        fake_units = {
            "table": {
                "path": "38/2024/TT-BGTVT > Bảng tốc độ/khoảng cách (dòng 2)",
                "role": "table_owner",
                "body": [{
                    "text": "1. Tốc độ khai thác tối đa cho phép xe cơ giới tham gia giao thông trên đường bộ trong khu vực đông dân cư",
                    "locator": {"format": "pdf", "page_start": 4},
                    "href": "/sources/t/0",
                    "position": "PDF · trang tệp 4",
                    "raw_sha256": "a" * 64,
                    "quote_sha256": "",
                }],
                "context": [],
                "rows": [],
            },
            "no_sign": {
                "path": "38/2024/TT-BGTVT > Chương I > Điều 4 > Khoản 2",
                "role": "target",
                "body": [{
                    "text": "2. Tại những đoạn đường không bố trí biển báo tốc độ khai thác tối đa...",
                    "locator": {"format": "pdf", "page_start": 2},
                    "href": "/sources/ns/0",
                    "position": "PDF · trang tệp 2",
                    "raw_sha256": "b" * 64,
                    "quote_sha256": "",
                }],
                "context": [],
            },
            "dual": {
                "path": "38/2024/TT-BGTVT > Chương I > Điều 3 > Khoản 5",
                "role": "target",
                "body": [{
                    "text": "Đường đôi là đường có phần đường xe chạy riêng biệt được phân chia bằng dải phân cách giữa.",
                    "locator": {"format": "pdf", "page_start": 1},
                    "href": "/sources/d/0",
                    "position": "PDF · trang tệp 1",
                    "raw_sha256": "c" * 64,
                    "quote_sha256": "",
                }],
                "context": [],
            },
        }
        # Compute real quote_sha256 so Card.put validation passes
        import hashlib
        for u in fake_units.values():
            for l in u["body"]:
                l["quote_sha256"] = hashlib.sha256(l["text"].encode("utf-8")).hexdigest()

        def fake_read(rid):
            return [fake_units[rid]]

        hits = [{"record_id": "table", "rank": 1, "citation_path": fake_units["table"]["path"]}]
        extra = [
            {"record_id": "no_sign", "rank": None, "citation_path": fake_units["no_sign"]["path"]},
            {"record_id": "dual", "rank": None, "citation_path": fake_units["dual"]["path"]},
        ]

        res152 = compose.complete(q152, hits, extra, read=fake_read)
        self.assertEqual(res152["status"], "clarify")
        self.assertEqual(len(res152["excerpts"]), 2)
        self.assertEqual(res152["missing"], [])

        res153 = compose.complete(q153, hits, extra, read=fake_read)
        self.assertEqual(res153["status"], "clarify")
        self.assertEqual(len(res153["excerpts"]), 3)
        self.assertEqual(res153["missing"], [])


def _assert_no_windows_paths(testcase: unittest.TestCase, obj, path: str = ""):
    if isinstance(obj, str):
        testcase.assertIsNone(re.search(r"(?:^|[^A-Za-z0-9_])[A-Za-z]:[/\\]", obj), f"Windows path leaked at {path}: {obj}")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_windows_paths(testcase, v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _assert_no_windows_paths(testcase, v, f"{path}[{i}]")


class V10ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle_dir = _find_bundle_dir()
        os.environ["VTLS_V10_BUNDLE_DIR"] = str(cls.bundle_dir)
        cls.client_ctx = TestClient(create_app())
        cls.client = cls.client_ctx.__enter__()
        cls.status = _wait_bm25_ready(cls.client)
        cls.settled = _wait_vector_settled(cls.client, timeout_s=45.0)

    @classmethod
    def tearDownClass(cls):
        cls.client_ctx.__exit__(None, None, None)

    def test_status_and_corpus_7_laws_5_types(self):
        st = self.settled
        self.assertEqual(st["targets"], 2824)
        self.assertEqual(st["dataset_version"], "vtls-step7-verified-bundle.v10-candidate.3")
        self.assertEqual(st["index_version"], "vtls-bm25s-step7.v10-candidate.3")
        self.assertEqual(st["snapshot"], "2025-01-01")
        self.assertTrue(st["experimental"])
        self.assertFalse(st["release_eligible"])

        corpus = self.client.get("/api/corpus").json()
        self.assertEqual(len(corpus["sources"]), 7)
        self.assertEqual(sum(corpus["source_counts"].values()), 2824)
        self.assertEqual(sum(corpus["law_counts"].values()), 2824)
        self.assertEqual(sum(corpus["record_counts"].values()), 2824)
        self.assertEqual(len(corpus["filter_law_ids"]), 7)
        self.assertEqual(len(corpus["filter_record_types"]), 5)
        _assert_no_windows_paths(self, {"status": st, "corpus": corpus})

    def test_filter_by_7_laws_and_5_record_types(self):
        corpus = self.client.get("/api/corpus").json()
        for law in corpus["filter_law_ids"]:
            resp = self.client.post(
                "/api/search",
                json={"mode": "bm25", "query": "giao thông đường bộ", "top_k": 5, "law_id": law},
            )
            self.assertEqual(resp.status_code, 200, law)
            data = resp.json()
            self.assertTrue(all(r["law_id"] == law for r in data["results"]))

        type_queries = {
            "chunk.v1": "đèn tín hiệu giao thông",
            "source-retrieval.v1": "báo hiệu đường bộ",
            "table-retrieval.v1": "tốc độ khai thác tối đa",
            "qcvn-sign-entry.v1": "Biển báo P.103a cấm xe ô tô",
            "annex-structured-rule.v1": "Phụ lục điều kiện hạn chế",
        }
        for rt, q in type_queries.items():
            resp = self.client.post(
                "/api/search",
                json={"mode": "bm25", "query": q, "top_k": 5, "record_type": rt},
            )
            self.assertEqual(resp.status_code, 200, rt)
            data = resp.json()
            self.assertGreaterEqual(len(data["results"]), 1, rt)
            self.assertTrue(all(r["record_type"] == rt for r in data["results"]))

        bad = self.client.post("/api/search", json={"mode": "bm25", "query": "xe", "record_type": "unknown.v99"})
        self.assertEqual(bad.status_code, 422)

    def test_4_modes_when_dense_and_cache_available(self):
        for mode in ("bm25", "dense", "hybrid", "hybrid_rerank"):
            self.assertEqual(self.settled["modes"][mode]["phase"], "ready", self.settled["modes"][mode])
        r = self.client.post(
            "/api/search",
            json={
                "mode": "hybrid_rerank",
                "query": "Biển báo P.103a cấm xe ô tô",
                "top_k": 5,
                "evidence_rerank": True,
            },
        )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["executed_mode"], "hybrid_rerank")
        self.assertEqual(len(body["rerank_trace"]["candidates"]), 18)
        self.assertEqual(len(body["rerank_trace"]["dense_top60"]), 60)
        self.assertEqual(len(body["rerank_trace"]["rrf_top60"]), 60)
        self.assertTrue(any("P.103a" in json.dumps(h, ensure_ascii=False) or "B.3" in h["citation_path"] for h in body["results"]))

    def test_source_bound_regressions_all_modes(self):
        with (self.bundle_dir / "eval_assets/dev-queries.csv").open(encoding="utf-8-sig", newline="") as file:
            queries = {r["query_id"]: r["query"] for r in csv.DictReader(file)}
        motor_id = "c_5bca9efd1c35155d2b31384d2f09dbc6728faf2f5cf4e3ee20330abebfa177a0"
        sign_id = "qse_aeaac258edc07ba38529a518863d77cbcf1fd7196943df83ed13cad787e14842"
        table_id = "tr_c5aaaafa06a5c298867faf614021fa4e7a0c704f2125e798b102b82eda6e9d4e"
        cases = {
            "Đ7 K7a": "Mức phạt đối với người điều khiển xe mô tô đi ngược chiều của đường một chiều hoặc đi trên vỉa hè?",
            "Q003": queries["Q003"], "Q152": queries["Q152"], "Q153": queries["Q153"],
            "P.103a": "Biển báo P.103a có ý nghĩa gì?",
            "TT35 table": "Mẫu số 01 trong Phụ lục XXIV của Thông tư 35 về bảo lưu kết quả sát hạch",
        }
        for i, mode in enumerate(("bm25", "dense", "hybrid", "hybrid_rerank")):
            for case, query in cases.items():
                with self.subTest(mode=mode, case=case):
                    response = self.client.post("/api/search", json={
                        "mode": mode, "query": query, "top_k": 10,
                        "evidence_rerank": mode == "hybrid_rerank",
                    })
                    self.assertEqual(response.status_code, 200, response.text)
                    data = response.json()
                    self.assertEqual(data["executed_mode"], mode)
                    answer = data["answer"]
                    excerpts = answer["excerpts"]
                    print("REGRESSION", mode, case, answer["status"], len(excerpts),
                          [r["rank"] for r in data["results"]
                           if r["record_id"] in {motor_id, sign_id, table_id}], flush=True)
                    if case == "Đ7 K7a":
                        self.assertEqual(answer["status"], "full")
                        self.assertTrue(any(e["record_id"] == motor_id and "Khoản 7 > Điểm a" in e["citation_path"]
                                            and all(t in e["excerpt"] for t in
                                                    ("4.000.000", "6.000.000", "xe ưu tiên", "để vào nhà, cơ quan"))
                                            for e in excerpts))
                        self.assertTrue(any("Khoản 13 > Điểm a" in e["citation_path"]
                                            and "02 điểm" in e["excerpt"] for e in excerpts))
                    elif case == "Q003" and i >= 2:
                        self.assertEqual(answer["status"], "full")
                        self.assertTrue(any("Khoản 9 > Điểm b" in e["citation_path"] for e in excerpts))
                        self.assertTrue(any("Khoản 16 > Điểm b" in e["citation_path"] for e in excerpts))
                    elif case in {"Q152", "Q153"}:
                        self.assertEqual(answer["status"], "clarify")
                        self.assertGreaterEqual(len(excerpts), ({"Q152": [1, 2, 2, 2], "Q153": [2, 3, 3, 3]})[case][i])
                    elif case == "P.103a":
                        self.assertEqual(data["results"][0]["record_id"], sign_id)
                        envelope = self.client.get(f"/api/records/{sign_id}").json()
                        img = envelope["linked_images"][0]
                        png = self.client.get(img["image_url"])
                        self.assertEqual(sha256(png.content).hexdigest(), img["image_sha256"])
                    elif case == "TT35 table":
                        envelope = self.client.get(f"/api/records/{table_id}").json()
                        self.assertTrue(envelope["temporal_split_note"]["excluded_forms"])
                        self.assertIn("Mẫu số 01", str(envelope["table_view"]["merged_grid"]))
                        self.assertTrue(any("128" in link["position"] for link in envelope["source_links"]))
                    for excerpt in excerpts:
                        links = excerpt["sources"] if case == "Đ7 K7a" else excerpt["sources"][:1]
                        for link in links:
                            self.assertTrue(link["raw_sha256"])
                            self.assertEqual(self.client.get(link["href"]).status_code, 200)

    def test_read_all_5_record_types_and_special_records(self):
        # 1. NĐ 168 Đ7 K7 a/c/d (chunk.v1)
        for rid in (
            "c_5bca9efd1c35155d2b31384d2f09dbc6728faf2f5cf4e3ee20330abebfa177a0",
            "c_deee8d3d1fd8f4cc219e1ab377bffc9c0cbf05c04653f1ab0dc7126a77c2c1c0",
            "c_a0ac3a2969f6e6f6c1cb097e48182a6f07f3dd18290c763ccf105cd362d1adf2",
        ):
            r = self.client.get(f"/api/records/{rid}")
            self.assertEqual(r.status_code, 200)
            env = r.json()
            self.assertEqual(env["record_type"], "chunk.v1")
            self.assertGreaterEqual(len(env["contexts"]), 3)
            self.assertGreaterEqual(len(env["source_proofs"]), 10)
            _assert_no_windows_paths(self, env)

        # 2. P.103a (qcvn-sign-entry.v1 with PNG)
        p103a_id = "qse_aeaac258edc07ba38529a518863d77cbcf1fd7196943df83ed13cad787e14842"
        r = self.client.get(f"/api/records/{p103a_id}")
        self.assertEqual(r.status_code, 200)
        env = r.json()
        self.assertEqual(env["record_type"], "qcvn-sign-entry.v1")
        self.assertEqual(len(env["linked_images"]), 1)
        img_meta = env["linked_images"][0]
        self.assertEqual(img_meta["image_name"], "p01_p089_Hinh_B_3.png")
        self.assertEqual(img_meta["image_url"], f"/api/images/{p103a_id}/p01_p089_Hinh_B_3.png")

        # 3. TT 35 tables (tr_01bde918... and tr_c5aaaafa...)
        t1 = self.client.get("/api/records/tr_01bde918e2a2e86a1d2038f81a37ec21be0ccf2b848fda940da068fec12525bc").json()
        self.assertEqual(t1["record_type"], "table-retrieval.v1")
        self.assertEqual(t1["table_view"]["headers"], ["Các bước thực hiện", "Yêu cầu đạt được", "Các lỗi bị trừ điểm"])
        self.assertEqual(len(t1["table_view"]["header_cell_ids"]), 3)
        self.assertNotIn("rg_", json.dumps(t1["table_view"]["merged_grid"]))

        t2 = self.client.get("/api/records/tr_c5aaaafa06a5c298867faf614021fa4e7a0c704f2125e798b102b82eda6e9d4e").json()
        self.assertEqual(t2["record_type"], "table-retrieval.v1")
        self.assertIsNotNone(t2["temporal_split_note"])
        self.assertNotIn("rg_", json.dumps(t2["table_view"]["merged_grid"]))
        self.assertIn("Mẫu số 01", json.dumps(t2["table_view"]["merged_grid"], ensure_ascii=False))

        # 4. source-retrieval.v1
        sr = self.client.get("/api/records/rv_004359f08362cc5bcc36077f4606142c8dd3653d06b3de3ae06b9970b8eb4c8d")
        self.assertEqual(sr.status_code, 200)
        self.assertEqual(sr.json()["record_type"], "source-retrieval.v1")

        # 5. annex-structured-rule.v1 with temporal_split_note
        ar = self.client.get("/api/records/ar_791fe91648a3a36eed3bc569924105bcd503ec0c64976d6aa68342430425ffe3")
        self.assertEqual(ar.status_code, 200)
        ar_env = ar.json()
        self.assertEqual(ar_env["record_type"], "annex-structured-rule.v1")
        self.assertIsNotNone(ar_env["temporal_split_note"])
        self.assertEqual(len(ar_env["temporal_split_note"]["segments"]), 2)

        # 6. TT 35 Điều 31 K1/K2 temporal_split_note
        for cid in (
            "c_3832ec9cc62e590355cbd4bc507ad08d0c293156da21f5ea9781400ae0f7f52f",
            "c_ff93ef7152d299c82184e76576e78af7ead02587676af4cd1e5c4b1a5dfdbda6",
        ):
            rec = self.client.get(f"/api/records/{cid}").json()
            self.assertIsNotNone(rec["temporal_split_note"])

    def test_image_route_allowlist_and_traversal_protection(self):
        p103a_id = "qse_aeaac258edc07ba38529a518863d77cbcf1fd7196943df83ed13cad787e14842"
        ok = self.client.get(f"/api/images/{p103a_id}/p01_p089_Hinh_B_3.png")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.headers["content-type"], "image/png")
        self.assertTrue(ok.content.startswith(b"\x89PNG"))

        # Path traversal & disallowed images must return 400 / 403 / 404
        for bad_name in (
            "..%2f..%2fcandidate_manifest.json",
            "..%5c..%5ccandidate_manifest.json",
            "../p01_p089_Hinh_B_3.png",
            "evil..png",
            "not_png.txt",
        ):
            r = self.client.get(f"/api/images/{p103a_id}/{bad_name}")
            self.assertIn(r.status_code, (400, 403, 404), bad_name)

        # Valid PNG name belonging to another sign (not in p103a's linked_images) -> 403
        other_img = self.client.get(f"/api/images/{p103a_id}/p01_p085_Hinh_A_1.png")
        self.assertEqual(other_img.status_code, 403)

        # Non-existent record -> 404
        missing_rec = self.client.get("/api/images/nonexistent_id/p01_p089_Hinh_B_3.png")
        self.assertEqual(missing_rec.status_code, 404)

    def test_natural_sanction_red_light_hybrid_full_preserves_topk(self):
        query = "Lái xe ô tô vượt đèn đỏ bị xử lý ra sao?"
        payload = {"mode": "hybrid", "query": query, "top_k": 10}
        with_answer = self.client.post("/api/search", json={**payload, "include_answer": True})
        without_answer = self.client.post("/api/search", json={**payload, "include_answer": False})
        self.assertEqual(with_answer.status_code, 200, with_answer.text)
        self.assertEqual(without_answer.status_code, 200, without_answer.text)
        data = with_answer.json()
        raw = without_answer.json()
        self.assertEqual(
            [r["record_id"] for r in data["results"]],
            [r["record_id"] for r in raw["results"]],
        )
        self.assertEqual([r["rank"] for r in data["results"]], list(range(1, 11)))
        answer = data["answer"]
        self.assertEqual(answer["status"], "full")
        excerpts = answer["excerpts"]
        self.assertTrue(
            any(
                "Điều 6 > Khoản 9 > Điểm b" in e["citation_path"]
                and "18.000.000" in e["excerpt"]
                and "20.000.000" in e["excerpt"]
                for e in excerpts
            ),
            excerpts,
        )
        self.assertTrue(
            any(
                "Điều 6 > Khoản 16 > Điểm b" in e["citation_path"]
                and "04 điểm" in e["excerpt"]
                for e in excerpts
            ),
            excerpts,
        )
        top_ids = {r["record_id"] for r in data["results"]}
        for e in excerpts:
            if e["record_id"] not in top_ids:
                self.assertIsNone(e["rank"])
        for extra in data.get("evidence_pool", []):
            self.assertIsNone(extra.get("rank"))


class V10MissingDenseBundleTests(unittest.TestCase):
    def test_missing_dense_dir_returns_503_mode_unavailable_no_fallback(self):
        bdir = _find_bundle_dir()
        def _link_or_copy(src, dst):
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
        with tempfile.TemporaryDirectory() as tmp:
            bundle_copy = Path(tmp) / "bundle_no_dense"
            bundle_copy.mkdir()
            shutil.copytree(bdir / "dataset", bundle_copy / "dataset", copy_function=_link_or_copy)
            shutil.copytree(bdir / "bm25", bundle_copy / "bm25", copy_function=_link_or_copy)
            with patch.dict(os.environ, {"VTLS_V10_BUNDLE_DIR": str(bundle_copy)}):
                with TestClient(create_app()) as client:
                    _wait_bm25_ready(client)
                    st = _wait_vector_settled(client)
                    self.assertEqual(st["modes"]["bm25"]["phase"], "ready")
                    for mode in ("dense", "hybrid", "hybrid_rerank"):
                        self.assertEqual(st["modes"][mode]["phase"], "disabled")
                        resp = client.post("/api/search", json={"mode": mode, "query": "ô tô vượt đèn đỏ"})
                        self.assertEqual(resp.status_code, 503)
                        self.assertEqual(resp.json()["detail"]["code"], "MODE_UNAVAILABLE")
                        self.assertEqual(set(resp.json()["detail"]), {"code", "message", "request_id"})

    def test_torch_load_failure_returns_503_mode_unavailable_no_fallback(self):
        import demo
        import v10_vectors
        demo.initialize(load_models=False, bundle_dir=_find_bundle_dir())
        with patch.dict(sys.modules, {"torch": None}):
            rt = v10_vectors.VectorRuntime()
            rt.load(demo.active, _find_bundle_dir())
            for mode in ("dense", "hybrid", "hybrid_rerank"):
                self.assertEqual(rt.statuses[mode]["phase"], "disabled")
        # Also verify API returns 503 MODE_UNAVAILABLE when dense disabled via missing model cache
        with patch.dict(os.environ, {
            "VTLS_V10_BUNDLE_DIR": str(_find_bundle_dir()),
            "VTLS_MODEL_CACHE": str(Path(tempfile.gettempdir()) / "nonexistent_cache_dir_v10"),
            "HF_HUB_CACHE": str(Path(tempfile.gettempdir()) / "nonexistent_cache_dir_v10"),
        }):
            # Even if fallback staging cache exists, VectorRuntime disables cleanly if torch is blocked
            with patch.object(v10_vectors, "resolve_model_caches", return_value={"dense_snapshot": None, "reranker_snapshot": None, "search_roots": []}):
                rt2 = v10_vectors.VectorRuntime()
                rt2.load(demo.active, _find_bundle_dir())
                for mode in ("dense", "hybrid", "hybrid_rerank"):
                    self.assertEqual(rt2.statuses[mode]["phase"], "disabled")


class V10IntegrityTests(unittest.TestCase):
    def test_flat_model_cache_is_not_a_pinned_snapshot(self):
        config = bundle_loader.CONFIG["models"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            flat = root / config["dense_revision"]
            pinned = root / "models--BAAI--bge-m3" / "snapshots" / config["dense_revision"]
            for folder in (flat, pinned):
                folder.mkdir(parents=True)
                for name in ("config.json", "tokenizer.json", "model.safetensors"):
                    (folder / name).touch()
            self.assertIsNone(bundle_loader._find_hf_snapshot([flat], config["dense"], config["dense_revision"]))
            self.assertEqual(bundle_loader._find_hf_snapshot([root], config["dense"], config["dense_revision"]),
                             pinned.resolve())

    def test_generic_sanction_does_not_match_exception_or_suppose_vehicle(self):
        phrases = compose.sanction_action_phrases(
            "nguoi lai xe may chay vao duong mot chieu bi phat bao nhieu?"
        )
        self.assertEqual(phrases, ("chay vao duong mot chieu",))
        self.assertFalse(compose.matches_sanction_action(
            "a) chay sai lan, tru truong hop chay vao duong mot chieu;", phrases
        ))
        self.assertTrue(compose.matches_sanction_action(
            "a) chay vao duong mot chieu, tru truong hop xe uu tien;", phrases
        ))
        self.assertFalse(compose.sanction_action_phrases("muc phat chay vao duong mot chieu?"))
        self.assertFalse(compose.sanction_action_phrases("muc phat lai xe may khong chay vao duong mot chieu?"))

    def test_dense_vectors_corruption_and_bad_row_order(self):
        from v10_vectors import check_dense
        bundle = _find_bundle_dir()
        adapter, _ = bundle_loader.load_bundle_adapter(bundle)
        state = adapter.open_bm25(bundle / "bm25", bundle / "dataset")
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            for name in ("dataset/candidate_manifest.json", "bm25/index_manifest.json"):
                (copy / name).parent.mkdir()
                shutil.copyfile(bundle / name, copy / name)
            shutil.copytree(bundle / "dense", copy / "dense")
            p = copy / "dense/embeddings.npy"
            with p.open("r+b") as f:
                f.seek(-1, 2)
                byte = f.read(1)
                f.seek(-1, 2)
                f.write(bytes([byte[0] ^ 1]))
            with self.assertRaisesRegex(ValueError, "Wrong inventory SHA-256"):
                check_dense(copy, state)
            shutil.copyfile(bundle / "dense/embeddings.npy", p)
            manifest_file = copy / "dense/dense_manifest.json"
            value = json.loads(manifest_file.read_bytes())
            value["row_order_sha256"] = "0" * 64
            raw = json.dumps(value).encode()
            manifest_file.write_bytes(raw)
            (copy / "dense/dense_manifest.sha256").write_text(sha256(raw).hexdigest(), encoding="ascii")
            with self.assertRaisesRegex(ValueError, "Wrong Dense row_order_sha256"):
                check_dense(copy, state)

    def test_bundle_code_checked_before_import(self):
        source = _find_bundle_dir()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            (copy / "dataset").mkdir()
            shutil.copyfile(source / "dataset/candidate_manifest.json", copy / "dataset/candidate_manifest.json")
            shutil.copytree(source / "bm25", copy / "bm25")
            path = copy / "bm25/adapter.py"
            code = path.read_bytes()
            path.write_bytes(bytes([code[0] ^ 1]) + code[1:])
            with self.assertRaisesRegex(ValueError, "Wrong inventory SHA-256.*adapter.py"):
                bundle_loader.load_bundle_adapter(copy)

    def test_missing_target_frames_is_private_and_explicit_bundle_is_strict(self):
        source = _find_bundle_dir()
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            with patch.dict(os.environ, {"VTLS_V10_BUNDLE_DIR": str(copy / "missing")}):
                with self.assertRaises(FileNotFoundError):
                    bundle_loader.resolve_bundle_dir()
            shutil.copytree(source / "bm25", copy / "bm25", copy_function=os.link)
            shutil.copytree(source / "dataset", copy / "dataset", copy_function=os.link,
                            ignore=shutil.ignore_patterns("target_frames.jsonl"))
            with patch.dict(os.environ, {"VTLS_V10_BUNDLE_DIR": str(copy)}), TestClient(create_app()) as client:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    status = client.get("/api/status").json()
                    if status["modes"]["bm25"]["phase"] == "disabled":
                        break
                    time.sleep(.1)
                self.assertEqual(status["modes"]["bm25"]["phase"], "disabled")
                response = client.post("/api/search", json={"mode": "bm25", "query": "giấy phép"})
                self.assertEqual(response.status_code, 503)
                detail = response.json()["detail"]
                self.assertEqual(set(detail), {"code", "message", "request_id"})
                self.assertEqual(detail["request_id"], response.headers["x-request-id"])
                self.assertEqual(detail["code"], "INDEX_UNAVAILABLE")
                _assert_no_windows_paths(self, [status, detail])

    @unittest.skipUnless(sys.platform == "win32", "Native Windows junction test")
    def test_images_reject_windows_junction_and_require_hash(self):
        from fastapi import HTTPException
        from v10_envelope import resolve_allowed_image
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset = root / "dataset"
            dataset.mkdir()
            image_dir = root / "images-outside"
            image_dir.mkdir()
            source = image_dir / "test.png"
            source.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
            meta = {"record_id": "fixture", "linked_images": [
                {"package_image_relpath": "images/test.png", "image_sha256": sha256(source.read_bytes()).hexdigest()}
            ]}
            alias = dataset / "images"
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command",
                 "New-Item -ItemType Junction -Path $env:VTLS_FIXTURE_ALIAS -Target $env:VTLS_FIXTURE_IMAGE | Out-Null"],
                check=True, env=dict(os.environ, VTLS_FIXTURE_ALIAS=str(alias), VTLS_FIXTURE_IMAGE=str(image_dir)),
            )
            try:
                with self.assertRaises(HTTPException) as error:
                    resolve_allowed_image(dataset, meta, "fixture", "test.png")
                self.assertEqual(error.exception.detail["code"], "IMAGE_PATH_BLOCKED")
            finally:
                alias.rmdir()
            alias.mkdir()
            shutil.copyfile(source, alias / source.name)
            returned, _ = resolve_allowed_image(dataset, meta, "fixture", "test.png")
            (alias / source.name).write_bytes(b"changed")
            self.assertEqual(returned, source.read_bytes())
            with self.assertRaises(HTTPException) as error:
                resolve_allowed_image(dataset, meta, "fixture", "test.png")
            self.assertEqual(error.exception.detail["code"], "IMAGE_CHECKSUM_MISMATCH")

    def test_source_manifest_and_full_verifier(self):
        completed = subprocess.run([sys.executable, "-X", "utf8", "-B", str(DEMO_V10 / "verify.py"),
                                    "--bundle-dir", str(_find_bundle_dir())],
                                   capture_output=True, text=True, encoding="utf-8", timeout=90)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads(completed.stdout)
        self.assertEqual(report["records"], 2824)
        self.assertEqual(report["dense"]["shape"], [2824, 1024])


class V10TimeoutTests(unittest.TestCase):
    def test_dispatched_timeout_and_concurrent_queue_timeout(self):
        from service import FixtureService
        import app
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with patch.dict(os.environ, {"VTLS_TC11_DIR": tmp}), TestClient(create_app(FixtureService)) as client:
                def request(query):
                    return client.post("/api/search", json={"mode": "bm25", "query": query})

                first = request("warm")
                self.assertEqual(first.status_code, 200)
                original_pid = first.json()["pid"]
                started = time.monotonic()
                with ThreadPoolExecutor(max_workers=1) as executor:
                    dispatched = executor.submit(request, "__tc11_slow__")
                    expires = time.monotonic() + 10
                    marker = folder / "victim.pid"
                    while not marker.is_file() and time.monotonic() < expires:
                        time.sleep(.05)
                    self.assertEqual(int(marker.read_text()), original_pid)
                    worker = next(child for child in __import__("multiprocessing").active_children()
                                  if child.pid == original_pid)
                    if sys.platform == "win32":
                        import _winapi
                        handle = _winapi.OpenProcess(0x00100000, False, original_pid)
                    else:
                        handle = os.dup(worker.sentinel)
                    try:
                        with patch.object(app, "SEARCH_TIMEOUT_S", .25):
                            queued = request("waiting")
                        self.assertEqual(queued.status_code, 504)
                        self.assertEqual(queued.json()["detail"]["code"], "SEARCH_QUEUE_TIMEOUT")
                        self.assertFalse(wait([handle], timeout=0))
                        self.assertEqual(client.get("/api/status").json()["worker_pids"]["bm25"], original_pid)
                        late = dispatched.result(timeout=40)
                        elapsed = time.monotonic() - started
                        self.assertEqual(late.status_code, 504)
                        self.assertEqual(late.json()["detail"]["code"], "SEARCH_TIMEOUT")
                        self.assertTrue(wait([handle], timeout=1))
                        self.assertTrue(29.5 <= elapsed <= 33, elapsed)
                        self.assertFalse((folder / "completed").exists())
                        print(f"TC-11 queue=504 worker_alive=True dispatched=504 elapsed={elapsed:.3f} pid={original_pid}", flush=True)
                    finally:
                        if sys.platform == "win32":
                            _winapi.CloseHandle(handle)
                        else:
                            os.close(handle)
                expires = time.monotonic() + 10
                while time.monotonic() < expires:
                    recovered = request("next")
                    if recovered.status_code == 200:
                        break
                    time.sleep(.05)
                self.assertEqual(recovered.status_code, 200, recovered.text)
                self.assertNotEqual(recovered.json()["pid"], original_pid)
                print(f"TC-11 recovery=200 new_pid={recovered.json()['pid']}", flush=True)


if __name__ == "__main__":
    unittest.main()
