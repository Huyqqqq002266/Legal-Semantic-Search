# Hợp nhất mã đã push vào main — 15/12/2026

## Mục đích

Đưa mã đã có trên các nhánh làm việc vào main, giữ lịch sử và các nhánh gốc. Đây là tích hợp source đang có trên GitHub, không phát hành demo v9 hoặc khẳng định độ chính xác tăng. Repo hiện tại: Huyqqqq002266/Legal-Semantic-Search, repository ID 1396893333; URL chủ cũ trả redirect.

## Các mốc đã rà

| Nhánh | Commit | Xử lý |
| --- | --- | --- |
| main / hoang | cf9c5ad85ea6a0ff80ad8a2170d9875c658e72d1 | Khung gốc; giữ làm first parent và backup/main-before-integration-20261215 |
| feature/data-pipeline-huy | f755e989ec971bff42ab968b41ef2e6b34f94ce6 | Pipeline, schemas/config, raw/evidence đã theo dõi, v6_demo và tests |
| work/hoang-v6 | dce1c3545c1b6199a894e52fe6bf96618572969f | Thêm src/hybrid_v6.py, scripts, lock và artifacts/handoff v6 |
| test/DiLo-v6 | 60b3038c126d9668f5055151c72b6caec7f7e4c0 | Thêm hồ sơ/qrels/metrics lịch sử v6 và quy tắc LF; không nâng trạng thái nhãn |
| demo/huy-v6-ui | ce74ca2a505c5df5f16c703a4b73f97fa2f62c8a | UI Streamlit v6 cũ, không chọn làm giao diện chính |
| hung-feature | f3bd2b463b610d7bec92fce77262dfcf11dda768 | Prototype cũ; giữ nhánh, không chép đè pipeline hiện hành |
| test/integration-all | f63e6d01bfa52417cee849a4e7b8eeb677abc989 | Giữ nhánh đối chiếu; không dùng adapter có lỗi fallback đã được báo cáo làm runtime chính |

Không thấy nhánh Long riêng ngoài test/DiLo-v6 trong danh sách hiện có. Main trùng hoang, nhiều file code là placeholder rỗng. Các phần đã có của Hoàng được lấy từ work/hoang-v6, không nhầm với nhánh hoang trùng main.

## Lịch sử không chung và cách hợp nhất

GitHub compare báo No common ancestor giữa main và feature/data-pipeline-huy. Tạo commit tích hợp có first parent main, thêm các parent Huy/Hoàng/Long; tree chọn source Huy làm nền cho các đường dẫn trùng. Giữ các placeholder riêng của main. Hoàng thêm 26 file, Long thêm hồ sơ mới; thay README bằng mục lục rõ phiên bản. Không force-update main và không xóa nhánh nguồn. Main nhận commit qua pull request thông thường, có expected head SHA.

.gitignore giữ quy tắc môi trường của main và bổ sung qdrant_db, .venv*, staging, handoff. Điều này không xóa file local hoặc làm file tracked biến mất. Venv kiểm thử hàng nghìn file không được đưa lên.

README Huy trước tích hợp giữ tại README.pipeline-history.md. Hai Markdown BRD/SRS v1.0 được khôi phục nguyên byte từ commit 68aa4e9f9bf74c9db523b2cde1c6e968d558a15d cho tham chiếu lịch sử; v1.1 hiện hành không đổi. Không sửa thuật toán, qrels, dữ liệu hay các module hash-bound để vượt kiểm.

## Kiểm đã chạy và giới hạn

- Bản sao độc lập trong workspace, không sửa worktree/demo của người dùng. Cập nhật các file khác 8acd4bb bằng byte lấy từ GitHub tại SHA đã ghim; các file source còn lại đối chiếu Git blob SHA.
- Bốn module unit test v6: 30 test đạt. Mock lỗi encoder là negative case, không phải kết quả chạy model thật.
- 14 test article22_draft đạt sau khi khôi phục tài liệu lịch sử. Trước khôi phục, lỗi là thiếu đường dẫn BRD v1.0; không thay bằng nội dung v1.1 để giả cùng binding.
- Cú pháp source Huy và năm script/module mới của Hoàng đã kiểm; script metrics Long cũng parse được. Workflow Source checks kiểm lại tất cả Python tracked và 30 unit test trên cây PR thực tế.
- Bộ pipeline đầy đủ chưa đạt trong môi trường kiểm hiện tại: thiếu bm25s, rank_bm25, PyVi và các dependency/tokenizer tương ứng. Không gọi bộ này đã pass; cần môi trường theo requirements từng giai đoạn. Các ca opt-in thiếu artifact không phải nghiệm thu dữ liệu thật.
- Không chạy suy luận model bốn mode, benchmark pháp lý, TC-11 hoặc trình duyệt trong lượt tích hợp. Không có CI cũ cho các commit nguồn; workflow mới chỉ xác nhận phạm vi kiểm nhẹ ghi ở trên.

## Phần còn nằm ngoài main

v6_demo/pins.json vẫn ghim v6 139 target. BM25 ZIP và sidecar cần nhận từ Huy, trong khi handoff-003 của Hoàng đã có ở artifacts. Venv, trọng số/cache model phải chuẩn bị riêng.

Baseline v9 2.374 bản ghi đã đóng thành gói SHA-256 c144c924cc90a2dbb4b38daa494bf6f278db4e33d3d89120984804300b98318d. Các source candidate v9 nằm trong staging ignored trên máy Huy, chưa có trong nhánh nguồn được rà. Metadata gói giữ tại Baseline_8529_External.json; không lấy số đo v6 để gắn cho v9. Bước tiếp: đưa source v9 cùng dependency thực vào thư mục versioned, cấu hình artifact ngoài Git và kiểm clone/setup độc lập trước khi đổi runtime chính.

## Quay lại

Nhánh backup giữ main cũ; mọi nhánh nguồn không đổi. Nếu cần hoàn tác main sau tích hợp, dùng revert merge commit qua một PR mới. Không reset/force-push lịch sử chung và không xóa raw/artifact để đạt trạng thái sạch.
