"""Focused tests for guided classification and evidence binding."""

from unittest import TestCase
from unittest.mock import patch

from . import public_rank
from .backend import DemoError, Service


class GuidedTests(TestCase):
    def test_missing_reranker_is_rejected_before_loading_dense(self):
        service = Service()
        with patch.dict("os.environ", {"VTLS_RERANKER_SNAPSHOT": "missing-cache-fixture"}):
            with patch.object(service, "ensure", side_effect=AssertionError("Dense must not be loaded")):
                with self.assertRaisesRegex(DemoError, "Thiếu cache"):
                    service.start("hybrid_rerank")

    def test_ambiguity_and_absent_source_do_not_offer_penalties(self):
        text = "Vượt đèn đỏ bị phạt bao nhiêu?"
        profile = public_rank.classify(text)
        self.assertEqual(public_rank.gate(text, profile, None)[0], "clarification")
        self.assertIsNone(public_rank.gate(text, profile, "car"))
        text = "Xe máy được chở tối đa bao nhiêu người?"
        self.assertEqual(public_rank.gate(text, public_rank.classify(text), "motorcycle")[0], "source_gap")

    def test_speed_difference_needs_two_labeled_values(self):
        first = public_rank.classify("Tôi chạy 61 km/h, giới hạn 50 km/h, bị phạt bao nhiêu?")
        second = public_rank.classify("Giới hạn 50 km/h, tôi chạy 61 km/h, bị phạt bao nhiêu?")
        self.assertEqual(first.excess, 11)
        self.assertEqual(second.excess, 11)
        self.assertIsNone(public_rank.classify("Từ 50 km/h đến 61 km/h bị phạt bao nhiêu?"))

    def test_required_read_uses_proved_parent_and_correct_vehicle(self):
        prefix = "168/2024/NĐ-CP > Điều 7 > Khoản 7"
        lead = "7. Phạt tiền từ 100 đồng đến 200 đồng:"
        quote = "c) Không chấp hành hiệu lệnh của đèn tín hiệu giao thông;"
        base = dict(record_id="fixture-carrier", record_type="chunk.v1",
                    source_id="fixture", law_id="168/2024/NĐ-CP", unit_id="fixture-owner",
                    citation_path=prefix + " > Điểm a", rank=2, score=0.5)
        parent = dict(unit_id="fixture-parent", unit=dict(text_original=lead), source_proofs=[{"fixture": True}])
        child = dict(unit_id="fixture-child", unit=dict(unit_id="fixture-child", parent_unit_id="fixture-parent",
                     text_original=quote, citation_path=prefix + " > Điểm c"), source_proofs=[{"fixture": True}])
        detail = dict(record={"text_original": "Trích đoạn của thẻ chứa (fixture)."},
                      required_read={"unit_reads": [child, parent]})
        query = "Xe máy vượt đèn đỏ bị phạt bao nhiêu?"
        profile = public_rank.classify(query)
        ranked, evidence, gate = public_rank.promote(query, profile, "motorcycle", [(base, detail)],
                                                     [base], "bm25", None, 3, None)
        self.assertIsNone(gate)
        self.assertEqual((ranked[0]["rank"], ranked[0]["base_rank"], ranked[0]["score"]), (1, 2, 0.5))
        self.assertEqual((evidence["unit_id"], evidence["quote"], evidence["lead_excerpt"]),
                         ("fixture-child", quote, lead))
        for vehicle, law in (("car", None), ("motorcycle", "36/2024/QH15")):
            self.assertEqual(public_rank.promote(query, profile, vehicle, [(base, detail)], [base],
                                                 "bm25", law, 3, None)[2][0], "source_gap")
        parent["source_proofs"] = []
        self.assertEqual(public_rank.promote(query, profile, "motorcycle", [(base, detail)], [base],
                                             "bm25", None, 3, None)[2][0], "source_gap")
