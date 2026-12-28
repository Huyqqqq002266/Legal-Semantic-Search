# Nghiệm thu Project 2 · Dev54 ngày 28/12/2026

Bản cài sạch Simple 8536 dùng v10-candidate.4, 2.830 bản ghi, 7 nguồn và snapshot 01/01/2025. Đây là kết quả trên tập phát triển. Test126 từng dùng chẩn đoán, không còn là phép thử mù độc lập.

| Phương pháp | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Hit@1 | p50 HTTP (ms) | p95 HTTP (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 29,81% | 42,96% | 0,6107 | 0,4354 | 25/54 | 67,87 | 157,66 |
| Dense | 38,11% | 52,89% | 0,7328 | 0,5551 | 35/54 | 459,07 | 683,43 |
| Hybrid RRF | 44,25% | 58,21% | 0,8812 | 0,6444 | 43/54 | 369,99 | 589,20 |
| Hybrid + Reranker | 50,33% | 58,21% | 0,9414 | 0,6868 | 48/54 | 7444,04 | 10950,08 |

Hybrid tăng **15,25 điểm phần trăm Recall@10** so với BM25. Trong 54 câu, 29 câu tăng, 22 hòa và 3 giảm. Reranker đưa Hit@1 từ 43/54 lên 48/54, giữ nguyên tập Top-10 ở 54/54 câu. Chi phí p95 tăng khoảng 10,36 giây so với Hybrid.

Trong 216 phản hồi, 216 có cùng danh sách ID theo thứ tự, nguồn và trạng thái thẻ như [Variant C trên 8534](../V10_SUMMARY.md). Có khác biệt về thông tin bản dựng, thời gian và trường results của một phản hồi. Không suy hai lượt đo giống từng byte.

## Giao thức

- POST `/api/search` tuần tự theo khối BM25, Dense, Hybrid rồi Hybrid + Reranker. Mỗi khối chạy một lượt làm nóng riêng trước 54 truy vấn, Top-10, không lọc, cùng thứ tự câu. Kiểm ready nằm ngoài thời gian HTTP. Giữ lượt đầu kể cả khi lỗi, tính danh sách rỗng cho lỗi. Cả 216 lượt đều thành công, không hết hạn hay chuyển mode.
- 54 câu, 18 nhóm ý định. Người rà có AI hỗ trợ. Trong 386 cặp đã chấm, 237 bắt buộc (2), 102 bổ trợ (1), 47 không liên quan (0). Tổng 339 cặp dương. ID chưa chấm không nhận điểm và vẫn mang trạng thái chưa chấm.
- Recall@K chia số ID dương phân biệt trong K kết quả cho số ID dương đã biết của câu. Hit@K xét có ít nhất một ID dương. RR@10 lấy nghịch đảo hạng dương đầu hoặc 0 khi không trúng. DCG dùng (2^grade − 1)/log₂(rank + 1), IDCG dùng mười mức cao nhất đã biết. Lấy trung bình theo câu. Chỉ chấm kết quả trả về, tách mục đọc kèm và thẻ.
- Hybrid có chuẩn hóa, giữ ứng viên Dense và điều chỉnh theo miền. Reranker cũng có đối chiếu điều kiện. So sánh phản ánh cấu hình ứng dụng trọn vẹn. Không quy toàn bộ mức tăng cho riêng RRF hoặc Cross-Encoder.

## Bằng chứng

[Bảng tổng hợp](final-metrics.csv) · [216 dòng theo câu](final-per-query.csv) · [So sánh cặp](mode-comparison.csv) · [18 nhóm theo mode](intent-analysis.csv) · [Độ trễ](latency.csv) · [Phân tích giới hạn](analysis.md)

[Manifest công khai](manifest.json) ghi hash đầu vào và đầu ra. Bảng theo câu bỏ nguyên văn câu hỏi. Bảng thời gian bỏ mốc giờ, thông tin bộ nhớ và nội dung lỗi. Ba bảng khác giữ nguyên byte. Các cột `old_http_ms` thuộc 8534. Mã câu kết nối các bảng mà không cần công bố hồ sơ người rà.

## Tái lập

1. Cài theo [hướng dẫn](../../RUNNING_DEMO.md) để chạy demo và tái tính Variant C. Để kiểm lượt 8536, cần thêm gói giới hạn truy cập `v10-final-acceptance-review.zip` (SHA-256 `078915a58954e43d135e5c72e34e91cb917b95558daa53d52c8a2cef67430eb7`) từ người bàn giao. Kiểm bằng `Get-FileHash` trước khi giải nén riêng.
2. Từ thư mục chứa `analyze.py` của gói, dùng đích mới. Phép tính đọc log và bộ chấm kèm theo, không chạy inference.

```powershell
py -3.11 -I -X utf8 -B analyze.py replay-check
Get-FileHash .\replay-check\*.csv -Algorithm SHA256
```

3. So với `original_sha256` trong manifest. Để kiểm bản công khai, loại đúng cột `omitted`, giữ thứ tự hàng và so giá trị từng ô còn lại. Nếu chỉ có Git, có thể tính lại trung bình các cột r5, r10, mrr và ndcg theo mode, đếm hit1_n và tính phân vị HTTP từ bảng từng câu. Chấm lại từ nhãn cần gói có phân quyền.
