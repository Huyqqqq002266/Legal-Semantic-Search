# Vietnamese Legal Semantic Search

Tra cứu pháp luật giao thông tiếng Việt theo snapshot **01/01/2025**, với BM25, Dense BGE-M3, Hybrid RRF và Cross-Encoder Reranker.

## Demo v9 (baseline 8529)

Source, cấu hình, giao diện và lock của bản **2.374 bản ghi / 7 nguồn** đã được đưa vào [demo_v9](demo_v9/README.md). Chuẩn bị hai ZIP và cache đúng revision theo hướng dẫn, rồi mở **Mo_Demo_V9.cmd** ở gốc repo (mặc định cổng 8530). Source Git không kèm weights hoặc hai ZIP dữ liệu.

Đây là tích hợp baseline hiện có, chưa sửa các khoảng trống dữ liệu/thẻ trả lời và chưa xác nhận lại bốn mode live trong môi trường Windows mới. Nhãn và trạng thái experimental giữ nguyên.

## Main hiện chứa gì?

Nhánh main hợp nhất mã đã push của Huy, handoff model v6 của Hoàng và hồ sơ đánh giá v6 của Long. Khung ban đầu và lịch sử các nhánh được giữ lại; không reset hoặc force-push. Danh sách mốc, cách xử lý lịch sử không chung và giới hạn kiểm: [biên bản tích hợp](docs/handoff/Main_Integration_2026-12-15.md).

**Mã demo đang được theo dõi tại `v6_demo/` là v6, 139 bản ghi. Nó không phải demo v9 2.374 bản ghi tại cổng 8529.** Bản v9 nằm riêng trong `demo_v9/`, giữ nguyên layout tương đối của source 8529 và dùng artifact ngoài Git. Không coi việc tích hợp source là đã hoàn tất dự án hoặc xác minh pháp lý.

## Chạy demo v6 đã có trong Git

Đọc [v6_demo/README.md](v6_demo/README.md) để chuẩn bị Python, dependency và cache model đúng revision. Hai gói phải đúng checksum:

| Gói | Vị trí |
| --- | --- |
| `vtls-bm25s-subset-v2-001.zip` và sidecar | Nhận từ Huy, đặt dưới `staging/` hoặc cấu hình `VTLS_BM25_ZIP` |
| `vtls-retrieval-v6-hybrid-handoff-003.zip` và sidecar | Có trong `artifacts/` từ nhánh Hoàng |

Sau khi chuẩn bị môi trường và dữ liệu, mở `Mo_Demo_V6.cmd` ở gốc repo. Model và venv không nằm trong Git; clone xong chưa đồng nghĩa mở được bốn mode ngay. Đường BM25 dự phòng là `Mo_Demo_V6_BM25.cmd`. Không dùng quyền admin hoặc đổi chính sách Windows làm yêu cầu mặc định.

## Baseline v9 đang bàn giao riêng

Baseline `baseline-8529-20261215-195848+0700.zip` có 2.374 bản ghi. SHA-256: `c144c924cc90a2dbb4b38daa494bf6f278db4e33d3d89120984804300b98318d`.

Nhận gói và sidecar từ Huy, giải nén ngoài cây mã đang sửa, đọc SETUP.md rồi chạy `RUN.cmd --port 8530`. Theo báo cáo bàn giao, bản copy đã kiểm bốn mode trên cùng máy và dùng chung venv/cache; cài sạch offline và trình duyệt thật còn mở. Đây là thông tin báo cáo, không phải lượt kiểm v9 trong đợt merge. [Metadata bàn giao](docs/handoff/Baseline_8529_External.json).

Không đưa cả thư mục `handoff/`, venv, cache, model weights hoặc bản giải nén kiểm thử vào commit. Source v9 hiện được theo dõi trong `demo_v9/`; cách chuẩn bị và giới hạn kiểm được ghi trong hướng dẫn riêng.

## Dữ liệu và đánh giá

- Pipeline và contract: [ingestion](docs/ingestion.md), [trạng thái pipeline](docs/progress/STATUS.md), [README lịch sử](README.pipeline-history.md).
- Handoff model v6: [phiên bản 3](docs/handoff/Retrieval_V6_Hybrid_Handoff_v3.md).
- Đánh giá Long v6: [bộ rà BM25](docs/reviews/BM25_Long_Dev_Review_2026-11-19/README.md), [nhãn bổ sung handoff-003](docs/reviews/V6_Hybrid_Handoff_003_Supplemental_Evaluation/results.md).

Các nhãn, corpus và số đo phải gắn đúng phiên bản. Dữ liệu experimental/pending không được coi là đã xác minh pháp lý. Metrics v6 không dùng làm số đo cho v9.

## Kiểm mã

Workflow `Source checks` kiểm cú pháp Python, bốn module unit test của demo v6 và các kiểm tra chuẩn bị source v9, không tải model hoặc chạy benchmark. Đây không phải toàn bộ test pipeline hoặc kiểm bốn model live. Lệnh local tương ứng:

```powershell
python -B -m unittest v6_demo.test_condition_rank v6_demo.test_integration v6_demo.test_public_rank v6_demo.test_speed_rank -q
```

Bộ pipeline đầy đủ nằm trong `tests/`; cần môi trường theo requirements của từng giai đoạn và các artifact/tokenizer opt-in. Không coi thiếu dependency là kiểm đạt hoặc tự sửa dữ liệu để vượt kiểm.
