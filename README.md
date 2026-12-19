# Vietnamese Traffic Legal Semantic Search

Web tra cứu pháp luật giao thông bằng câu hỏi tiếng Việt, thực hiện **Project 2: BM25, Dense Retrieval, Hybrid Retrieval và Cross-Encoder Reranker**.

**Bản chính:** v10-candidate.3, **2.824 bản ghi / 7 nguồn / snapshot 01/01/2025**. Mã demo và giao diện hiện hành nằm trong `demo_v10/`; các prototype cũ được giữ riêng để đối chiếu.

## Mở demo

Sau khi chuẩn bị dữ liệu và model một lần, nhấp đúp **Mo_Demo.cmd** hoặc chạy từ gốc repository:

```powershell
.\Mo_Demo.cmd
```

Trình duyệt mở **http://127.0.0.1:8531/**. Chờ từng chế độ báo sẵn sàng và giữ terminal chạy; dùng **Ctrl+C** để dừng. Đổi cổng bằng `.\Mo_Demo.cmd --port 8532`. Không dùng lệnh Streamlit của prototype để mở v10.

**Máy mới:** xem [hướng dẫn cài đặt đầy đủ](docs/RUNNING_DEMO.md): Python 3.11, thư viện được ghim, hai ZIP corpus/Dense trên Drive, chuẩn bị bundle, cache model và kiểm tra trước khi mở. Clone Git chưa có dữ liệu và weights.

## Demo có những gì?

| Chức năng | Nội dung |
| --- | --- |
| Tra cứu | BM25, Dense BGE-M3, Hybrid RRF k=60, Hybrid + Reranker |
| Điều khiển | Top-K **3–10**, lọc văn bản và loại bản ghi |
| Thẻ trả lời | Trích đoạn có nguồn theo từng vế, điều kiện và phần còn thiếu |
| Đọc căn cứ | Nguyên văn, ngữ cảnh cha, mục đọc kèm, bảng/ảnh biển báo, mở nguồn và sao chép |
| So sánh | Cùng câu hỏi, Top-K, bộ lọc và cấu hình cho các chế độ |

Thẻ có thể lấy thêm căn cứ ngoài Top-K; phần đó được ghi riêng và không đổi hạng truy hồi gốc. Điểm BM25/cosine/RRF/Cross-Encoder khác thang đo, không so trực tiếp trị số. Tùy chọn pool 12 RRF + tối đa 6 Dense là thử nghiệm, tách khỏi cấu hình gốc.

## Dữ liệu và cấu hình

| Nguồn | Bản ghi |
| --- | ---: |
| Luật 36/2024/QH15 | 744 |
| NĐ168/2024/NĐ-CP | 877 |
| Luật Đường bộ 35/2024/QH15 | 256 |
| NĐ165/2024/NĐ-CP | 81 |
| TT38/2024/TT-BGTVT | 48 |
| TT51/2024/TT-BGTVT và QCVN 41:2024 | 463 |
| TT35/2024/TT-BGTVT | 355 |
| **Tổng** | **2.824** |

Bản ghi gồm điều khoản, vùng nguồn, bảng, biển báo và quy tắc phụ lục; số record không tương đương số điều luật hoặc độ phủ toàn văn. Demo phục vụ bằng BM25S và cosine NumPy cục bộ, **không phải Qdrant live**.

