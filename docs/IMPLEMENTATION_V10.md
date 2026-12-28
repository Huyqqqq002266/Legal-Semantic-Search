# Thực thi bản Simple trên nhánh tích hợp

## Phiên bản

`vtls-demo-v10.candidate.5-simple` chạy với corpus, BM25 và Dense **v10-candidate.4**, snapshot 01/01/2025. `data_config.json` trong demo khóa các manifest. Cờ experimental bật, release_eligible tắt, applicability pending_review. Đây là bằng chứng triển khai local. BRD, SRS, SDD và DDD vẫn mô tả yêu cầu và thiết kế đích.

## Từ trình duyệt đến chỉ mục

1. `Mo_Demo.cmd` về gốc repo, chọn Python và gọi `demo_v10/launch.py`. Launcher kiểm mã qua `verify.py`, kiểm gói ngoài bằng loader, đặt môi trường từ launcher 8536, tạo tiến trình trực tiếp ở loopback và chỉ mở trình duyệt khi trang phản hồi. Dữ liệu ghi vào `.runtime/v105/state`. `sitecustomize.py` giới hạn truy cập runtime.
2. `app.py` phục vụ web, FastAPI, trạng thái, tra cứu, nguồn và bảng đối chiếu. `deadline_workers.py` quản lý hàng đợi, hạn chờ và dừng worker. `service.py`, `candidate.py` và `demo.py` điều phối tra cứu và đọc lại. BM25 dùng adapter trong gói đã kiểm. Dense và Reranker dùng snapshot BGE khóa revision, chạy cục bộ qua Transformers.
3. `v10_vectors.py` hợp nhất thứ hạng với RRF k=60. Bản Simple giữ xử lý ý định và luật xếp hạng của ứng viên .5, gồm `intent.py`, `legal_match.py` và `ranking.py`. Reranker chấm 10 ứng viên. Giữ các cờ LEGAL_MATCH, RESERVE_FILTER và HYBRID_DEMOTE của 8536. Không dùng Qdrant hay code prototype.
4. `candidate.py`, `enrichment.py`, `compose.py` cùng các module kiểm điều kiện tạo thẻ, có thể đọc sâu 60 mỗi kênh. Không tính căn cứ bổ sung vào hạng của kết quả gốc. Consumer đọc theo record_id, không nối theo số dòng corpus. `v10_envelope.py` xử lý thông tin nguồn và hình có liên kết.
5. `web/index.html`, `candidate.js`, `web/styles.css` và `web/simple-compare.*` giữ byte bản Simple trên đĩa. Thanh bên lọc theo văn bản và loại bản ghi. Tab so sánh đọc gợi ý và nhãn để hiển thị căn cứ đối chiếu, có thể chọn thủ công. API tra cứu nhận câu hỏi, phương pháp, Top-K, bộ lọc và tùy chọn thực thi. Không nạp nhãn xếp hạng từ giao diện.

## Đối chiếu lịch sử

Bản .3 tại HEAD trước tích hợp có 2.824 bản ghi. Báo cáo cũ trong `demo_v10/INTEGRATION_REPORT.md` và gói cũ chỉ là lịch sử. Bản ZIP Simple trước đây có tùy chọn so cấu hình 12+6. HTML thực tế tại thư mục 8536 đã bỏ nút này, vẫn còn phương án đối chiếu trong API và kiểm thử. Tích hợp giữ bản thư mục. Timeout truy vấn của launcher này là 90 giây, khác fixture TC-11 30 giây và phép đo đã lưu. Không suy từ replay ra độ trễ mới. Xem [hướng dẫn](RUNNING_DEMO.md) và [đánh giá](evaluation/V10_SUMMARY.md).

## Bàn giao từ Git

[Manifest ZIP](../config/v105-packages.json) xác định ba gói ngoài Git. Bộ cài đối chiếu byte các tệp trùng với Git. Giữ nguyên xuống dòng trong demo và công cụ đánh giá. Báo cáo tích hợp .3 có phiên bản công khai dùng liên kết tương đối. [Manifest mã](../demo_v10/source-manifest.json) cập nhật mục tài liệu này. ZIP nguồn Bước 2 vẫn giữ nguyên để đối chiếu nội bộ. Không chép chồng hai bản. [Nghiệm thu 8536](evaluation/v105-final/README.md) dùng cùng mã thực thi và giao diện.
