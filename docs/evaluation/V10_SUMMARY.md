# Đánh giá v10 — mẫu Dev được bàn giao

Nguồn là gói Long-20261217.zip và Hung-20261217.zip ngày 17/12 trên Drive. Bảng chất lượng dùng 12 câu/7 nguồn, 54 qrels accepted cấp AI; 15 thành phần pending bị loại mẫu số. Chưa có human review và không phải gold toàn Dev54/Test126.

| Mode | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | p50 / p95 HTTP |
| --- | ---: | ---: | ---: | ---: | --- |
| BM25 | 0,3217 | 0,4490 | 0,6389 | 0,4101 | 78,64 / 191,30 ms |
| Dense | 0,3477 | 0,5464 | 0,5794 | 0,4731 | 830,22 / 1064,88 ms |
| Hybrid | 0,4102 | 0,5297 | 0,6627 | 0,5099 | 445,97 / 589,64 ms |
| Reranker | 0,4269 | 0,4741 | 0,8056 | 0,5086 | 16,08 / 25,79 giây |

Độ trễ dùng 54 yêu cầu/mode, gồm lỗi, không phải thời gian suy luận thuần. Có 215/216 HTTP 200 và một 504 ở Q042/Reranker sau 30,42 giây. Thành công không có mode mismatch. answer_enrichment=true; reserve_dense/evidence_rerank/facet_retrieval=false.

Hybrid hơn BM25 8,07 điểm phần trăm Recall@10 trên mẫu này. Dense thắng Recall@10, Reranker thắng MRR; không kết luận một mode thắng mọi thước đo hoặc có độ chính xác trên 90%.

Tải gói Long từ [Drive](https://drive.google.com/file/d/10R5M43q2no1VtLKu_xzGdsbeLyXhlgPI/view), giữ riêng khỏi Git, rồi chạy python scripts/evaluate_v10_handoff.py --handoff-zip <gói Long>. Công cụ kiểm hash ZIP/log và tính lại metrics từ raw log, không thực thi script trong ZIP và không dùng nhãn để trả lời demo.
