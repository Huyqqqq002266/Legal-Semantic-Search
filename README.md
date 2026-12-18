# Vietnamese Traffic Legal Semantic Search

Tra cứu pháp luật giao thông bằng câu hỏi tiếng Việt. **Project 2: BM25, Dense, Hybrid và Reranker**, đánh giá chất lượng truy hồi và độ trễ.

**Demo chính: v10-candidate.3, 2.824 bản ghi từ 7 nguồn, snapshot 01/01/2025.** Người dùng chấp nhận mốc demo để bàn giao ngày 18/12/2026. Dữ liệu và nhãn giữ trạng thái rà soát thật; đây là demo học thuật, không phải dịch vụ cập nhật luật hiện hành.

## Mở demo hằng ngày

Sau khi chuẩn bị một lần, nhấp đúp **Mo_Demo.cmd**, hoặc chạy tại thư mục gốc:

```powershell
.\Mo_Demo.cmd
```

Mở **http://127.0.0.1:8531/** và chờ trạng thái từng mode. Giữ terminal chạy, dùng **Ctrl+C** tại terminal đó để dừng. Đổi cổng bằng `.\Mo_Demo.cmd --port 8532`; launcher không dừng dịch vụ khác để chiếm cổng.

`Mo_Demo_V10.cmd` mở cùng bản. Baseline v9 giữ tại `demo_v9/` và `Mo_Demo_V9.cmd` (8530); prototype v6 giữ nguyên. Không dùng lệnh Streamlit của prototype để mở v10.

## Chuẩn bị lần đầu trên Windows

### 1. Mã nguồn và Python

```powershell
git clone https://github.com/Huyqqqq002266/Legal-Semantic-Search.git
Set-Location .\Legal-Semantic-Search
py -3.11 -m venv .venv-v10
$py = '.\.venv-v10\Scripts\python.exe'
& $py -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
& $py -m pip install -r demo_v9/portable/requirements-runtime.lock.txt
& $py -m pip check
```

Nếu đã có repo, giữ thay đổi cá nhân trước khi chuyển sang main/cập nhật; không reset hoặc xóa worktree đang làm. Có thể đặt `VTLS_PYTHON` trỏ tới môi trường đang chạy được. Alias Mo_Demo.cmd nhận `.venv-v10`; launcher gốc còn hỗ trợ các venv cũ và `py -3.11`. Không cần kích hoạt venv hoặc chạy quản trị.

Lock trên là runtime được bàn giao cho v9/v10, với Torch 2.14.1+cpu và model pin dưới đây. Nếu cài lỗi, giữ log để kiểm môi trường, không tự đổi phiên bản model.

### 2. Hai ZIP dữ liệu

Tải vào `artifacts/v10/` trong repo:

