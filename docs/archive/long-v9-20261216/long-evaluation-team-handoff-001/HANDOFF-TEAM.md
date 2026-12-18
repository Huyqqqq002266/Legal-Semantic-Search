# Bàn giao Long — baseline 2.374 record, Dev54

## Đã làm

- Khóa đúng `vtls-project2-structured.v9-candidate.1`, snapshot `2025-01-01`, 2.374 record; SHA ZIP khớp sidecar.
- Kiểm 1.030 cặp qrel khớp record/payload; 2.738 trích dẫn nguồn khớp raw hash, normalized hash, quote hash và span.
- Tạo qrel scenario từ 233 nhãn dương trên 44 câu Dev; 10 câu chưa có nhãn được loại khỏi công thức.
- Hybrid Dev54 trong log: HTTP p50 **428,45 ms**, p95 **1.034,77 ms**, 0 lỗi/timeout. Pool diagnostic: Recall@5 **45,31%**, Recall@10 **59,63%**, MRR@10 **0,7338**, nDCG@10 **0,5976**.

## Bàn giao

| Người | Nhận gì | Lưu ý / việc tiếp theo |
|---|---|---|
| **Huy** | Baseline binding, audit nguồn/qrel, báo cáo và metrics theo pool. | Dùng đúng 2.374/Dev54. Qrel scenario dựa trên giả định người dùng; nguồn gốc vẫn `agent_review`, không có human event thật. 19 câu còn cờ tranh chấp; giữ riêng metric theo pool với metric nghiệm thu. |
| **Hoàng** | Log và bảng từng query; ca Q001 có positive proposal ở hạng 1, 7; Q003 không có positive proposal trong Top-10 dù `answer_status=full`. | Dùng hai ca để lần trace retrieval/ghép đáp án. Q003 chưa phải kết luận sai vì pool chưa đầy đủ. |
| **Hùng** | Ma trận mode và log latency Hybrid. | Chỉ Hybrid có đủ 54 query; BM25, Dense, Hybrid+Reranker mới smoke. Chạy đủ ba mode còn thiếu cùng Dev54, Top-10, flags Guided/penalty/condition/evidence-rerank tắt; lưu mode thực chạy, lỗi/timeout, latency và kiểm launcher/browser. |

## Trạng thái còn mở

Chưa có so sánh đủ bốn mode nên chưa kết luận Hybrid hơn BM25. Gói đánh giá hiện nằm trong `staging/long-evaluation-2374-dev54-001` và `staging/long-evaluation-2374-dev54-003`. Lượt chuyển sang branch `feature/data-pipeline-huy` bị từ chối; chưa có commit trên branch đó.
