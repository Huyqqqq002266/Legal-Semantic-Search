# Phụ lục triển khai hiện hành — 18/12/2026

Tài liệu này bổ sung BRD/SRS/SDD/DDD và danh mục nguồn v1.1. Bản Word gốc giữ nguyên để bảo toàn thiết kế và lịch sử; không coi mọi mục thiết kế là đã triển khai.

## BRD

Sản phẩm bàn giao là web tra cứu pháp luật giao thông bằng câu hỏi tiếng Việt trên 7 nguồn, snapshot 01/01/2025. Có bốn phương thức truy hồi, so sánh, trích đoạn có nguồn và phần còn thiếu. Mốc demo được người dùng chấp nhận; không đồng nghĩa pháp luật hiện hành được xác minh hay đạt đúng mọi câu.

## SRS

Đã có hai tab Tra cứu/So sánh & đánh giá, Top-K 3–10, lọc 7 nguồn/5 loại bản ghi, thẻ đủ/một phần/cần làm rõ/liên quan, đọc nguyên văn, bảng/ảnh và sao chép trích dẫn. API minh bạch mode yêu cầu/thực chạy, không fallback ngầm; thiếu backend/model trả 503. Worker có giới hạn 30 giây và đường trả 504. Một timeout thực tế vẫn được giữ trong benchmark.

Những yêu cầu chưa có bằng chứng đầy đủ, gồm độ đúng toàn bộ thẻ và rà độc lập toàn bộ nhãn, không được đổi thành đã đạt.

## SDD

Đường phục vụ: Browser → FastAPI → worker → BM25S và Dense cosine NumPy → RRF k=60 → Cross-Encoder → bộ ghép và proof reader. SQLite/Qdrant là thiết kế hoặc pipeline lịch sử; demo không phải Qdrant live.

Source chính demo_v10 giữ UI mới nhất. Bundle cục bộ mặc định staging/huy-step7-bundle-v10-003, runtime/HF_HOME tách ở .runtime/v10. Không commit weights, venv, bundle hoặc database. Cấu hình thử nghiệm pool 12+6 tách khỏi cấu hình gốc. Baseline v9/v6 được giữ.

## DDD

2.824 target records, 5 biểu diễn: chunk.v1, source-retrieval.v1, table-retrieval.v1, qcvn-sign-entry.v1, annex-structured-rule.v1. Bảng/ảnh không giả thành điều luật. Binding record_id, payload/content hash, internal_doc_id và vector row order phải khớp; Dense float32 2824×1024.

Nguyên văn, locator, raw/quote hashes, ngữ cảnh cha, required_read, cells/bbox, linked_images và temporal_split_note được giữ. Schema gốc và raw không bị sửa hồi tố. experimental/pending_review không đổi thành human verified.

## Source Inventory

| Nguồn | Target records |
| --- | ---: |
| Luật 36/2024/QH15 | 744 |
| NĐ168/2024/NĐ-CP | 877 |
| Luật 35/2024/QH15 | 256 |
| NĐ165/2024/NĐ-CP | 81 |
| TT38/2024/TT-BGTVT | 48 |
| TT51 và QCVN 41:2024 | 463 |
| TT35/2024/TT-BGTVT | 355 |
| Tổng | 2.824 |

Đây là số record, không phải số điều luật hoặc độ phủ toàn văn. Giữ snapshot 01/01/2025 và các cảnh báo nội dung áp dụng thời kỳ khác. Vẫn có phần phụ lục/coverage pending.

## Đánh giá

Bộ câu hỏi 180 = Dev54 + Test126 theo nhóm ý định; 15 ca biên giữ riêng. Test đã dùng chẩn đoán. Mẫu Long hiện có 12 câu và 54 qrels accepted bởi AI; 15 thành phần pending bị loại mẫu số. human_review_event_recorded=false, legal_verified=false. Không dùng qrels trong runtime.

Hybrid Recall@10 0,5297 so với BM25 0,4490 trên mẫu này; Dense Recall@10 cao nhất, Reranker MRR cao nhất nhưng có timeout/chậm hơn. Không ép mô hình mạnh hơn phải thắng mọi chỉ số.

[Phụ lục trên Drive](https://docs.google.com/document/d/1husmYTnRoMZED2dQjGBYmHkM-m9a4mjM15kWQK61FzE/edit)
