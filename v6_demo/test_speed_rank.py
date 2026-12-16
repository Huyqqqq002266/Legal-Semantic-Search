"""Focused tests for the distance policy and its no-change paths."""
from unittest import TestCase

from . import speed_rank


def table(record_id, speed, metres, *, owner="distance-a", header="Khoảng cách an toàn (m)"):
    texts = ("Tốc độ lưu hành (V km/h)", header, speed, metres)
    cells = [
        {"row": index // 2, "column": index % 2, "table_id": "distance-table",
         "cell_id": str(index), "text": text, "source_slices": [{"page": 7}]}
        for index, text in enumerate(texts)
    ]
    return {"record_id": record_id, "record_type": "table-retrieval.v1",
            "record": {"owner_unit_id": owner, "source_proof": ["span"], "cells": cells,
                       "rows": [{"owner_unit_id": owner, "table_id": "distance-table",
                                 "row": 1, "source_cell_ids": [cell["cell_id"] for cell in cells]}]}}


def rule(record_id, owner):
    return {"record_id": record_id, "record_type": "source-retrieval.v1", "source_proofs": ["span"],
            "record": {"text_original": "Trời mưa phải điều chỉnh khoảng cách an toàn lớn hơn.",
                       "source_record": {"explicit_dependency_unit_id": owner, "own_source_locator": "page 7"}}}


class SpeedRankTests(TestCase):
    def setUp(self):
        self.catalog = speed_rank.build_catalog([
            table("exact", "V = 60", "35"),
            table("interval", "60 < V ≤ 80", "55"),
            table("next", "80 < V <= 100", "70"),
            table("speed-limit", "V = 59", "90", header="Tốc độ tối đa (km/h)"),
            rule("adverse", "distance-a"), rule("unrelated-rule", "another-owner"),
        ])
        pool = [{"record_id": rid, "rank": rank, "rrf_rank": rank, "score": 0.03 / rank}
                for rank, rid in enumerate(["adverse", "interval", "exact", "next", "other"], 1)]
        self.answer = {"results": pool[:3], "rrf_top_pool": pool}

    def order(self, query):
        return speed_rank.rerank(query, self.answer, self.catalog, 3)

    def test_exact_and_stable_permutation(self):
        ranked = self.order("Ở tốc độ đúng 60 km/h cần cách xe trước ít nhất bao nhiêu mét?")
        self.assertEqual([r["record_id"] for r in ranked["results"]], ["exact", "adverse", "interval"])
        self.assertEqual(ranked["results"][0], dict(self.answer["results"][2], rank=1))
        self.assertEqual(self.answer["results"][2]["rank"], 3)

    def test_boundaries_and_decimal(self):
        for speed, record_id in [("59", "adverse"), ("60", "exact"), ("60,5", "interval"),
                                 ("61", "interval"), ("80", "interval"), ("81", "next")]:
            with self.subTest(speed=speed):
                answer = self.order(f"Khoảng cách an toàn ở tốc độ {speed} km/h?")
                self.assertEqual(answer["results"][0]["record_id"], record_id)
        self.assertEqual(self.order("Khoảng cách an toàn ở 59 km/h?")["ranking"]["reason"],
                         "no_matching_speed_row")

    def test_adverse_rule_uses_dependency_and_respects_negation(self):
        answer = self.order("Trời mưa, ở 60 km/h cần cách xe phía trước bao nhiêu mét?")
        self.assertEqual(answer["ranking"]["record_id"], "adverse")
        self.assertEqual(answer["ranking"]["reason"], "adverse_condition_rule")
        self.assertEqual(self.order("Trời không mưa, khoảng cách an toàn ở 60 km/h?")["ranking"]["record_id"],
                         "exact")
        self.assertEqual(set(self.catalog[1]), {"adverse"})

    def test_unrelated_or_ambiguous_keeps_input(self):
        for query in [
            "Chạy 81 km/h thì khoảng cách an toàn khác lúc chạy 80 thế nào?",
            "Khoảng cách ở 60 km/h và 81 km/h?",
            "Khoảng cách khi chạy từ 59 đến 61 km/h?",
            "Khoảng cách khi chạy khoảng 60 km/h?",
            "Ở 60 km/h vượt đèn đỏ bị xử phạt thế nào?",
        ]:
            with self.subTest(query=query):
                self.assertEqual(self.order(query)["results"], self.answer["results"])

    def test_requires_the_linked_header_and_value_proofs(self):
        candidates = [table("bad-header", "V = 60", "35"), table("bad-value", "V = 60", "35")]
        candidates[0]["record"]["cells"][1]["source_slices"] = []
        candidates[1]["record"]["rows"][0]["source_cell_ids"].remove("3")
        self.assertEqual(speed_rank.build_catalog(candidates)[0], {})

    def test_cross_check_preserves_ranks_and_explains_outside_bounds(self):
        q = "Ở đúng 60km/h cần cách xe trước bao nhiêu mét?"
        shown = self.answer["results"][:2]
        decision = speed_rank.explain(q, shown, self.catalog)
        self.assertIsNone(decision["reference"]["rank"])
        self.assertEqual(decision["reference"]["interval"], "V = 60")
        self.assertEqual(decision["reference"]["metres"], "35")
        self.assertEqual(decision["statuses"]["interval"], "speed_outside")
        self.assertEqual([r["rank"] for r in shown], [1, 2])
        self.assertIsNone(speed_rank.explain("Khoảng cách ở tốc độ ≤ 60 km/h?", shown, self.catalog))

    def test_does_not_inject_missing_candidate(self):
        answer = {"results": self.answer["results"][:2], "rrf_top_pool": self.answer["results"][:2]}
        self.assertEqual(speed_rank.rerank("Khoảng cách ở 60 km/h?", answer, self.catalog, 2)["results"],
                         answer["results"])

    def test_refuses_ambiguous_row_match(self):
        self.catalog[0]["other"] = self.catalog[0]["exact"]
        self.assertEqual(self.order("Khoảng cách ở 60 km/h?")["ranking"]["reason"],
                         "multiple_supported_matches")
