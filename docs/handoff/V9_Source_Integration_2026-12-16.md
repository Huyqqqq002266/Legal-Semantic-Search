# Tích hợp source 8529/v9 — 16/12/2026

## Phạm vi

Đưa source thực tế từ gói `baseline-8529-20261215-195848+0700.zip` (104.854.637 byte, SHA-256 `c144c924cc90a2dbb4b38daa494bf6f278db4e33d3d89120984804300b98318d`) vào nhánh mới từ main `0c8ed2eaddd130a8af4423836fae4debd6305911`. Không sửa thuật toán, frontend, corpus, vector, nhãn hoặc nâng trạng thái xác minh pháp lý.

25 file runtime/config/web dưới `demo_v9/repo/staging/` và 5 file hỗ trợ gốc dưới `demo_v9/portable/` giữ nguyên byte. `source-manifest.json` khóa các file này. Thuộc tính Git `-text` bảo toàn CRLF để các hash sau clone trên Linux/Windows tiếp tục đúng. Layout staging lồng bên trong demo_v9 là source được theo dõi, không phụ thuộc thư mục thử nghiệm staging ở gốc repo.

Các file mới: lớp chuẩn bị artifact, launcher, validator, 7 bài kiểm chuẩn bị, hướng dẫn và task VS Code. `Mo_Demo_V9.cmd` mở source v9 với cổng mặc định 8530; launcher v6 giữ nguyên. README phân biệt hai phiên bản.

## Artifact và môi trường

Hai ZIP, bundle 323.591.978 byte sau bung, weights/cache, venv và log không được commit. Người nhận dùng `--baseline-zip` để lấy đúng hai ZIP từ gói bàn giao hoặc cung cấp thư mục chứa hai ZIP. Không cần tải lại dữ liệu nếu đã có gói. Bộ chuẩn bị kiểm kích thước/hash/CRC, chống path traversal/symlink và chỉ thay thư mục sau khi toàn bộ bước chuẩn bị đạt. Không rebuild hoặc chỉnh nội dung seal.

Lock Windows/Python 3.11 và revision model được giữ từ gói gốc. Model được tải riêng khi người dùng gọi setup_models; runtime chỉ đọc offline. Không dùng môi trường thử Python 3.12 thay thế lock đã bàn giao. Các số đo bên dưới là kiểm tính di chuyển của source trong môi trường Linux sẵn có, không phải nghiệm thu cài sạch Windows.

## Kiểm thực hiện trong lượt tích hợp

- CRC ZIP gốc đạt; đủ 299 file trong inventory, toàn bộ kích thước và SHA khớp.
- 30 source/support file giữ nguyên byte; 7 bài kiểm mới đạt, gồm thiếu artifact, sai archive hash, source bị sửa, ZIP traversal và symlink.
- Chuẩn bị từ ZIP bàn giao thật đạt. Consumer khớp 2.374 targets, 2.356 retained, gồm 2.122 chunk.v1, 228 source-retrieval.v1 và 24 table-retrieval.v1. Corpus/BM25/Dense cùng tập ID; mapping và Dense cùng thứ tự. Vector float32, finite, shape (2374,1024).
- Chạy launcher trong môi trường Linux BM25 có sẵn: 7 search HTTP thật thành công (hai câu ×Top-3/7/10 và một câu lọc NĐ165/Top-3); detail và source HTML trả 200; HTML/JS/CSS trả 200.
- Khi thiếu Torch trong môi trường smoke, Dense trả 503; không có kết quả BM25 thay thế. Ba mode model chưa được kiểm suy luận thật trong lượt này. Bản baseline nguồn có hồ sơ kiểm bốn mode trên Windows trước đây; đó là bằng chứng lịch sử, không phải kiểm lại tại đây.
- TC-11 trên app/worker thật với thao tác chậm giả lập: 504 sau 30,054 giây, worker bị dừng; yêu cầu kế tiếp 200. Không coi fixture là kiểm model thật.
- Không chạy Dev54/Test126, không thay qrels, không công bố metrics độ chính xác mới. Không kiểm trực quan Chrome/Edge hoặc tải model/cài sạch Windows.

Bản lưu 30 file có hai file kết thúc bằng dòng trống từ baseline; giữ nguyên vì khóa hash. Kiểm whitespace áp dụng cho lớp tích hợp mới; không sửa dữ liệu/source đã ghim chỉ để chuẩn hóa định dạng.

CI của PR kiểm cú pháp toàn bộ source tracked, 30 bài kiểm v6 và 7 bài kiểm chuẩn bị v9; không tải hai ZIP hoặc weights. Trạng thái chạy hosted và merge được lưu trong PR, không suy từ kiểm local.

## Sử dụng và quay lại

Đọc `demo_v9/README.md`, chuẩn bị artifact/cache, chọn Python đúng rồi chạy `Mo_Demo_V9.cmd`. API/UI vẫn mang build ID `project2-structured-candidate.1` của baseline. Gói experimental và các giới hạn trả lời giữ nguyên.

Có thể dùng lại launcher v6 mà không xóa v9. Nếu cần hoàn tác mã tích hợp, revert PR; không reset/force-push nhánh chung, không xóa các gói hoặc kết quả công việc data đang làm trên máy người dùng.
