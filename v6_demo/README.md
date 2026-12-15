# Chạy demo tìm kiếm v6

## Chạy từ workspace VS Code trên Windows

Nhấp đúp **Mo_Demo_V6.cmd** ở gốc repository. Launcher dùng venv Python 3.11 64-bit có sẵn, kiểm SHA-256 và sidecar của hai gói, mở trình duyệt mặc định và nạp nền các chế độ. Giao diện chọn Hybrid RRF khi sẵn sàng nếu người dùng chưa tự chọn chế độ. Task **Legal Search v6: Chạy demo** trong **Tasks: Run Task** cho cùng đường chạy.

**Mo_Demo_V6.cmd** ưu tiên cổng **8501**. Có thể chọn cổng khác bằng `.\Mo_Demo_V6.cmd --port 8503`. Launcher mở lại demo tương thích đang nghe ở cổng được chọn. Nếu cổng bận vì một ứng dụng khác, launcher báo rõ và in URL thay thế. Máy thiếu model hoặc bị chặn PyTorch có thể nhấp **Mo_Demo_V6_BM25.cmd** để chỉ nạp BM25, với cổng ưu tiên 8502. Chạy bằng terminal Windows thông thường, không chọn Run as administrator. Khi worker báo WinError 4551, thông báo của Windows vẫn hiện để phân biệt với thiếu cache.

Hybrid chạy BGE-M3 đã ghim và hợp nhất theo RRF k=60. Tùy chọn **Ưu tiên điều kiện áp dụng khi hỏi về khoảng cách** tắt mặc định và chỉ dùng với Hybrid RRF. Tùy chọn dựa trên hàng bảng có proof và điều kiện nguồn. Với câu so sánh nhiều tốc độ, giữ thứ tự RRF gốc. Hybrid + Reranker dùng cross-encoder chấm lại 10 ứng viên đầu của RRF. Nếu yêu cầu hơn 10 kết quả, các vị trí sau giữ thứ tự RRF. Ngân sách 10 ứng viên giới hạn tải CPU và vẫn chịu deadline 30 giây.

**Câu trả lời từ kết quả hạng 1** hiện trích đoạn, điều kiện áp dụng và nút mở căn cứ trên danh sách xếp hạng. **Ưu tiên căn cứ khớp câu hỏi** bật sẵn trong giao diện cho cả bốn chế độ. Có thể bỏ chọn để xem thứ hạng gốc khi các tùy chọn thử nghiệm đều tắt. Guided đối chiếu điều kiện với nguồn trong bộ v6, gồm đèn mũi tên, loại đường, giấy phép, tuổi sát hạch và khoảng cách. Khi cần, giao diện yêu cầu chọn phương tiện hoặc báo thiếu căn cứ. Bảng tốc độ liên kết với ô và trang PDF chứa giá trị.

Trong chế độ **Hybrid + Reranker**, có thể bật **Kiểm điều kiện có căn cứ sau Reranker (thử nghiệm)**. Bản gốc vẫn là mặc định. API dùng `mode=hybrid_rerank` và `prefer_conditions=true` để bật. Kiểm trước khi cắt kết quả hiển thị trên tối đa 30 ứng viên RRF. Chỉ 10 ứng viên đầu nhận điểm cross-encoder, phần còn lại giữ điểm RRF. Các bản ghi có thể được đưa lên khi có căn cứ từ hàng bảng, điều kiện thời tiết hoặc phạm vi phương tiện của cùng hành vi. Trạng thái chỉ nói về tình tiết mà công cụ kiểm được. Ví dụ, khớp khoảng tốc độ nhưng thiếu tình tiết mặt đường vẫn là **Chưa đủ thông tin**. API giữ điểm gốc, hạng trước kiểm, lý do và locator nguồn. Trace chỉ có ở đường chạy thử nghiệm.