| Gói | SHA-256 |
| --- | --- |
| [vtls-step7-bundle-v10-003.zip](https://drive.google.com/file/d/1LSaLRc2ZFkF8NNYgwJXOBqN4zCruhtrX/view) | `8f5ed682c7192619eb4032092f4206508454dfa706702b458ff771215f849566` |
| [vtls-step7-dense-v10-003.zip](https://drive.google.com/file/d/1HgL3POHN34rT_m4HoHMlgohlql1HHuRK/view) | `d27e5949026fdb08e5325d52098657a3d000f4df11bd5b4bff8b2d37fd83b02b` |

```powershell
& $py -B scripts/prepare_demo_v10.py --bundle-zip artifacts/v10/vtls-step7-bundle-v10-003.zip --dense-zip artifacts/v10/vtls-step7-dense-v10-003.zip
```

Bộ chuẩn bị kiểm checksum trước khi giải nén vào `staging/huy-step7-bundle-v10-003/`, hỗ trợ dấu phân cách Windows trong ZIP Dense, từ chối traversal/trùng tên, không ghi đè bundle hiện có hoặc xây lại vector. Đây là dữ liệu sinh cục bộ, không đưa vào Git. Có bundle đúng bản ở nơi khác thì mở với `--bundle-dir 'D:\duong-dan\bundle'`.

### 3. Model

Nếu đã có cache đúng revision, mở với `--model-cache 'D:\duong-dan\cache'`. Nếu chưa có, tải một lần qua mạng:

```powershell
& $py scripts/setup_v10_models.py --cache .model-cache-v10
```

| Thành phần | Model / revision |
| --- | --- |
| Dense | BAAI/bge-m3 — `5617a9f61b028005a4858fdac845db406aefb181` |
| Reranker | BAAI/bge-reranker-v2-m3 — `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e` |
| Hybrid | Reciprocal Rank Fusion, k=60 |

Khởi động/truy vấn demo chạy offline; chỉ lệnh tải model cần mạng. Không commit cache. Nếu gặp WinError 4551, cần xử lý môi trường Windows chặn DLL; launcher không thay chính sách bảo mật hoặc fallback ngầm sang BM25.

### 4. Kiểm tra và mở

```powershell
& $py -B demo_v10/verify.py
.\Mo_Demo.cmd
```

Verifier kiểm source manifest, consumer, corpus/BM25 và binding Dense 2824 × 1024; không đo độ chính xác hoặc suy luận model. Thiếu Dense/cache hay không nạp được model thì mode tương ứng trả **503 MODE_UNAVAILABLE**, BM25 vẫn độc lập.

## Demo thể hiện những gì?

- **Tra cứu:** bốn mode, Top-K **3–10**, lọc 7 văn bản và 5 loại bản ghi.
- **Thẻ trả lời:** trích đoạn có nguồn theo từng vế, điều kiện và phần còn thiếu. Căn cứ bổ sung ngoài Top-K được ghi riêng, không đổi hạng truy hồi gốc.
- **Đọc căn cứ:** nguyên văn, ngữ cảnh cha, nội dung bắt buộc đọc kèm, bảng/ảnh biển báo, mở nguồn và sao chép trích dẫn.
- **So sánh:** cùng câu hỏi, Top-K, bộ lọc, corpus và cấu hình. Không so trực tiếp điểm BM25/cosine/RRF/Cross-Encoder vì khác thang đo.
- **Thử nghiệm:** tùy chọn mở rộng pool 12 RRF + tối đa 6 Dense; phải phân biệt với cấu hình gốc.

Hạng 1 có thể sai. Trạng thái full của bộ ghép không phải nhãn người rà xác nhận. Có một phần căn cứ thì hiển thị phần đó và nêu phần thiếu.

## Dữ liệu

| Nguồn | Bản ghi |
| --- | ---: |
| Luật 36/2024/QH15 | 744 |
| NĐ168/2024/NĐ-CP | 877 |
| Luật Đường bộ 35/2024/QH15 | 256 |
| NĐ165/2024/NĐ-CP | 81 |
| TT38/2024/TT-BGTVT | 48 |
| TT51/2024/TT-BGTVT và QCVN 41:2024/BGTVT | 463 |
| TT35/2024/TT-BGTVT | 355 |
| **Tổng** | **2.824** |

Các loại: chunk.v1, source-retrieval.v1, table-retrieval.v1, qcvn-sign-entry.v1, annex-structured-rule.v1. Số bản ghi không phải số điều luật hay chứng nhận bao phủ toàn văn. Nội dung khác mốc snapshot giữ cảnh báo thời kỳ áp dụng.

## Đánh giá Project 2

Chất lượng dưới đây tính trên **12 câu Dev thuộc 7 nguồn và 54 qrels được AI rà kỹ thuật**, chưa được người rà pháp lý xác nhận. Còn 15 thành phần pending bị loại khỏi mẫu số, 42 Dev chưa có nhãn rà trong gói. Độ trễ tính trên 54 yêu cầu/mode, gồm ghép thẻ và cả lỗi.

| Mode | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | p95 HTTP |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0,3217 | 0,4490 | 0,6389 | 0,4101 | 191 ms |
| Dense | 0,3477 | **0,5464** | 0,5794 | 0,4731 | 1,06 giây |
| Hybrid | 0,4102 | 0,5297 | 0,6627 | **0,5099** | 590 ms |
| Reranker | **0,4269** | 0,4741 | **0,8056** | 0,5086 | 25,79 giây |

Hybrid hơn BM25 **8,07 điểm phần trăm Recall@10** trên mẫu này. Dense có Recall@10 cao nhất; Reranker có MRR cao nhất. Trong 216 lượt, 215 thành công; Q042/Reranker trả 504 sau 30,42 giây. Không quy các số này thành độ chính xác toàn bộ 180 câu hoặc câu bất kỳ.

[Hùng ZIP 17/12](https://drive.google.com/file/d/1yW3o7E-ZqBcEqs4CjbdDFX3frtJDjW3h/view) và [Long ZIP 17/12](https://drive.google.com/file/d/10R5M43q2no1VtLKu_xzGdsbeLyXhlgPI/view) giữ trên Drive theo quyền truy cập hiện có; không sao raw log/nhãn riêng tư lên repo công khai. Tải Long ZIP vào artifacts/evaluation rồi tính lại:

```powershell
& $py scripts/evaluate_v10_handoff.py --handoff-zip artifacts/evaluation/Long-20261217.zip
```

Bộ 180 câu chia Dev54/Test126 theo nhóm ý định. Test đã dùng chẩn đoán ở phiên trước, không còn là test mù độc lập. Bộ 100 câu cũ và 15 ca biên giữ riêng. Không đưa qrels vào đường runtime để lookup đáp án.

## Mã nguồn và tài liệu

| Đường dẫn | Vai trò |
| --- | --- |
| demo_v10/ | Demo chính, UI mới nhất, API/worker/truy hồi/ghép căn cứ |
| demo_v9/, v6_demo/ | Baseline/prototype để đối chiếu và rollback |
| src/, schemas/, scripts/ | Pipeline, schema và công cụ |
| docs/PROJECT_STATUS.md | Trạng thái hiện hành, phạm vi kiểm chứng |
| docs/DRIVE_INDEX.md | Mục lục tài liệu và gói bàn giao trên Drive |
| docs/IMPLEMENTATION_V10.md | Phụ lục triển khai cho BRD/SRS/SDD/DDD/nguồn |
| docs/archive/ | Bàn giao v9 đã công khai trước đây, giữ làm lịch sử |

[Tổng quan Drive](https://docs.google.com/document/d/1ortLo1PkcGKMuYs3LJdELTFN_cCLqldu8QxHCsettp0/edit) · [Hướng dẫn chạy](https://docs.google.com/document/d/1GiL-66sQ67ccSiVriM8q2UBV3o5mzCV-0DS0JRrqn0E/edit) · [Đánh giá](https://docs.google.com/document/d/1mQxvoYwI76XITvKgRZw1xTVLrTSoRCjN5EW4dw459Sw/edit) · [Phụ lục triển khai](https://docs.google.com/document/d/1husmYTnRoMZED2dQjGBYmHkM-m9a4mjM15kWQK61FzE/edit)

## Kiểm thử và giới hạn

```powershell
& $py -B -m unittest discover -s demo_v10/tests -v
```

Bộ kiểm v10 đầy đủ cần artifact và cache model. Hosted CI kiểm source, baseline, archive guards và fixture không cần weights; CI xanh không thay kiểm bốn model thật hay trình duyệt trên máy trình bày. Bằng chứng Windows Hùng giữ nguyên cả lượt timeout. Demo hiện dùng adapter bundle, BM25S và cosine NumPy cục bộ, không phải Qdrant live.

Corpus vẫn experimental, applicability=pending_review, release_eligible=false. Mốc demo không biến thành xác minh pháp lý. Raw, artifact và model pin giữ bất biến; không đưa venv/cache/database vào Git.
