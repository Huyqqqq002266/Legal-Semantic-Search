# Sai số, độ trễ và giới hạn thẻ

## Truy hồi

So với BM25, Hybrid tìm thêm ít nhất một ID dương ở 6 câu vốn trắng Top-10 và có Hit@10 ở 54/54 câu. Tuy vậy, Recall@10 giảm ở Q014, Q119 và Q173. Trúng một căn cứ có thể đi cùng mất những căn cứ khác. Hybrid đạt đủ nhóm bắt buộc trong Top-10 ở 23/54 câu, so với 15/54 của BM25. Một nhóm cho phép nhiều ID thay thế. Xem [các cặp tăng giảm](mode-comparison.csv) và [từng câu](final-per-query.csv).

Reranker dùng cùng tập 10 ID, tăng Hit@1 ở 8 câu, giảm ở 3 và giữ ở 43. Recall@5 tăng từ 44,25% lên 50,33%. Đánh đổi chính nằm ở thời gian chờ.

## Thời gian

Đo HTTP trên Windows x64, CPU i5-12450HX, RAM khoảng 12 GB, một máy. Phân vị là phần tử thứ ceil(p × 54) khi sắp tăng, tức vị trí 27 và 52. Không cộng nạp worker hoặc câu làm nóng. Cột `search_ms` đo riêng tìm kiếm, `server_ms` đo trên server, `http_ms` đo từ client. Xem [log rút gọn](latency.csv).

| Phương pháp | Nạp worker (s) | p50 HTTP (ms) | p95 HTTP (ms) | Max HTTP (ms) |
|---|---:|---:|---:|---:|
| BM25 | 2,56 | 67,87 | 157,66 | 239,83 |
| Dense | 24,39 | 459,07 | 683,43 | 962,66 |
| Hybrid | 24,39 | 369,99 | 589,20 | 617,78 |
| Hybrid + Reranker | 9,65 | 7.444,04 | 10.950,08 | 14.920,53 |

Worker Dense phục vụ cả Hybrid. Không cộng hai lần thời gian nạp chung. Thứ tự khối cố định, tải nền và cache có thể ảnh hưởng. Thời hạn launcher 8536 là 90 giây, khác mốc 30 giây của lần đo cũ. Không kết luận một chế độ luôn nhanh hơn trên máy khác.

## Thẻ trả lời

| Mode | full | partial | clarify | related | Có nguồn ngoài Top-10 | Đủ nhóm qua bằng chứng nguồn | full thiếu bằng chứng |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 24 | 20 | 5 | 5 | 26 | 29 | 4 |
| Dense | 27 | 20 | 5 | 2 | 28 | 31 | 4 |
| Hybrid | 34 | 15 | 5 | 0 | 24 | 45 | 4 |
| Hybrid + Reranker | 34 | 15 | 5 | 0 | 24 | 45 | 4 |

Ứng dụng tự gán trạng thái. Kiểm nghiêm yêu cầu mỗi nhóm có một ID với tập cặp hash nguồn và trích đoạn khác rỗng, được bao phủ bởi bằng chứng chính hoặc đọc kèm. Cột `strict_n` dùng phép kiểm này, `exact_n` đối chiếu ID, `kit_n` cho phép một trong hai. Các cột có thể giao nhau. Hybrid có 2 thẻ dẫn cả ID đã chấm 0. Một nhóm có thể gom hai bảng giải quyết các vế khác nhau như Q138. Cần đọc lại từng vế và ngoại lệ trước khi đánh giá thẻ. Hit@10 và trạng thái full đều chưa chứng minh đạt 90% câu trả lời đúng, đủ và có nguồn.