- Dense: `BAAI/bge-m3`, revision `5617a9f61b028005a4858fdac845db406aefb181`.
- Reranker: `BAAI/bge-reranker-v2-m3`, revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`.
- Thiếu model/vector hoặc lỗi nạp model: trả **503 MODE_UNAVAILABLE**, không fallback ngầm sang BM25.
- Corpus/BM25 v10 (tài liệu/gói nội bộ trên Drive) và Dense v10 (tài liệu/gói nội bộ trên Drive) giữ ngoài Git; checksum và lệnh chuẩn bị nằm trong hướng dẫn cài đặt.

## Kết quả đánh giá Project 2

**Chất lượng:** mẫu **12 câu Dev thuộc 7 nguồn**, với 54 qrels được AI rà kỹ thuật; chưa được người rà pháp lý xác nhận. Có 15 thành phần pending bị loại khỏi mẫu số và 42 câu Dev chưa có nhãn rà trong gói. **Độ trễ:** 54 yêu cầu/mode, gồm ghép thẻ và lỗi.

| Chế độ | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | p95 HTTP |
| --- | ---: | ---: | ---: | ---: | --- |
| BM25 | 0,3217 | 0,4490 | 0,6389 | 0,4101 | 191 ms |
| Dense | 0,3477 | **0,5464** | 0,5794 | 0,4731 | 1,06 s |
| Hybrid RRF | 0,4102 | 0,5297 | 0,6627 | **0,5099** | 590 ms |
| Hybrid + Reranker | **0,4269** | 0,4741 | **0,8056** | 0,5086 | 25,79 s |

Trong mẫu này, Hybrid hơn BM25 **8,07 điểm phần trăm Recall@10**; Dense có Recall@10 cao nhất, Reranker có MRR cao nhất. Trong 216 lượt HTTP có **215 thành công, 1 timeout** tại Q042/Reranker. Không quy các chỉ số này thành tỷ lệ câu trả lời đúng trên toàn bộ 180 câu hoặc mọi câu hỏi.

Xem [phạm vi và cách tái tính](docs/evaluation/V10_SUMMARY.md). Gói bàn giao Hùng (tài liệu/gói nội bộ trên Drive) và Long (tài liệu/gói nội bộ trên Drive) giữ trên Drive theo quyền hiện có.

## Tài liệu và mã nguồn

| Đường dẫn | Vai trò |
| --- | --- |
| `demo_v10/` | Demo chính: UI, API, worker, truy hồi và ghép căn cứ |
| `src/`, `schemas/`, `scripts/` | Pipeline, schema và công cụ |
| [Hướng dẫn chạy](docs/RUNNING_DEMO.md) | Cài đặt máy mới, chuẩn bị artifact/model và xử lý lỗi |
| [Trạng thái dự án](docs/PROJECT_STATUS.md) | Bản hiện hành, bằng chứng và giới hạn |
| [Đối chiếu các nhánh](docs/BRANCH_INTEGRATION.md) | Nhánh đã tích hợp và cách giữ prototype lịch sử |
| [Mục lục Drive](docs/DRIVE_INDEX.md) | Tổng quan, hướng dẫn, đánh giá và tài liệu thiết kế |
| [Phụ lục triển khai](docs/IMPLEMENTATION_V10.md) | Đối chiếu BRD/SRS/SDD/DDD với triển khai thực tế |
| `docs/archive/` | Bàn giao/prototype lịch sử; không phải bản chạy chính |
| `demo_v9/`, `v6_demo/` | Baseline v9/v6 giữ để quay lại |

Drive dự án (tài liệu/gói nội bộ trên Drive) và bảng đánh giá hiện hành (tài liệu/gói nội bộ trên Drive).

## Kiểm chứng và giới hạn

Hosted CI kiểm cú pháp source, baseline, chuẩn bị ZIP và fixture v10 không cần weights. Bộ kiểm v10 đầy đủ cần artifact/cache model; CI xanh không thay cho suy luận bốn model thật hoặc kiểm trình duyệt trên máy trình bày.

Corpus vẫn `experimental`, `applicability=pending_review`, `release_eligible=false`. Hạng 1 hoặc trạng thái full của bộ ghép không tự chứng minh câu trả lời đủ và đúng pháp lý. Test126 từng dùng chẩn đoán, không còn là test mù độc lập.

Không commit venv, cache, database hoặc bundle giải nén. Giữ raw, artifact, model pin và nhãn bất biến. Khi cập nhật main trên máy cá nhân, giữ thay đổi đang làm trước; không reset/clean chỉ để chạy demo.
