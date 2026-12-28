# Cài và mở Vietnamese Traffic Legal Semantic Search

Bản Simple v10-candidate.5, bộ dữ liệu .4, 2.830 bản ghi từ 7 văn bản tại 01/01/2025. Đây là demo local phục vụ Project 2.

## Khi đã cài xong

Nhấp đúp **Mo_Demo.cmd** hoặc chạy `.\Mo_Demo.cmd` từ PowerShell ở gốc repository. Mở http://127.0.0.1:8536/. Đợi từng phương pháp sẵn sàng trước khi so sánh. Dừng bằng Ctrl+C tại cửa sổ đã mở server. Muốn tự mở trình duyệt, thêm `--no-browser`. Nếu cổng bận, đừng tắt tiến trình khác. Chọn cổng trống như `.\Mo_Demo.cmd --port 8540`.

## 1. Chuẩn bị máy

- Đã thử trên Windows x64 26H2 build 26300, Intel i5-12450HX, 12 luồng, khoảng 12 GB RAM, Python 3.11.9 x64. Nên dùng 16 GB RAM trở lên và chỉ mở một bộ mô hình. Máy kiểm có thời điểm dùng trên 90% RAM.
- Dành ít nhất 10 GB trống cho ZIP, giải nén, cache model, venv và tệp tạm. Model khoảng 4,59 GB, dữ liệu tìm kiếm 178 MB và venv khoảng 1,03 GB, chưa tính cache pip.
- Cần mạng ở lần đầu để cài wheel và tải model nếu chưa có sẵn. Không cấp quyền quản trị hay tắt chính sách hệ thống. Nếu Windows chặn Torch, dùng máy được phép chạy.
- Mở PowerShell bằng tài khoản người dùng. Kiểm `py -3.11 -V`. Nếu Python Launcher không thấy Python, thay `py -3.11` bằng toán tử `&` và đường dẫn tuyệt đối tới python.exe 3.11 x64, ví dụ `& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"`.

## 2. Lấy mã và ba gói ngoài Git

Lấy bản Git `integration/v10-final-8536` đã tích hợp Simple cùng kết quả cuối kỳ, hoặc bản xuất từ đúng commit do nhóm bàn giao. Kiểm `git rev-parse HEAD` nếu dùng Git. Không dùng HEAD lịch sử `8b49508` hay trộn mã với ZIP nguồn Bước 2. Mở PowerShell tại gốc chứa `Mo_Demo.cmd` và [manifest gói](../config/v105-packages.json). Dùng đường dẫn ngắn.

Nhận ba ZIP qua kênh được cấp quyền ở [mục lục](DRIVE_INDEX.md). Chưa có URL tải cuối. Đặt cùng thư mục, không giải nén thủ công. Trình cài sẽ kiểm SHA-256, CRC và hash tệp.

| ZIP | Nội dung |
|---|---|
| vtls-bundle-v10-004.zip | Corpus, chỉ mục BM25, mapping, bằng chứng và ảnh |
| vtls-dense-v10-004.zip | Vector BGE-M3, mapping và manifest |
| vtls-evaluation-dev54-v105.zip | Nhãn, scorer, log HTTP Variant C và kết quả khóa cho giao diện |

```powershell
$packs = 'D:\VTLS packages'
$files = (Get-Content -Raw config/v105-packages.json | ConvertFrom-Json).packages
foreach ($entry in $files.PSObject.Properties) {
  $actual = (Get-FileHash -LiteralPath (Join-Path $packs $entry.Name) -Algorithm SHA256 -ErrorAction Stop).Hash
  if ($actual -ne $entry.Value.sha256) { throw "Sai SHA-256 $($entry.Name)" }
}
```

## 3. Cài thư viện và tài nguyên

Dùng thư mục gốc của mã Simple. Không kích hoạt venv cũ. Khi lệnh báo lỗi, dừng bước tương ứng và kiểm log trước khi tiếp tục.

```powershell
py -3.11 -I -m venv .venv-v10
$py = '.\.venv-v10\Scripts\python.exe'
& $py -I -m pip --isolated install --only-binary=:all: --index-url https://download.pytorch.org/whl/cpu torch==2.14.1 --no-deps
& $py -I -m pip --isolated install --only-binary=:all: -r requirements-v105-win-py311.txt
& $py -I -m pip check
& $py -I -B -c "import torch, transformers, bm25s, fastapi; print(torch.__version__, torch.ones(2)+1)"
& $py -I -X utf8 -B scripts/install_v105.py --packages $packs
& $py -E -s -X utf8 -B demo_v10/verify.py
```

Kết quả mong đợi gồm `No broken requirements found.`, Torch CPU, 2.830 bản ghi và Dense [2830, 1024]. Bộ cài xác minh ZIP trước khi giải nén, kiểm từng tệp, bỏ qua tệp trùng byte và dừng nếu đích đã có nội dung khác. Khi cài lại dùng cùng lệnh. Không sao chép venv giữa hai máy.

