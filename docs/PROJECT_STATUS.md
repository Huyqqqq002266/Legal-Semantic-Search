# Project 2 — Trạng thái bàn giao 19/12/2026

Demo v10-candidate.3 là bản chính: 2.824 bản ghi, 7 nguồn, snapshot 01/01/2025, đủ BM25/Dense/Hybrid/Reranker. Người dùng chấp nhận mốc demo để hoàn thiện bàn giao; trạng thái nguồn và nhãn không đổi.

## Tích hợp thành viên

- Huy: pipeline dữ liệu, bundle và Dense v10; demo/UI mới nhất lấy từ feature/demo-v10-final tại 1a8db0f2d4f428bdd52bee7405768204005fefd8.
- Hoàng: pool 12 RRF + tối đa 6 Dense và trace Top-60 đã được kế thừa trong v10; giữ bản vá v9 làm lịch sử, không áp lại.
- Hùng: ZIP 17/12 có 216 lượt HTTP/4 mode, ảnh và báo cáo vận hành v10.
- Long: ZIP 17/12 có phiếu rà 12 câu/7 nguồn, 54 dòng accepted cấp AI, 15 pending và đủ metrics.

Hai nhánh Hùng 99b0a58 và Long 62e83bd chứa bàn giao v9 lịch sử; gói v10 trên Drive mới hơn. Tích hợp giữ lịch sử commit và bản công khai cũ trong docs/archive, dùng README chính cho bản hiện hành. Không dùng script dừng theo cổng của Hùng v9.

## Bằng chứng và giới hạn

Đã kiểm trực tiếp hai gói ZIP Hùng/Long, tính lại metrics và kiểm đồng nhất log trong lượt rà trước. Log v10 có 215/216 yêu cầu thành công; một 504 tại Q042/Reranker. Thành công không có mode mismatch. answer_enrichment=true, reserve/evidence-rerank/facet-retrieval=false. Chất lượng tính trên 12 câu, độ trễ trên 54 yêu cầu mỗi mode. Không ghép bảng dev54_metrics.json có bộ tham chiếu khác vào kết quả Long.

Trước khi môi trường cục bộ mất kết nối, đã kiểm đủ 2.824 binding và Dense 2824×1024, AST/JS, baseline 30+7 test và worker timeout fixture khoảng 30 giây, có process exit/recovery. Không chạy lại model thật hoặc trình duyệt mới trong phiên tích hợp. Mã v10 hiện hành được giữ nguyên; CI của PR kiểm source/fixture và wrapper chuẩn bị.

## Phạm vi hoàn thành

Có thể bàn giao demo học thuật với các giới hạn công khai. Chưa có human ground truth toàn Dev54/Test126; không công bố 90%, bao phủ toàn văn hay mọi thẻ đúng. Test126 đã được dùng chẩn đoán, không còn là test mù độc lập. Giữ experimental/pending_review/release_eligible=false.

Dữ liệu/model và bàn giao riêng tư nằm trên Drive; repo công khai chứa mã, hướng dẫn và liên kết. Các file Word v1.1 được giữ làm thiết kế gốc; phụ lục triển khai hiện hành trên Drive và docs/IMPLEMENTATION_V10.md giải thích phần đã triển khai.

Mở bản chính: Mo_Demo.cmd (8531). Quay lại baseline: Mo_Demo_V9.cmd (8530), cần đúng artifact v9. Không reset worktree có thay đổi cá nhân.

## Đồng bộ ngày 19/12/2026

Đã đối chiếu toàn bộ các nhánh. Hai prototype cũ còn nhánh riêng được ghi nhận lịch sử và lưu trong docs/archive/prototypes, không đè mã/data lên v10. Xem docs/BRANCH_INTEGRATION.md. README chính được rút gọn; hướng dẫn cài đặt đầy đủ chuyển sang docs/RUNNING_DEMO.md. Không có phép đo chất lượng mới và không đổi corpus, model, nhãn hoặc giao diện.
