# Báo cáo Kiểm thử Giao diện & Vận hành Demo v9 (`baseline-8529`)

- **Người thực hiện:** Văn Hùng (`feat/hung-final-demo`)
- **Ngày kiểm thử:** 16/12/2026
- **Mốc dữ liệu:** `vtls-project2-structured.v9-candidate.1` (Snapshot `2025-01-01`, **2.374** bản ghi thuộc **7** văn bản quy phạm pháp luật)
- **Chỉ mục BM25:** `vtls-bm25s-project2-structured.v1`
- **Địa chỉ chạy cục bộ:** `http://127.0.0.1:8530/`

## 1. Bảng tổng hợp kết quả kiểm thử giao diện (UI Checklist)

| Hạng mục kiểm thử | Kịch bản thao tác | Kết quả thực tế | Minh chứng |
| :--- | :--- | :--- | :--- |
| **1. Trạng thái 4 chế độ & Trả lời đủ căn cứ** | Mở `http://127.0.0.1:8530/`, chọn câu hỏi mẫu *"Lái xe ô tô vượt đèn đỏ bị xử lý ra sao?"*, chạy **Hybrid + Reranker v9** (`Top-K = 10`). | Cả 4 chế độ (`BM25 v9`, `Dense v9`, `Hybrid RRF v9`, `Hybrid + Reranker v9`) đều **Sẵn sàng**; trả về 10/10 kết quả đúng điều khoản xử phạt tại Nghị định `168/2024/NĐ-CP`. | `results/01_4modes_ready.png` |
| **2. Đọc căn cứ, mở nguồn gốc & Sao chép** | Bấm **Đọc căn cứ** tại Hạng 1, kiểm tra ngữ cảnh điều/khoản, mục bắt buộc đọc kèm, bấm **Sao chép trích dẫn** và mở vị trí nguồn gốc. | Hiển thị đầy đủ nguyên văn, ngữ cảnh từ nguồn, trích dẫn phân cấp (`168/2024/NĐ-CP > Chương II > Mục 1 > Điều 6 > Khoản 5 > Điểm a`) và mở đúng vị trí nguồn. | `results/02_read_source_copy.png` |
| **3. Bộ lọc văn bản & Giới hạn Top-K = 3** | Giới hạn **Số kết quả = 3** và kiểm tra kết quả thuộc văn bản `168/2024/NĐ-CP`. | Hệ thống trả về chính xác **3/3** kết quả xếp hạng cao nhất thuộc `168/2024/NĐ-CP`. | `results/03_filter_topk.png` |
| **4. Câu hỏi ngoài phạm vi dữ liệu** | Nhập câu hỏi ngoài lĩnh vực giao thông: *"Cách làm bánh mì thịt nướng tại nhà"*. | Hệ thống hiển thị thông báo **"Kết quả tra cứu để đối chiếu — Chưa ghép đủ căn cứ trực tiếp"**, không tự suy diễn mức phạt. | `results/04_partial_or_outside.png` |
| **5. Tab So sánh 4 chế độ & Tra cứu bảng** | Chuyển sang tab **So sánh & đánh giá**, nhập *"Ở tốc độ đúng 60 km/h cần cách xe trước ít nhất bao nhiêu mét?"*, bấm **Chạy so sánh**. | Cả 4 cột hiển thị độc lập kết quả và thời gian phản hồi/truy vấn riêng từng mode (`BM25`: 508.4 ms, `Dense`: 613.7 ms, `Hybrid RRF`: 266.9 ms, `Hybrid + Reranker`: 14.81 s); trích xuất đúng bảng `V = 60 | 35` kèm link PDF trang 7 (`38/2024/TT-BGTVT`). | `results/05_compare_4modes(01).png`, `results/05_compare_4modes(02).png`, `results/05_compare_4modes(03).png` |
| **6. Co giãn màn hình thu hẹp (Responsive)** | Thu hẹp chiều ngang cửa sổ trình duyệt xuống ~1/2 màn hình desktop. | Bố cục tự co gọn, thanh điều hướng, ô nhập liệu và 4 thẻ chế độ hiển thị rõ ràng, không tràn khung hay vỡ chữ. | `results/06_narrow_screen.png` |

## 2. Xác nhận vận hành kỹ thuật (`OPS-CHECK.json`)

- **Kiểm tra toàn vẹn dữ liệu:** `verify.py` xác thực khớp 100% SHA-256 của 2.374 bản ghi và manifest v9.
- **Chạy ngoại tuyến (Offline Mode):** Không phát sinh kết nối mạng khi truy vấn (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).
- **Ngắt cứng quá hạn 30 giây (`TC-11`):** Khi truy vấn vượt ngưỡng 30 giây, server trả về mã lỗi `HTTP 504` (`SEARCH_TIMEOUT`), tự động chấm dứt worker treo và phục hồi worker mới ở lượt gọi kế tiếp.