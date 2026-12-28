# Vietnamese Traffic Legal Semantic Search

Project 2 tra cứu pháp luật giao thông bằng tiếng Việt. Bản chính trên nhánh tích hợp local là **v10-candidate.5-simple**, dùng 2.830 bản ghi của 7 nguồn tại mốc 01/01/2025. Corpus và hai chỉ mục giữ phiên bản v10-candidate.4.

Mục tiêu của Project 2 là so sánh cách tìm căn cứ theo từ khóa và theo nghĩa trên cùng câu hỏi. Phạm vi gồm Luật 35 và 36/2024/QH15, Nghị định 165 và 168/2024/NĐ-CP, Thông tư 35, 38 và 51/2024/TT-BGTVT, gồm nội dung QCVN 41 trong nguồn TT51. Bộ dữ liệu là tập ứng viên thử nghiệm, chưa xác minh hiệu lực từng điều khoản.

## Từ câu hỏi đến căn cứ

Trình duyệt gọi FastAPI trên máy cá nhân. Worker BM25S tìm theo từ khóa. Dense dùng BGE-M3 và vector cục bộ. Hybrid kết hợp hai kênh qua RRF với k=60, có xử lý truy vấn và quy tắc theo miền. Chế độ cuối dùng BGE Reranker v2 M3 xếp lại 10 ứng viên. Thẻ trả lời có thể đọc thêm ngoài Top-K, nối nguồn theo `record_id`. Không cần dịch vụ Qdrant.

## Cài lần đầu

Dùng Windows x64, Python 3.11 x64, khuyến nghị 16 GB RAM và ít nhất 10 GB đĩa trống. Lấy mã Simple cùng ba ZIP ngoài Git từ người bàn giao. [Danh mục tài nguyên](docs/DRIVE_INDEX.md) đang chờ URL và quyền truy cập. Đặt `vtls-bundle-v10-004.zip`, `vtls-dense-v10-004.zip`, `vtls-evaluation-dev54-v105.zip` trong cùng thư mục. Kiểm theo [manifest](config/v105-packages.json). Từ gốc bản mã mới, dùng PowerShell và dừng nếu một bước trả lỗi.

```powershell
$packs = 'D:\VTLS packages'
py -3.11 -I -m venv .venv-v10
$py = '.\.venv-v10\Scripts\python.exe'
& $py -I -m pip --isolated install --only-binary=:all: --index-url https://download.pytorch.org/whl/cpu torch==2.14.1 --no-deps
& $py -I -m pip --isolated install --only-binary=:all: -r requirements-v105-win-py311.txt
& $py -I -m pip check
& $py -I -B -c "import torch, transformers, bm25s, fastapi; print(torch.__version__, torch.ones(2)+1)"
& $py -I -X utf8 -B scripts/install_v105.py --packages $packs
& $py -E -s -X utf8 -B demo_v10/verify.py
& $py -I -X utf8 -B scripts/prepare_v105_models.py --download
```

Lần đầu cần mạng để cài thư viện và tải hai model đã ghim, hoặc dùng [hướng dẫn cài offline](docs/RUNNING_DEMO.md). Khi đã đủ tài nguyên có thể mở lại offline.

## Mở demo

Trên máy đã chuẩn bị dữ liệu và mô hình, nhấp đúp **Mo_Demo.cmd** hoặc chạy từ PowerShell ở gốc repository.

```powershell
.\Mo_Demo.cmd
```

