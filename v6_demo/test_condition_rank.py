"""Regression tests for source-bound checks after the Cross-Encoder."""

from hashlib import sha256
from unittest import TestCase
from unittest.mock import Mock

from . import condition_rank as policy
from .backend import Service
from .test_speed_rank import table


def proof(text):
    return {"locator": {"page_start": 7}, "quote_sha256": sha256(text.encode()).hexdigest()}


def distance(rid, interval):
    response = table(rid, interval, "35")
    record = response["record"]
    record["source_original"] = ", ".join(policy.DRY)
    record["source_proof"] = [proof(record["source_original"])]
    for cell in record["cells"]:
        cell.update(source_slices=[proof(cell["text"])], source_pdf_sha256="fixture", extraction_id="fixture")
    return response


def penalty(rid, vehicles, action, original=None):
    title = f"Xử phạt người điều khiển {vehicles} vi phạm quy tắc giao thông đường bộ"
    text = original or action
    return {"record_id": rid, "record_type": "chunk.v1", "source_proofs": [proof(text)],
            "contexts": [{"field_name": "title", "text_original": title, "source_locator": [proof(title)]}],
            "record": {"text_original": text}}


class ConditionRankTests(TestCase):
    def setUp(self):
        self.records = {
            "exact": distance("exact", "V = 60"),
            "interval": distance("interval", "60 < V ≤ 80"),
            "next": distance("next", "80 < V ≤ 100"),
            "wet": {"record_id": "wet", "record_type": "source-retrieval.v1", "source_proofs": [proof("wet")],
                    "record": {"text_original": "Trời mưa phải giữ khoảng cách an toàn lớn hơn.",
                               "source_record": {"explicit_dependency_unit_id": "fixture", "own_source_locator": "p7"}}},
        }

    def rank(self, query, order, top_k=3):
        pool = [{"record_id": rid, "record_type": self.records[rid]["record_type"],
                 "rank": i, "rrf_rank": i, "score": -i}
                for i, rid in enumerate(order, 1)]
        return policy.rerank(query, pool, self.records.__getitem__, top_k)

    def test_before_cut_preserves_model_order_and_scores_except_promotion(self):
        result = self.rank("Khoảng cách ở đúng 60 km/h?", ["interval", "next", "exact"], 1)
        hit = result["results"][0]
        self.assertEqual((hit["record_id"], hit["rank_before_conditions"], hit["score"]), ("exact", 3, -3))
        self.assertEqual(hit["condition_check"]["status"], "unknown")
        self.assertEqual(hit["condition_check"]["reason"], "speed_matches_conditions_unconfirmed")
        trace = result["condition_policy"]["candidate_trace"]
        self.assertEqual([row["status"] for row in trace], ["conflict", "conflict", "unknown"])

    def test_open_closed_bounds_and_ambiguous_units(self):
        for text, expected in (("59 km/h", "exact"), ("60 km/h", "exact"), ("60,5 km/h", "interval"),
                               ("80 km/h", "interval"), ("81 km/h", "next"), ("80 m/s", "exact"),
                               ("80 km/h hoặc 81 km/h", "exact"), ("-80 km/h", "exact"),
                               ("≤ 80 km/h", "exact"), ("không phải 80 km/h", "exact")):
            with self.subTest(text=text):
                result = self.rank(f"Khoảng cách ở {text}?", ["exact", "interval", "next"])
                self.assertEqual(result["results"][0]["record_id"], expected)
        dry = self.rank(f"Khoảng cách ở 80 km/h, {', '.join(policy.DRY)}?", ["exact", "interval"])
        self.assertEqual(dry["results"][0]["condition_check"]["status"], "match")
        negated = ", ".join(policy.DRY).replace("đường thẳng", "không chạy trên đường thẳng")
        result = self.rank(f"Khoảng cách ở 80 km/h, {negated}?", ["exact", "interval"])
        self.assertEqual(result["results"][0]["condition_check"]["status"], "unknown")

    def test_weather_requires_a_matching_proven_exception(self):
        order = ["exact", "wet", "interval"]
        wet = self.rank("Trời mưa, khoảng cách ở 60 km/h?", order)
        self.assertEqual(wet["results"][0]["record_id"], "wet")
        self.assertTrue(wet["results"][0]["condition_check"]["evidence"])
        self.assertEqual(wet["results"][1]["condition_check"]["status"], "conflict")
        self.assertIsNone(self.rank("Trời không mưa, khoảng cách ở 60 km/h?", order)["condition_policy"]["change"])
        self.assertIsNone(self.rank("Có mưa hoặc không mưa, khoảng cách ở 60 km/h?",
                                    order)["condition_policy"]["change"])

    def test_no_promotion_without_cell_or_lead_proof(self):
        self.records["exact"]["record"]["cells"][0]["source_slices"] = []
        result = self.rank("Khoảng cách ở 60 km/h?", ["interval", "exact"])
        self.assertIsNone(result["condition_policy"]["change"])
        self.assertEqual(result["results"][1]["condition_check"]["status"], "unknown")

    def test_vehicle_matches_explicit_offender_heading_and_own_conduct(self):
        self.records["moto"] = penalty("moto", "xe mô tô, xe gắn máy", "Sử dụng còi")
        self.records["car"] = penalty("car", "xe ô tô", "Sử dụng còi")
        q = "Người lái ô tô bấm còi bị phạt như thế nào?"
        corrected = self.rank(q, ["moto", "car"])
        self.assertEqual(corrected["results"][0]["record_id"], "car")
        self.assertEqual(corrected["results"][1]["condition_check"]["status"], "conflict")
        self.assertIsNone(self.rank("Xe máy bấm còi bị phạt thế nào?", ["moto", "car"])["condition_policy"]["change"])
        self.assertIsNone(self.rank("Ô tô và xe mô tô bấm còi bị phạt thế nào?",
                                    ["moto", "car"])["condition_policy"]["change"])
        self.records["moto"]["contexts"][0]["source_locator"] = []
        self.assertIsNone(self.rank(q, ["moto", "car"])["condition_policy"]["change"])

    def test_priority_exception_does_not_infer_vehicle_or_duty(self):
        action = "Sử dụng còi, trừ các xe ưu tiên đang đi làm nhiệm vụ theo quy định."
        self.records["car"] = penalty("car", "xe ô tô", action)
        for detail, reason in (("xe ưu tiên đang làm nhiệm vụ", "source_vehicle_exception"),
                               ("xe ưu tiên", "no_supported_condition_comparison"),
                               ("xe ưu tiên không làm nhiệm vụ", "no_supported_condition_comparison")):
            result = self.rank(f"{detail} bấm còi bị phạt thế nào?", ["car"])
            self.assertEqual(result["results"][0]["condition_check"]["reason"], reason)
            self.assertIsNone(result["condition_policy"]["change"])

    def test_backend_gives_policy_the_full_pool_with_a_top_one_request(self):
        service = Service()
        adapter, hybrid = Mock(), Mock()
        service.resources["bm25"] = (adapter, {})
        fake = {"record_id": "unrelated", "record_type": "chunk.v1"}
        pool = [{**fake, "record_id": str(rank), "rank": rank, "rrf_rank": rank, "score": 30-rank}
                for rank in range(1, 12)]
        pool.append({**pool[-1], "record_id": "exact", "record_type": "table-retrieval.v1",
                     "rank": 12, "rrf_rank": 12, "score": 0.02})
        hybrid.search_hybrid_rrf.return_value = {"results": pool[:1], "rrf_top_pool": pool, "timings_ms": {}}
        hybrid.rerank_rrf_candidates.return_value = {"results": pool[:10], "rerank_only_ms": 2}
        adapter.read_loaded.return_value = {"dataset_response": self.records["exact"]}
        result = service.rank("hybrid_rerank", (hybrid, None, None, None), "Khoảng cách 60 km/h?", 1, True)
        self.assertEqual(hybrid.rerank_rrf_candidates.call_args.kwargs["top_k"], 10)
        self.assertEqual(result["results"][0]["record_id"], "exact")
        self.assertEqual(result["results"][0]["score"], 0.02)
        self.assertEqual(len(result["ranking"]["candidate_trace"]), 12)
