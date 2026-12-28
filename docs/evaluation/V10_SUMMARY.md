# Dev54 của v10-candidate.5

Xem [nghiệm thu chính thức 28/12/2026 trên 8536](v105-final/README.md). Bảng lịch sử trên giao diện giữ Variant C đo ở 8534, cùng kết quả truy hồi và thời gian đo riêng.

Bảng dùng log HTTP khóa của V105 cấu hình C. Mỗi chế độ có 54 câu với Top-10. Tái tính ngoại tuyến khớp 216 dòng và bốn hàng đang hiển thị. Không đo lại 216 truy vấn trên máy mới.

| Phương pháp | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Trúng hạng 1 | p50 / p95 HTTP (ms) |
|---|---:|---:|---:|---:|---:|---:|
| BM25 | 29,81% | 42,96% | 0,6107 | 0,4354 | 25/54 | 53 / 113 |
| Dense | 38,11% | 52,89% | 0,7328 | 0,5551 | 35/54 | 436 / 606 |
| Hybrid | 44,25% | 58,21% | 0,8812 | 0,6444 | 43/54 | 357 / 664 |
| Hybrid + Reranker | 50,33% | 58,21% | 0,9414 | 0,6868 | 48/54 | 11.524 / 25.154 |

Theo số chưa làm tròn, Hybrid cao hơn BM25 **15,25 điểm phần trăm Recall@10** trên Dev54. Reranker đổi thứ tự trong 10 ứng viên, tăng MRR và nDCG với chi phí phản hồi lớn hơn. Thời gian trong bảng thuộc lượt đo cũ. Mục so sánh trực tiếp trên giao diện hiển thị thời gian của truy vấn đang chạy.

## Cách đọc

54 câu thuộc 18 nhóm ý định, 348 thành phần. Có người rà với AI hỗ trợ. Trong 386 cặp đã chấm có 237 bắt buộc, 102 bổ trợ và 47 không liên quan. Hai mức dương (339 cặp) đều tính khi chấm Recall và thứ hạng trúng đầu tiên. Recall tính tỷ lệ ID dương tìm được trên số ID dương đã biết mỗi câu rồi lấy trung bình 54 câu. nDCG dùng gain 2^grade − 1 và discount log2(rank + 1). ID chưa chấm không có điểm trong scorer khóa, không phải quyết định người rà đã gán nhãn âm.

Hạng 1 có thể chỉ là căn cứ bổ trợ. Thẻ dùng thêm nguồn ngoài Top-10 và nội dung đọc kèm. Không suy số thẻ đúng hoàn toàn từ các chỉ số truy hồi. Dev54 không chứng minh chất lượng trên mọi câu hỏi. Test126 từng dùng chẩn đoán, không phải kiểm thử mù độc lập. Không có kết luận 90% hay xác minh pháp lý.

## Hồ sơ và tái tính

[Scorer và công cụ kiểm](../../evaluation/v105/) có trong Git. Sau khi [cài ba ZIP](../RUNNING_DEMO.md), nhãn và hồ sơ đối chiếu nằm trong `evaluation/v105/`, bảng trong `benchmark/` và `display/` bên dưới. Log Variant C nằm ở `.runtime/v105/dev54-http.jsonl`, SHA-256 `ca27dfbfc013ed87139e23c0eb87b915387c1c86929ed3ea30c99a07fe086245`. Không công bố bản gốc chứa hồ sơ rà.

Chạy từ gốc repo với Python 3.11. Dùng đích chưa tồn tại.

```powershell
py -3.11 -X utf8 -B evaluation/v105/verify.py
py -3.11 -X utf8 -B scripts/replay_v105.py --log .runtime/v105/dev54-http.jsonl --out .runtime/dev54-replay-local-001
```

Replay kiểm ràng buộc log, nguồn nhãn, cấu hình, thứ tự ID từng câu, trạng thái thẻ, điểm và hàng hiển thị. Không dùng mã câu hoặc nhãn để xếp hạng lúc tra cứu.