Mở [demo local](http://127.0.0.1:8536/). Đợi các phương pháp cần dùng sẵn sàng. Nếu cổng bận, dùng `.\Mo_Demo.cmd --port 8540` khi 8540 còn trống. Máy mới cần [chuẩn bị tài nguyên trước](docs/RUNNING_DEMO.md). Bản Git cần các gói trên để dùng đúng nguồn và chỉ mục .4.

## Cách trình bày

- **Tra cứu** mở mặc định Hybrid với 10 kết quả. Chọn 3–10 kết quả, lọc theo văn bản hoặc loại bản ghi, mở căn cứ và kiểm cả đoạn dẫn, ngoại lệ, nội dung đọc kèm. Có thể sao chép trích dẫn.
- **So sánh & đánh giá** chạy cùng câu hỏi qua BM25, Dense, Hybrid RRF và Hybrid + Reranker. Dùng gợi ý vượt tốc độ, đổi căn cứ so sánh rồi xem hạng. Với câu tự do, chọn căn cứ thủ công trong ma trận. Bảng thực nghiệm bên dưới dùng kết quả Dev54 đã lưu.
- Hạng phản ánh thứ tự truy hồi. Thẻ có thể lấy thêm căn cứ ngoài Top-K. Cần kiểm nguồn khi dùng kết quả, nhất là khi còn thiếu thông tin.

## Nghiệm thu Dev54 ngày 28/12/2026

Bản cài sạch 8536 chạy 216 truy vấn HTTP sau khi làm nóng. Mỗi phương pháp chạy 54 câu, Top-10, không lọc. Cả bốn phương pháp đều không gặp lỗi, timeout hoặc fallback trong lượt đo.

| Phương pháp | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Hit@1 | p50 HTTP (ms) | p95 HTTP (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| BM25 | 29,81% | 42,96% | 0,6107 | 0,4354 | 25/54 | 67,87 | 157,66 |
| Dense | 38,11% | 52,89% | 0,7328 | 0,5551 | 35/54 | 459,07 | 683,43 |
| Hybrid RRF | 44,25% | 58,21% | 0,8812 | 0,6444 | 43/54 | 369,99 | 589,20 |
| Hybrid + Reranker | 50,33% | 58,21% | 0,9414 | 0,6868 | 48/54 | 7444,04 | 10950,08 |

Hybrid tăng **15,25 điểm phần trăm Recall@10** so với BM25. Trong 54 câu, 29 câu tăng, 22 hòa và 3 giảm. Reranker đưa Hit@1 từ 43/54 lên 48/54, giữ nguyên tập Top-10 ở 54/54 câu. Chi phí p95 tăng khoảng 10,36 giây so với Hybrid.

Bảng trong giao diện giữ Variant C trên 8534. Hai lượt cho cùng thứ hạng và chất lượng truy hồi, với thời gian đo riêng. [Báo cáo và dữ liệu từng câu](docs/evaluation/v105-final/README.md) hướng dẫn tái lập cả hai mốc. Hit@10 chỉ cho biết có căn cứ dương trong mười kết quả. Để đánh giá câu trả lời, cần kiểm đủ từng vế, điều kiện và nguồn. Ưu tiên tiếp theo là rà những thẻ còn thiếu bằng chứng và đo trên bộ độc lập mới.

## Tài liệu

| Nội dung | Tài liệu |
|---|---|
| Môi trường, dữ liệu, mở lại và xử lý lỗi | [RUNNING_DEMO](docs/RUNNING_DEMO.md) |
| Phiên bản và giới hạn | [PROJECT_STATUS](docs/PROJECT_STATUS.md) |
| Mã, worker và hợp đồng dữ liệu | [IMPLEMENTATION_V10](docs/IMPLEMENTATION_V10.md) |
| Bảng Dev54 và tái tính log | [V10_SUMMARY](docs/evaluation/V10_SUMMARY.md) |
| Lịch sử các nhánh và tài liệu nhóm | [Đối chiếu](docs/BRANCH_INTEGRATION.md) · [Mục lục](docs/DRIVE_INDEX.md) |

Dev54 là tập phát triển có người rà với AI hỗ trợ. Test126 từng được dùng chẩn đoán. Hệ thống còn thử nghiệm, chưa nghiệm thu độ chính xác 90% hoặc xác minh hiệu lực pháp lý.
