# Handoff‑003 · chỉ số chẩn đoán trên 16 nhãn bổ sung

Snapshot đánh giá: 2025-01-01

## Nhãn và phạm vi

- Đã đối chiếu gói `vtls-retrieval-v6-hybrid-handoff.v3`; SHA-256 ZIP khớp sidecar. Bốn run có 500 dòng mỗi file (50 query × Top‑10).
- 16 cặp bổ sung: 12 nhãn `0`, 4 nhãn `1` (supporting), 0 nhãn `2`, 0 `null`.
- 16/16 cặp xuất hiện trong `hybrid_rrf` Top‑10 và trong diff BM25–Hybrid; lần lượt có 14/16 trong Dense, 10/16 trong Hybrid+reranker, 0/16 trong BM25.
- Diff vs handoff‑002: 0 cặp; vs handoff‑001: 22 cặp; BM25 vs Hybrid: 1.198 dòng so sánh. Trong đó có 727 cặp query–record duy nhất. 16 nhãn cập nhật 26 dòng diff; 1.172 dòng (711 cặp duy nhất) vẫn để `null`.
- Chỉ tính năm query trong phiếu: `dev-night_horn-3`, `dev-driving_age-2`, `dev-red_light-2`, `V3-D05`, `V3-D07`.

## Kết quả

Recall là pool recall trên 4 nhãn useful đã biết (`relevance ≥ 1`), không phải Recall toàn corpus. Bảng ghi micro recall (số positive đã thấy / 4) và macro recall trên 3 query có positive trong pool. MRR là macro trên cả 5 query, gồm query không có hit. nDCG dùng gain `2^relevance−1`, IDCG từ 16 nhãn này và lấy macro trên query có IDCG > 0. Các cặp chưa chấm không bị đổi thành 0.

| Hệ thống | Cặp Top‑10 đã chấm / 50 | Recall@5 micro | Recall@10 micro | Recall@5 macro | Recall@10 macro | MRR@10 macro (5 query) | nDCG@10 pool macro |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 0/50 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 | 0.000000 |
| Dense | 14/50 | 0.000000 | 1.000000 | 0.000000 | 1.000000 | 0.095238 | 0.370777 |
| Hybrid RRF | 16/50 | 0.000000 | 1.000000 | 0.000000 | 1.000000 | 0.082143 | 0.343473 |
| Hybrid RRF + reranker | 10/50 | 0.000000 | 0.750000 | 0.000000 | 0.833333 | 0.079365 | 0.279582 |

## Giới hạn diễn giải

Đây là chẩn đoán trên 16 nhãn bổ sung, không phải phép so sánh đầy đủ bốn run: độ bao phủ nhãn trong các Top‑10 của năm query chỉ từ 0/50 đến 16/50. Đánh giá Direct và các chỉ số chính thức trên 50 query được giữ `null`; trong 16 nhãn không có positive mức 2, và các nhãn accepted trước đó không có trong gói/workspace để ghép. Vì vậy không diễn giải các con số này là chất lượng tổng thể của BM25, Dense hay Hybrid.

## Tệp kèm theo

- `labels_16_final.jsonl`: 16 nhãn đã chốt, giữ nguyên record ID.
- `labels_16_with_handoff003_ranks.jsonl`: cùng nhãn, thêm thứ hạng theo bốn run.
- `top10_diff_bm25_vs_hybrid_labeled16.jsonl`: diff 1.198 dòng; 26 dòng được gắn từ 16 cặp duy nhất, 1.172 dòng còn pending.
- `metrics_5q_known_pool.json`: kết quả máy đọc, gồm metric từng query và từng hệ thống.
