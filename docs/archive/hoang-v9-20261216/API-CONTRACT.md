# API Contract & Lệnh Áp Dụng / Quay Lại (demo_v9 -> demo_v9_tuned)

## 1. API Contract (POST /search / candidate.search)
- Request:
  - mode: "bm25" | "dense" | "hybrid" | "hybrid_rerank" (mặc định đánh giá: "hybrid_rerank")
  - query: chuỗi câu hỏi tiếng Việt
  - top_k: số kết quả top trả về (mặc định 10)
  - evidence_rerank: true
  - answer_profile: "grounded"
  - answer_enrichment: true
  - include_answer: true
- Response:
  - mode: mode thực chạy thực tế (không fallback ngầm)
  - results[]: danh sách ứng viên gồm record_id, unit_id, citation_path, thứ hạng gốc (dense_rank, rrf_rank, bm25_rank), rerank_score, provenance
  - answer:
    - status: "full" (đủ căn cứ) | "partial" (một phần) | "clarify" (cần làm rõ điều kiện) | "related" (không tìm thấy đoạn trực tiếp đủ căn cứ)
    - excerpts[]: từng đoạn trích kèm record_id, unit_id, citation_path, provenance
    - missing[]: danh sách thành phần thiếu căn cứ
    - ask[]: câu hỏi làm rõ khi status == "clarify"
  - trace: vết truy xuất rrf_top20 (đã mở rộng 60), dense_top20 (đã mở rộng 60), expanded_pool

## 2. Lệnh Áp Dụng (apply) và Quay Lại (revert)
- Áp dụng patch vào bản gốc:
    cd demo_v9/repo/staging/project2-structured-candidate-001
    git apply /path/to/handover_16_12/code.patch

- Quay lại (Revert) nguyên trạng:
    cd demo_v9/repo/staging/project2-structured-candidate-001
    git apply -R /path/to/handover_16_12/code.patch

- Lưu ý vận hành: Luôn chạy Python với cờ -B (PYTHONDONTWRITEBYTECODE=1) để không sinh __pycache__ làm lệch inventory() của bundle/dataset/base/consumer.py.
