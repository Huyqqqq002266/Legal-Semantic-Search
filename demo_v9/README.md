# Demo v9 — baseline 8529 được theo dõi trong Git

Đây là source của baseline 8529, **2.374 bản ghi / 7 nguồn / snapshot 01/01/2025**. Giao diện hai tab, Top-K 3–10, bộ lọc văn bản, thẻ trả lời và Đọc căn cứ giữ nguyên. BM25, Dense BGE-M3, Hybrid RRF và Hybrid + Reranker dùng runtime gốc. Việc tích hợp source không sửa xếp hạng hoặc nâng trạng thái xác minh pháp lý.

## Mở sau khi đã chuẩn bị

Từ gốc repository:

```powershell
.\Mo_Demo_V9.cmd
```

Cổng mặc định **8530**. Giữ terminal đang chạy; dừng bằng Ctrl+C. Có thể đổi cổng bằng `--port 8531`. Launcher báo lỗi khi cổng bận, không dừng tiến trình khác. Các cổng baseline 8515, 8524, 8525, 8526 vẫn được bảo vệ theo mã gốc. `Mo_Demo_V6.cmd` tiếp tục dành cho v6.

Launcher ưu tiên `VTLS_PYTHON`, rồi `.venv-v6-model`, `.venv`, sau cùng `py -3.11`. Kiểm đúng môi trường trước khi chạy. Thấy trang web chưa đồng nghĩa cả bốn mode sẵn sàng: cần chờ trạng thái từng mode. Thiếu model hoặc lỗi backend trả lỗi, không fallback sang BM25.

## Chuẩn bị dữ liệu một lần

Clone repository chưa có hai ZIP dữ liệu v9 hoặc weights. Nhận gói baseline từ Huy, rồi chạy:

```powershell
.\Mo_Demo_V9.cmd --baseline-zip 'D:\handoff\baseline-8529-20261215-195848+0700.zip' --prepare-only
```

Thay đường dẫn ví dụ bằng gói thật. SHA-256 gói gốc:

```text
c144c924cc90a2dbb4b38daa494bf6f278db4e33d3d89120984804300b98318d
```

Bộ chuẩn bị chỉ lấy hai ZIP đã ghim, không dùng source hoặc nhãn trong gói thay thế source Git. ZIP được giữ tại `artifacts/v9/` (Git bỏ qua); bundle sinh trong `demo_v9/repo/staging/project2-structured-candidate-001/bundle/` (Git bỏ qua). Có thể chỉ định `--artifacts-dir` hoặc `VTLS_V9_ARTIFACTS` nếu đã có hai ZIP gốc:

| Tên ZIP | SHA-256 |
| --- | --- |
| vtls-project2-structured-corpus-001.zip | d84f0d98e17fd6a511a3921b17c1608332ab18fccdc44792bedd95a3ee9c2bb4 |
| vtls-project2-structured-retrieval-001.zip | 7730917845983afcf3dba4d17fdd3f0787b657acbf6a5f46e6dc8872e3228324 |

Sai hash, thiếu gói, ZIP không an toàn hoặc binding không khớp sẽ dừng. Thư mục chuẩn bị được thay nguyên tử sau khi kiểm; không ghi đè bundle đang có. Nếu bundle hiện có lỗi, giữ nó để chẩn đoán và chuẩn bị trong bản clone mới.

## Python và model

Mốc được bàn giao: Windows x64 / Python 3.11.9, Torch 2.14.1+cpu, Transformers 5.19.0. Lock gốc nằm trong `portable/requirements-runtime.lock.txt`, metadata môi trường trong `portable/environment-lock.json`. Không tự nâng phiên bản khi cài lỗi. Chưa tuyên bố cài sạch Windows hoặc tải weights đã được thử trong lần tích hợp này.

Nếu chưa có môi trường:

```powershell
py -3.11 -m venv .venv-v9
$py = '.\.venv-v9\Scripts\python.exe'
& $py -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
& $py -m pip install -r demo_v9/portable/requirements-runtime.lock.txt
& $py -m pip check
$env:VTLS_PYTHON = (Resolve-Path $py).Path
```

Dùng cache có sẵn đúng revision nếu có. Chỉ khi cần tải mới, gọi rõ ràng:

```powershell
& $env:VTLS_PYTHON demo_v9/portable/setup_models.py --cache '.model-cache-v9'
$env:HF_HOME = (Resolve-Path '.model-cache-v9').Path
$env:VTLS_RERANKER_SNAPSHOT = Join-Path $env:HF_HOME 'reranker/953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
.\Mo_Demo_V9.cmd
```

Hoặc truyền `--hf-home` và `--reranker-snapshot` khi mở. Không commit model cache. RUN dùng offline, không tự tải model. BGE-M3 revision `5617a9f61b028005a4858fdac845db406aefb181`; Reranker revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`. Nếu Windows chặn DLL, giữ nguyên lỗi để xử lý môi trường; launcher không đổi chính sách Windows.

## Tổ chức source và kiểm chứng

`repo/staging/` bên trong **demo_v9** là layout tương đối được giữ để các module đã ghim và manifest tiếp tục khớp; nó được Git theo dõi và không phải thư mục `/staging/` thử nghiệm ở gốc repo. Toàn bộ 25 file runtime/config/web và 5 file hỗ trợ gốc được kiểm bằng `source-manifest.json`. Muốn sửa chúng cần phát hành revision mới và cập nhật manifest với bằng chứng, không tắt kiểm hash.

`portable/prepare.py` và `launch.py` là lớp tích hợp mới. State/log nằm ở `.runtime/v9/`; không ghi vào source. Dữ liệu đánh giá Dev/Test không được đưa vào đường runtime. Các query lịch sử nằm sẵn trong ZIP chỉ mục chỉ phục vụ seal validation.

```powershell
python -B -m unittest discover -s demo_v9/tests -v
& $env:VTLS_PYTHON -B demo_v9/verify.py
```

Lệnh thứ hai cần artifact đã chuẩn bị và NumPy, kiểm consumer, tập ID corpus/BM25/Dense, thứ tự và vector (2374,1024). Nó không chạy model hoặc đánh giá độ chính xác. Dense dùng cosine NumPy cục bộ, không mô tả là Qdrant live.

## Giới hạn giữ nguyên

Corpus experimental, release_eligible=false; các nhãn proposed không thành ground truth độc lập. Vẫn có ca thiếu chế tài/điều kiện, DAT và thẻ nhiều vế chưa đủ. Tích hợp này không giải quyết các lỗi nội dung đó, không tuyên bố độ chính xác 90%. Tab đánh giá không được gắn số v6 cho v9. Xem biên bản `docs/handoff/V9_Source_Integration_2026-12-16.md` cho phạm vi kiểm thực tế.
