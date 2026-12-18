# Báo cáo tích hợp `demo_v10/` (Step 7 `v10-candidate.3`)

Ngày hoàn thành: 2026-12-17 (`Asia/Ho_Chi_Minh`). Origin: `agent_review`. Không thay đổi `demo_v9/`, `v6_demo/`, `data/raw/`, `staging/huy-step7-bundle-v10-001..003/`, các cổng `8515`/`8529`, và không stage/commit/push.

## 1. Kiến trúc & tệp đã tạo mới

- Launcher gốc repo: [Mo_Demo_V10.cmd](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/Mo_Demo_V10.cmd) (cổng mặc định `8531`, ưu tiên `VTLS_PYTHON`, `.venv-v6-model`, `.venv-stage1`, `.venv`, `py -3.11`).
- Thư mục ứng dụng độc lập `demo_v10/`:
  - [launch.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/launch.py) & [sitecustomize.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/sitecustomize.py): khởi chạy cổng `8531` (bảo vệ `8515`, `8524–8526`, `8529`, `8530`), tách `HF_HOME` sang `.runtime/v10/hf-home` để không xung đột `sitecustomize.py`, hỗ trợ `--bundle-dir`, `--model-cache`, `--hf-hub-cache`, `--reranker-snapshot`.
  - [data_config.json](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/data_config.json) & [bundle_loader.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/bundle_loader.py): khóa SHA-256 `dataset/candidate_manifest.json` (`2979da70ad465bca9be0f26573b70648b05ae8c2eb9cd113365ab702bee4bb50`) và `bm25/index_manifest.json` (`3e95ea60b8036eb531ac6a91a1a3651dbe322c851cc5e97fb3a7efa3dcc6513e`), map `SRC-001..SRC-007` sang `law_id` (tổng 2.824 bản ghi), tìm model cache qua `VTLS_MODEL_CACHE` / `HF_HUB_CACHE` / cache nội bộ repo (không fix cứng ổ `G:\`).
  - [v10_envelope.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/v10_envelope.py): chuẩn hóa envelope thống nhất cho đủ 5 record type (`chunk.v1`, `source-retrieval.v1`, `table-retrieval.v1`, `qcvn-sign-entry.v1`, `annex-structured-rule.v1`), đọc `headers`/`merged_grid` + `header_cell_ids`/`merged_grid_cell_ids` cho bảng TT 35 (kể cả fallback giải mã `rg_*` cho `tr_c5aaaafa...` Trang 128), giữ `contexts`, `required_read`, `source_proofs`, `linked_images`, `temporal_split_note`, và kiểm allowlist/root containment cho ảnh PNG tại `dataset/images/`.
  - [v10_vectors.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/v10_vectors.py): tự động bật đủ 4 mode (`bm25`, `dense`, `hybrid`, `hybrid_rerank`) khi có `dense/` khớp 2.824 bản ghi và nạp được PyTorch + `BAAI/bge-m3` (`5617a9f61b028005a4858fdac845db406aefb181`) + `BAAI/bge-reranker-v2-m3` (`953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`). Khi thiếu `dense/`, thiếu cache hoặc lỗi PyTorch, tắt 3 mode vector và trả `HTTP 503` với `detail.code == "MODE_UNAVAILABLE"` (không fallback sang BM25).
  - [ranking.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/ranking.py) & [compose.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/compose.py): kế thừa pool mở rộng của Hoàng (`12 + 6`, trace Top-60) trong `ranking.py`, đồng thời bảo vệ nhóm tốc độ TT 38 (`Q152`/`Q153`) tại `compose._complete()` để khi `status == "clarify"` vẫn mở rộng qua `extra` và giữ đủ các đoạn trích đối chiếu.
  - [app.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/app.py), [demo.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/demo.py), [candidate.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/candidate.py), [service.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/service.py), [deadline_workers.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/deadline_workers.py): API FastAPI hoàn chỉnh với `/api/status`, `/api/corpus`, `/api/search`, `/api/records/{rid}`, `/api/images/{rid}/{image_name}` (`Content-Type: image/png`), `/sources/{rid}/{index}`, `/sources/{rid}/{index}/original` và worker timeout 30s (TC-11).
  - [web/index.html](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/web/index.html), [web/styles.css](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/web/styles.css), [candidate.js](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/candidate.js): giao diện 2 tab (`Tra cứu` + `So sánh & đánh giá`), bộ lọc 7 văn bản + 5 loại bản ghi, nhãn `v10-candidate.3 | 2.824 bản ghi | Snapshot 2025-01-01 | experimental / pending_review`, renderer thẻ biển báo + ảnh PNG + locator Công báo + SHA-256, renderer bảng `table-retrieval.v1`, và hộp cảnh báo `temporal_split_note`.
  - [tests/test_v10.py](file:///C:/Users/Admin/.gemini/antigravity/worktrees/Legal%20Semantic%20Search/create_demo_v10/demo_v10/tests/test_v10.py): bộ test unit và FastAPI `TestClient`.

## 2. Kết quả kiểm thử tự động (`.venv-stage1`)

Lệnh đã chạy:

```powershell
.\.venv-stage1\Scripts\python.exe -X utf8 -B -m unittest discover -s demo_v10/tests -v
```

Kết quả: **10/10 PASS** (`47.543s`):

- `test_pinned_sha256_locks_and_tamper_rejection`: PASS — xác minh SHA-256 `2979da70...` và `3e95ea60...`, từ chối manifest bị sửa.
- `test_ranking_expanded_pool_12_plus_6_and_top60_trace`: PASS — xác minh pool `12 + 6 = 18` ứng viên và trace Top-60.
- `test_compose_tt38_q152_q153_clarify_protection`: PASS — xác minh `Q152` (2 trích đoạn) và `Q153` (3 trích đoạn) không bị tụt khi `status == "clarify"`.
- `test_status_and_corpus_7_laws_5_types`: PASS — 2.824 bản ghi, 7 nguồn (`SRC-001..SRC-007`), 5 loại bản ghi, 0 đường dẫn Windows rò rỉ trong JSON.
- `test_filter_by_7_laws_and_5_record_types`: PASS — lọc đủ 7 `law_id` và 5 `record_type`; `record_type` không hợp lệ trả `422`.
- `test_4_modes_when_dense_and_cache_available`: PASS — tự động phát hiện `dense/` và cache model cục bộ, bật đủ 4 mode (`bm25`, `dense`, `hybrid`, `hybrid_rerank`) và chạy `evidence_rerank=true` trả 18 ứng viên + trace 60.
- `test_read_all_5_record_types_and_special_records`: PASS — đọc đầy đủ `NĐ 168 Đ7 K7 a/c/d`, `P.103a`, bảng TT 35 (`tr_01bde918...`, `tr_c5aaaafa...`), `source-retrieval.v1`, `annex-structured-rule.v1` (`ar_791fe916...`), và `Điều 31 K1/K2` (`c_3832ec9c...`, `c_ff93ef71...`) có `temporal_split_note`.
- `test_image_route_allowlist_and_traversal_protection`: PASS — `p01_p089_Hinh_B_3.png` trả `200` (`image/png`), path traversal (`..%2f`, `..%5c`, `../`, `evil..png`, `not_png.txt`) và ảnh không thuộc allowlist của record bị chặn `400`/`403`/`404`.
- `test_missing_dense_dir_returns_503_mode_unavailable_no_fallback`: PASS — khi thiếu `dense/`, `bm25` vẫn `ready`, cả 3 mode vector trả `503` với `detail.code == "MODE_UNAVAILABLE"`.
- `test_torch_load_failure_returns_503_mode_unavailable_no_fallback`: PASS — giả lập lỗi nạp `torch` và thiếu cache model đều vô hiệu hóa an toàn 3 mode vector, không fallback sang BM25.

## 3. Kết quả kiểm trình duyệt thật (`http://127.0.0.1:8531/`)

- Khởi chạy qua `demo_v10\launch.py --port 8531 --no-browser` với `.venv-stage1`; cả 4 mode đạt trạng thái `Sẵn sàng` (`BM25 v10`: 2.01 s, `Dense v10`: 11.24 s, `Hybrid RRF v10`: 11.24 s, `Hybrid + Reranker v10`: 6.05 s).
- **Truy vấn `Biển báo P.103a cấm xe ô tô`** (Hybrid RRF): Top-1 `QCVN 41:2024/BGTVT > Phụ lục B > B.3`. Mở `Đọc căn cứ` hiển thị thẻ biển báo (`P.103a`, `P.103b`, `P.103c`), ảnh PNG `/api/images/qse_aeaac258.../p01_p089_Hinh_B_3.png` tải `HTTP 200` (`419.98x119.88 px` trong thẻ chi tiết), caption, locator `Công báo Phần 1 · Trang PDF 89`, SHA-256 `4a6dcaf21727cede145424d1d3b171a0eb3f75caec281e6168a58cd8b092ee1b`, và liên kết `/sources/...` mở trang trích dẫn thành công.
- **Truy vấn `NĐ 168 Điều 7 Khoản 7`**:
  - Chuỗi ngắn `"NĐ 168 Điều 7 Khoản 7"` (chưa bật bộ lọc văn bản) không đưa `168/2024/NĐ-CP` vào Top 10 do chỉ mục lưu số hiệu chuẩn `168/2024/NĐ-CP` thay vì chữ viết tắt `NĐ 168`.
  - Truy vấn hành vi đầy đủ (`"Người điều khiển xe mô tô thực hiện hành vi tại Điều 7 Khoản 7 điểm a, c, d Nghị định 168 bị phạt tiền và trừ điểm như thế nào?"`) dưới `Hybrid + Reranker v10` trả các điểm `đ, d, c, a, b` của `168/2024/NĐ-CP > Chương II > Mục 1 > Điều 7 > Khoản 7` tại các hạng 1–4 và 6; mở `Đọc căn cứ` hiển thị đủ `Nguyên văn`, `Ngữ cảnh từ nguồn`, 5 mục `Bắt buộc đọc kèm` và 5 liên kết proof DOCX.
- **Truy vấn `Mẫu số 01 Mẫu số 02 Phụ lục XXIV`** (BM25): mở `Đọc căn cứ` trên `35/2024/TT-BGTVT > Phụ lục XXIV > Trang 128` (`tr_c5aaaafa...`) hiển thị hộp cảnh báo phân tách thời kỳ hiệu lực (Mẫu 01 đến `2025-12-31` tại snapshot `2025-01-01`; Mẫu 02 từ `2026-01-01`).
- **Tab 2 (`So sánh & đánh giá`)**: chuyển tab hoạt động bình thường, hiển thị form so sánh và thông báo `experimental / pending_review`, 0 lỗi console/HTTP.

## 4. Ghi chú kiểm tra tiếp cho Codex

- Đã tắt server thử nghiệm trên cổng `8531` sau khi kiểm tra xong để giải phóng cổng cho `.\Mo_Demo_V10.cmd`.
- Thư mục `staging/huy-step7-bundle-v10-003/` hiện đã có sẵn `dense/` khớp 2.824 bản ghi nên `demo_v10/` tự động chạy đủ 4 mode khi có cache model; nếu chạy trên máy chưa có `dense/` hoặc không nạp được PyTorch, 3 mode vector sẽ tự động báo `503 MODE_UNAVAILABLE`.