Trên workspace này, lối mở đầy đủ ưu tiên `.venv-v6-model\Scripts\python.exe`. Venv riêng dùng Torch 2.14.1+cpu và Transformers 5.19.0 đã có trong Python 3.11 của Windows, cùng các gói web và BM25 cài từ wheel cục bộ. Worker model dùng venv của launcher qua cơ chế spawn của Python. Khi thiếu venv riêng, launcher thử venv QA, nơi Windows có thể chặn `torch_python.dll`. Dữ liệu và revision các mô hình vẫn lấy từ các gói đã ghim. Báo cáo và lệnh tái tạo trên workspace này nằm trong `staging/v6-torch-diagnosis-001/REPORT.md`.

Chuẩn bị môi trường một lần theo lockfile khi chưa có venv/cache. Máy này đã có venv và hai snapshot. Launcher mở hằng ngày ở chế độ offline. Có thể đặt `HF_HOME` cho cache BGE-M3 và `VTLS_RERANKER_SNAPSHOT` cho thư mục snapshot 953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e của cross-encoder. Cache chuẩn do Hugging Face quản lý cũng được đọc. Bước tải cache, nếu cần trên máy khác, làm riêng theo hướng dẫn mô hình bên dưới.

Launcher nạp nền BM25, Dense và Hybrid RRF. Chọn chế độ Reranker và bấm **Nạp trước chế độ đã chọn**, hoặc truyền `--preload-reranker` cho launcher để nạp Cross-Encoder ngay khi mở. Nếu đóng gói demo riêng khỏi repository, đặt `VTLS_ASSET_ROOT` trỏ tới repository chứa PDF Công báo và cấu hình đường dẫn hai ZIP. Launcher vẫn kiểm dữ liệu theo SHA-256 đã ghim.

`POST /api/search` tính hạn 30 giây từ lúc API nhận yêu cầu. Khi tác vụ đang chạy hết hạn, tiến trình xử lý của chế độ đó bị dừng trước lúc trả HTTP 504. API tạo lại worker khi có yêu cầu mới. Sau timeout, chế độ vừa bị dừng có thể cần nạp lại. BM25 và nhóm chế độ model có tiến trình riêng.

Lệnh kiểm từ gốc repository. Dùng đúng URL launcher in ra và thư mục kết quả mới.

```powershell
$py = '.\.venv-v6-model\Scripts\python.exe'
& $py -X utf8 -B -m v6_demo.tests.live_http --base-url http://127.0.0.1:8502 --out staging/v6-live-http-replay
& $py -X utf8 -B -m v6_demo.tests.check_tc11 --out staging/v6-tc11-replay
```

Dataset `vtls-subset-experimental.v6-candidate.1`, snapshot **01/01/2025**, index `vtls-bm25s-subset.v2`, 139 target. Ứng dụng đọc gói đã niêm phong qua consumer v6. Bốn chế độ có trạng thái nạp riêng. [Ma trận phân công và biên bản kiểm](HANDOFF.md).

| Gói và sidecar cùng tên | SHA-256 ZIP |
|---|---|
| `vtls-bm25s-subset-v2-001.zip` | `00e966c92a655f6405a64f4cb352eef89252508ecb75e1bd6bce6f66a63538cb` |
| `vtls-retrieval-v6-hybrid-handoff-003.zip` | `679ee70838e228dd00dbe916e0ddb64a58c38c7173d5b0e5a83ed6150b053cb0` |

BM25 ZIP chứa cả dataset. Lấy gói này từ người giữ artifact v6. Handoff-003 và sidecar nằm trong `artifacts/` của nhánh tích hợp. Dùng cùng bộ ZIP cho mọi đường chạy.

## Đường chính trên Linux được phép chạy PyTorch

Từ worktree `integration/huy-hybrid-v6` trên máy trình bày hoặc máy của Hoàng, dùng CPython 3.11.9. Cài từ mạng được phép trước khi chuyển sang offline. Đặt `VTLS_BM25_ZIP` thành đường dẫn tuyệt đối tới file đã nhận.