Nếu máy nhận không có mạng, cần wheelhouse đã chuẩn bị cho Windows x64 CPython 3.11, gồm Torch CPU đúng phiên bản. Chạy `& $py -I -m pip install --no-index --find-links 'D:\wheels' -r requirements-v105-win-py311.txt` thay cho hai lệnh tải. Bộ bàn giao này không kèm wheelhouse.

## 4. Chuẩn bị model một lần

Chọn một cách. Đích mặc định là `.model-cache-v10` trong thư mục ứng dụng. Script kiểm SHA-256 theo config/v105-assets.json, chỉ lấy tệp thiếu, từ chối ghi đè tệp sai. Không cần tài khoản trong mã.

**Có mạng** — tải trực tiếp các tệp công khai từ Hugging Face theo đúng revision.

```powershell
& $py -I -X utf8 -B scripts/prepare_v105_models.py --download
```

**Ngoại tuyến** — khi đã có cache hợp lệ, trỏ đến thư mục hub chứa `models--BAAI--bge-m3` và `models--BAAI--bge-reranker-v2-m3`. Mang theo cả blobs nếu hub dùng symlink.

```powershell
& $py -I -X utf8 -B scripts/prepare_v105_models.py --from-hub 'D:\HF cache\hub'
```

**Kiểm và chạy** — lệnh kiểm không tải. Nếu dùng cache riêng, truyền `--cache` cho script và đặt `$env:VTLS_MODEL_CACHE` thành cùng đường dẫn tuyệt đối trước khi mở demo. Đường dẫn tương đối khi mở bằng launcher được tính từ gốc ứng dụng.

```powershell
& $py -I -X utf8 -B scripts/prepare_v105_models.py
.\Mo_Demo.cmd
```

Launcher bật chế độ offline. Trong PowerShell thứ hai, kiểm bốn trạng thái `ready`.

```powershell
(Invoke-RestMethod 'http://127.0.0.1:8536/api/status').modes
```

## 5. Kiểm nhanh và tái tính điểm

Chọn Tra cứu, hỏi về biển P.103a và mở Đọc căn cứ. Chuyển qua So sánh & đánh giá, chọn gợi ý vượt tốc độ rồi chạy so sánh. Dev54 dùng nhãn có người rà với AI hỗ trợ. Test126 đã dùng chẩn đoán. Không suy độ chính xác pháp lý từ thứ hạng.

Để tái tính Variant C (8534) từ log, ở gốc ứng dụng chạy lệnh sau với đích chưa tồn tại. Không chạy mô hình.

```powershell
.\.venv-v10\Scripts\python.exe -I -X utf8 -B scripts/replay_v105.py --out .runtime/replay-local-001
```

Để tái tính [lượt nghiệm thu riêng 8536](evaluation/v105-final/README.md), cần gói nghiệm thu. Xem [phương pháp và giới hạn](evaluation/V10_SUMMARY.md). Tệp log nằm trong .runtime/v105/dev54-http.jsonl và tài nguyên dashboard trong evaluation/v105/display.

## 6. Xử lý lỗi

Bản hướng dẫn Variant C cũ trong ZIP được kiểm hash và lưu riêng ở `.runtime/v105/history/V10_SUMMARY.md`. Hướng dẫn hiện hành trong Git được giữ nguyên. Nếu bản lưu riêng bị lỗi hash, kiểm lại ở thư mục sạch.

- Launcher ưu tiên VTLS_PYTHON, sau đó .venv-v10, .venv-v6-model, .venv-stage1, .venv. Mở cửa sổ PowerShell mới nếu biến VTLS_ hoặc HF_HUB_CACHE cũ trỏ nhầm dữ liệu. Không dùng cache cá nhân mặc định để chữa lỗi lệch revision.
- Các tệp tìm kiếm phải nằm dưới .runtime/v105/bundle với dataset, bm25, dense cùng cấp. Bản triển khai mới không cần thư mục staging. Nếu SHA sai, đối chiếu gói, dùng đích mới và không sửa manifest.
- Kiểm BGE-M3 `5617a9f61b028005a4858fdac845db406aefb181` và BGE Reranker v2 M3 `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`. Tên thư mục snapshot phải chính xác. Nếu tệp hỏng, chuẩn bị lại ở đích sạch. Không dùng latest.
- 503 báo phương pháp chưa hoạt động. Kiểm log nạp và cache. 504 do hết thời gian chờ hoặc xử lý. Với worker đã dừng, đợi nạp lại. Hạn truy vấn Simple 90 giây, khác fixture TC-11 30 giây. Khi thiếu RAM, đóng các phiên model trùng do chính mình mở.
- Nếu chỉ thiếu bảng điểm, kiểm ZIP Dev54 và đường dẫn VTLS_EVAL_DIR. Không lấy bộ nhãn khác thay thế. Đừng sửa byte trong demo_v10 hoặc evaluation/v105 bằng công cụ chuyển xuống dòng.
