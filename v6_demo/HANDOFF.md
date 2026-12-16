# Bàn giao phần Hạ tầng và Ứng dụng

Ngày 01/12/2026, bản đưa vào workspace có launcher Windows và worker deadline cho API. BM25 v2 và Hybrid RRF với cosine cục bộ đã chạy trên API và Chrome tại cùng máy Windows. Xem [hướng dẫn workspace](README.md#chạy-từ-workspace-vs-code-trên-windows) và bằng chứng trong `staging/v6-workspace-demo-001/`. Các đánh giá bên dưới ghi lại hiện trạng của lần bàn giao trước.

Căn cứ phân công là **Phan_cong_va_ban_giao.pdf**, cập nhật 27/11/2026, mục **04 HÙNG / API VÀ GIAO DIỆN**, trang 7, đọc trong preview tài liệu dự án. Bản DOCX ở Downloads ghi mốc 22/11/2026. BRD, SRS và SDD v1.0 dùng để đối chiếu. Profile Qdrant và Compose trong SDD được triển khai riêng để thử, còn đường local dùng chính backend handoff-003.

| Yêu cầu nguyên văn từ mục “Cách chấm theo đầu việc” | Hiện trạng | Cách kiểm đạt | Bằng chứng bàn giao |
|---|---|---|---|
| Chạy Quickstart độc lập | **Đạt trên Windows hiện tại.** Dùng CPython 3.11.9 x64, venv mới và bản sao riêng của app cùng hai ZIP. Máy trình bày khác chưa được truy cập. | Cài đúng lock, chạy validate, chạy API và mở căn cứ từ bản sao. | `pip-clean.log`, `cli-validate.log`, `bm25-smoke/smoke.json`, `portable-check.log`. Audit của bản sao chặn đọc repository gốc. |
| môi trường/CI/Qdrant chung | **Chưa đạt nghiệm thu chung.** Qdrant native 1.20.2 chạy thật. Workflow và Compose có cấu hình. Docker Linux và GitHub Actions chưa chạy trong phiên. | Cài từ worktree sạch, chạy CI với ZIP ghim, chạy Compose trên máy được phép và đối chiếu readiness từng mode. | `qdrant-release.json`, `qdrant-seed.log`, `infra-checks.json`, `compose.yaml`, `v6-demo-smoke.yml`. |
| đưa vector vào backend tích hợp | **Đạt ở tầng Qdrant.** Đọc lại 139/139 điểm theo ID và vector, truy hồi exact cosine thật. Đường từ câu hỏi đến vector qua API còn chờ kiểm. | Seed collection riêng, verify không tạo lại khi seed lặp, query vector đã kiểm rồi dùng ID mở đúng căn cứ. Trên máy trình bày, lặp lại bằng vector mới do BGE-M3 encode. | `infra-checks.json` có ba phép query và readback HTTP, sai lệch cosine lớn nhất `1,79 × 10⁻⁷` với NumPy. |
| tích hợp các mode | **Chưa đạt Hybrid live.** BM25 chạy thật. Dense và Hybrid chỉ ready sau phép thử encode. Reranker đúng revision, Top-30, tắt mặc định. | Kiểm import Torch và cache ghim rồi đối chiếu ID/hạng chạy thật trên máy trình bày. | `bm25-smoke/smoke.json`, `infra-checks.json`, `windows-torch-reprobe.log` và lệnh Linux trong README. |
| xác thực phiên bản và hành vi toàn app | **Đạt với BM25 và ba detail trên Chrome. Chưa đạt với mode model trên máy trình bày.** | Kiểm hai ZIP, 139 target, đủ ba ca căn cứ, OOV, gói thiếu/sai hash, lỗi backend và ready theo mode. Lặp ba ca khi Hybrid chạy thật. | `bm25-smoke/`, `infra-checks.json`, `negative.json`, `browser-qa.md` và ảnh Chrome trong phiên. |

## Mốc Git và phần dùng lại

Nhánh cục bộ `integration/huy-hybrid-v6`, mốc bắt đầu `081b4a9f3d8f19fe478cff290c601e4ef2750e5a`. Sau fetch, `origin/hung-feature` ở `f3bd2b463b610d7bec92fce77262dfcf11dda768`. Có `9e36283` và `f3bd2b4` sau mốc review cũ. Hùng đã sửa khóa gộp RRF và lọc điểm 0, nhưng `src/search/hybrid.py` vẫn import `get_config` trong khi `src/config.py` trống. Dockerfile và docker-compose của nhánh đó cũng trống. Nhánh này còn dùng corpus prototype và BKAI 768 chiều. Bản tích hợp dùng cách tách facade, readiness và typed read đã có ở demo chung, giữ thuật toán, mapping, vectors và consumer v6 từ hai gói đã ghim.

## Thực thi và giới hạn

Windows build 26200, AMD64, CPython 3.11.9, FastAPI 0.143.2, Uvicorn 0.54.0, BM25S 0.3.13, NumPy 2.4.6 và SciPy 1.17.1. Demo loopback 8502. Qdrant native dùng 16333, storage và collection riêng. Ba phép query Qdrant dùng vector đã niêm phong của bản ghi làm đầu vào rồi đối chiếu toàn bộ 139 score/ID. Source detail được đọc qua consumer. [Tài liệu Qdrant về truy hồi](https://qdrant.tech/documentation/search/search/).

BM25 khớp 30/30 cặp ID và hạng với handoff-003. Đèn đỏ A6K9b hạng 4, đúng đoạn dẫn Khoản 9 và 7 mục đọc kèm. Tuổi ở hạng 15 khi chọn 20 kết quả và có 16 mục đọc kèm. Hàng `V = 60` hạng 2, đủ 35 m, header, đơn vị, điều kiện và proof PDF trang 7. Handoff-003 ghi Hybrid hạng 1, 6 và 3 cho ba căn cứ này. Đây là hạng tham chiếu.

Một lần nạp nguội BM25 khoảng 28,69 giây. HTML chứa form đến client HTTP sau khoảng 29,77 ms. Đo tuần tự 3 câu × 5 lượt sau warmup, p50/p95 xử lý BM25 là 1,06/29,02 ms và vòng HTTP 26,00/55,89 ms. Chưa đo thời gian trình duyệt vẽ, tải đồng thời hoặc chất lượng truy hồi của Long.

Windows chưa cài WSL, không có Docker CLI/daemon hoặc máy Linux được truy cập trong phiên. Venv model hiện có trả WinError 4551 ở Torch. Venv dự phòng kiểm mode model trả 503 với thông báo thiếu Torch, trong khi readiness BM25 trả 200. Chưa nghiệm thu trên máy trình bày được chỉ định, chạy Compose hoặc chạy GitHub Actions. Việc phát hành và hủy query theo deadline 30 giây qua worker riêng của SRS v1.0 chưa được triển khai trong demo này. Bằng chứng chạy nằm ở `staging/hung-takeover-001/` của repository gốc.
