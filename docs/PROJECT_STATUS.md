# Trạng thái local ngày 28/12/2026

**Bản mở từ gốc repository là v10-candidate.5-simple, cổng 8536.** Thay đổi ở nhánh tích hợp local, chưa phát hành. Dùng [hướng dẫn chạy](RUNNING_DEMO.md) để chuẩn bị đúng tài nguyên.

| Thành phần | Mốc đã kiểm |
|---|---|
| Dữ liệu | v10-candidate.4, 2.830 bản ghi, 7 nguồn, snapshot 01/01/2025 |
| Chỉ mục | BM25S và Dense 2.830 × 1.024, đối chiếu theo ID |
| Ứng dụng | BM25, Dense, Hybrid RRF mặc định và Hybrid + Reranker. Hai tab Simple, Top-K 3–10 |
| Đánh giá | [Nghiệm thu Dev54](evaluation/v105-final/README.md) trên bản cài sạch 8536, 216 lượt HTTP thật. [Giao diện](evaluation/V10_SUMMARY.md) dùng Variant C đo ở 8534 |
| Kiểm tra | Chạy API, Chrome headless, đọc DOCX/PDF, bảng, PNG, kiểm fixture lỗi và phục hồi |

Đã cài sạch tại thư mục độc lập trên cùng máy Windows với venv riêng, kiểm pip check và tách bản sao cache HF theo SHA. Không có kết quả cài trên máy thứ hai. Xem [quy trình nhận gói](RUNNING_DEMO.md). Bước chuẩn bị Git tái tính từ log đã khóa. Không chạy lại Test126. Chưa có căn cứ kết luận đạt 90% câu trả lời đúng và đủ, hoặc đã xác minh pháp lý. Test126 từng được sử dụng chẩn đoán.

## Lịch sử

Trước tích hợp, launcher ở commit `8b4950801ccb436f8af09201a1f4075b2b07add5` mở .3 tại 8531. Phiên bản này cần gói .3 riêng. V9 và các prototype thuộc các mốc trước. [Đối chiếu nhánh](BRANCH_INTEGRATION.md) lưu bối cảnh tích hợp nhóm ngày 19/12. Không dùng dữ liệu các bản này với demo Simple. Các tài liệu thiết kế đích và hồ sơ đang viết trong `docs/progress/` không bị thay thế bởi phép kiểm này.