```bash
export VTLS_BM25_ZIP=/path/to/vtls-bm25s-subset-v2-001.zip
export VTLS_HYBRID_ZIP="$PWD/artifacts/vtls-retrieval-v6-hybrid-handoff-003.zip"
run="$(mktemp -d)"
export VTLS_DEMO_RUNTIME="$run/runtime"
export HF_HOME="$run/model-cache"
export HF_HUB_DISABLE_TELEMETRY=1
python3.11 --version
python3.11 -m venv "$run/venv"
py="$run/venv/bin/python"
"$py" -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r v6_demo/requirements-model.txt
"$py" -m pip check
"$py" -B -c 'import torch; print(torch.__version__)'
unset HF_HUB_OFFLINE
"$py" -B -c "from huggingface_hub import snapshot_download; print(snapshot_download('BAAI/bge-m3', revision='5617a9f61b028005a4858fdac845db406aefb181', allow_patterns=['*.json','*.model','*.txt','pytorch_model.bin']))"
export HF_HUB_OFFLINE=1
export VTLS_VECTOR_BACKEND=local
"$py" -B -X utf8 -m uvicorn v6_demo.api:app --host 127.0.0.1 --port 8502
```

Ở terminal thứ hai cùng thư mục, đặt lại hai biến ZIP, `run` và `py` tới thư mục cùng venv vừa tạo. Mở [giao diện](http://127.0.0.1:8502/) hoặc chạy đối chiếu sau. Nạp Dense thực hiện encode thử một truy vấn trước khi báo sẵn sàng. Hybrid dùng lại model đã nạp.

```bash
"$py" -B -X utf8 -m v6_demo.smoke --bm25 "$VTLS_BM25_ZIP" --hybrid "$VTLS_HYBRID_ZIP" --modes bm25 dense hybrid --warm-repeats 5 --out "$run/smoke-linux"
```

Nếu cần thử reranker riêng, tải trước `BAAI/bge-reranker-v2-m3` revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` vào cache bằng `snapshot_download` ở bước chuẩn bị. Với lệnh gọi Uvicorn trực tiếp, đặt `VTLS_ENABLE_RERANK=1` rồi thêm `hybrid_rerank` vào smoke. Khi chạy qua launcher profile đầy đủ, chế độ được bật trong lần mở.

### Profile Docker Compose và Qdrant

Dùng máy Linux có Docker Compose. Đường này chia sẻ cache model vừa tạo, mount hai thư mục ZIP và cache chỉ đọc, chỉ công bố cổng app trên loopback. Qdrant không công bố cổng ra host. Cấp quyền đọc cho user container đối với thư mục mount. Dừng app đang dùng 8502, hoặc đặt `VTLS_DEMO_PORT` thành cổng trống.

```bash
export VTLS_BM25_DIR="$(dirname "$VTLS_BM25_ZIP")"
export VTLS_HANDOFF_DIR="$(dirname "$VTLS_HYBRID_ZIP")"
export VTLS_MODEL_CACHE="$HF_HOME"
docker compose -f v6_demo/compose.yaml config
docker compose -f v6_demo/compose.yaml up --build -d
docker compose -f v6_demo/compose.yaml exec -T app python -B -m v6_demo.vector_store seed --bm25 /inputs/bm25/vtls-bm25s-subset-v2-001.zip --hybrid /inputs/handoff/vtls-retrieval-v6-hybrid-handoff-003.zip --url http://qdrant:6333
```

Chạy seed khi Qdrant đã lắng nghe. Chạy lại trên collection đúng trả `created=false` sau kiểm toàn bộ binding. Nếu collection sai khác, lệnh từ chối và giữ bản hiện có. Search online chỉ đọc collection `vtls_subset_v6_handoff003_b940c193b28b`, cosine chính xác, 1.024 chiều. Backend Qdrant chỉ sẵn sàng nếu vector khớp mapping. Handoff dùng NumPy, vì vậy khi thử profile Qdrant cần đối chiếu lại ID/hạng của ba câu và ghi chênh lệch nếu có.

## Dự phòng BM25 trên Windows

Chạy PowerShell ở worktree tích hợp. Đặt ZIP BM25 trong staging của repo gốc hoặc thay `VTLS_BM25_ZIP` bằng đường dẫn đã nhận. Nếu launcher không thấy Python 3.11, dùng đường dẫn đầy đủ đến `python.exe` của CPython 3.11.9 để tạo venv.

```powershell
$repo = Split-Path -Parent (git rev-parse --path-format=absolute --git-common-dir)
$run = Join-Path $repo 'staging/v6-demo-windows-local'
$env:VTLS_BM25_ZIP = Join-Path $repo 'staging/vtls-bm25s-subset-v2-001.zip'
$env:VTLS_HYBRID_ZIP = Join-Path (Get-Location).Path 'artifacts/vtls-retrieval-v6-hybrid-handoff-003.zip'
$env:VTLS_DEMO_RUNTIME = Join-Path $run 'runtime'
$env:VTLS_VECTOR_BACKEND = 'local'
$env:VTLS_ENABLE_RERANK = '0'
Get-FileHash -Algorithm SHA256 -Path $env:VTLS_BM25_ZIP,$env:VTLS_HYBRID_ZIP
New-Item -ItemType Directory -Force $run | Out-Null
py -3.11 -m venv (Join-Path $run 'venv')
$py = Join-Path $run 'venv/Scripts/python.exe'
& $py -m pip install -r v6_demo/requirements-bm25.txt
& $py -m pip check
& $py -B -X utf8 -m uvicorn v6_demo.api:app --host 127.0.0.1 --port 8502
```

Trong PowerShell thứ hai đã thiết lập `$py`, `$run` và hai đường dẫn ZIP, chạy:

```powershell
& $py -B -X utf8 -m unittest v6_demo.test_integration -v
& $py -B -X utf8 -m v6_demo.smoke --bm25 $env:VTLS_BM25_ZIP --hybrid $env:VTLS_HYBRID_ZIP --modes bm25 --warm-repeats 5 --out (Join-Path $run 'smoke-windows-001')
```

Máy Windows đã thử trả `WinError 4551` khi nạp `torch/lib/shm.dll` trong venv model. Đường Windows dự phòng chỉ cài dependency BM25. Dùng đường Linux cho các mode cần encoder.

## Kiểm giao diện và vận hành

- Mở demo và chọn **Nạp trước chế độ đã chọn**. `GET /healthz` kiểm tiến trình. `GET /api/ready?mode=bm25` kiểm riêng BM25. `GET /api/status` trả trạng thái từng mode và thời gian nạp. Restart app sau khi sửa lỗi nạp. Lỗi truy vấn có header `X-Request-ID`.
- Dùng ba nút câu mẫu. Mở **Đọc căn cứ**, **Ngữ cảnh**, **Bắt buộc đọc kèm** và **Nguồn và vị trí**. Đèn đỏ có 7 mục đọc kèm. Với câu tuổi, chọn 20 ở **Số kết quả** rồi tra cứu lại để mở target ngoài Top-10 có 16 mục đọc kèm. Khoảng cách có hàng 35 m và proof trang 7. API cũng mở trực tiếp qua `GET /api/records/{record_id}`.
- Dùng tham chiếu Hybrid hạng 1 cho đèn đỏ, hạng 6 cho tuổi và hạng 3 cho hàng 35 m sau khi Hybrid live. Smoke đọc run niêm phong để đối chiếu. Server tìm kiếm trực tiếp từ backend.
- Thiếu gói hoặc SHA sai phải giữ trang mở được và trả 503 cho mode. Câu rỗng, làm bánh và xe độ chế mơ hồ có thông báo riêng. API chỉ đọc corpus.
- CI chạy cài mới và test. Để chạy smoke dataset thực, kích workflow thủ công và cung cấp URL HTTPS được phép chia sẻ tới ZIP BM25 đã ghim. Phiên này chạy kiểm tương ứng cục bộ và chưa có lượt chạy GitHub Actions.

Các số đo trong smoke gồm thời gian nhận HTML, nạp backend, độ trễ HTTP và xử lý sau nạp. Kết quả này dùng cho nghiệm thu demo kỹ thuật.
