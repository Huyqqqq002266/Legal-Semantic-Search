# Chạy demo BM25 v6 của Huy

Nhánh cục bộ `demo/huy-v6-ui` tại `68aa4e9`. Bản thử nghiệm theo snapshot 01/01/2025. Dùng gói BM25 v2 đã niêm phong và đúng 139 target của dataset v6. Gói được kiểm và nạp khi bấm **Nạp BM25 v6** hoặc gửi câu hỏi hợp lệ. Lần nạp thành công được cache trong tiến trình. Muốn thay đường dẫn gói hay cache, dừng tiến trình demo của mình trước khi chạy lại.

## Chạy trên Windows

Từ gốc repo chính của Huy:

```powershell
$repo = (Get-Location).Path
$py = Join-Path $repo '.venv-stage1/Scripts/python.exe'
$env:VTLS_BM25_ZIP = Join-Path $repo 'staging/vtls-bm25s-subset-v2-001.zip'
$env:VTLS_BM25_CACHE_DIR = Join-Path $repo 'staging/huy-v6-ui-001/package'
Set-Location (Join-Path $repo 'staging/huy-v6-ui-001/worktree/demo_sandbox')
& $py -B -X utf8 -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502
```

Mở http://127.0.0.1:8502. Prototype vẫn ở cổng 8501. Dùng CPython 3.11 với versions trong `requirements.txt` nếu cần môi trường riêng. Giữ file sidecar `.zip.sha256` cạnh ZIP gốc. Demo tự tạo cache dưới staging. Nếu cache bị hỏng, chọn thư mục cache mới và khởi động lại tiến trình. Đóng bản demo foreground bằng Ctrl+C.

Các gợi ý chỉ điền ô nhập. Bấm **Tra cứu** để tìm, sau đó bấm **Đọc căn cứ** trên kết quả muốn xem. Tab **Nguồn** có locator, hash và nút tải hồ sơ JSON. Chọn tối đa 20 kết quả để kiểm hạng câu tuổi mô tô. Bộ lọc câu hỏi chỉ xử lý các tình huống rõ ràng, ví dụ công thức làm bánh hoặc cụm xe độ chế chưa rõ nghĩa. Các câu hợp lệ giữ nguyên khi gửi sang adapter v6. Độ rộng corpus và tình trạng pháp lý vẫn theo snapshot thử nghiệm.
