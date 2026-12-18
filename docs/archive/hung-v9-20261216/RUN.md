# Hướng dẫn Cài đặt và Chạy Demo v9 (`baseline-8529`) trên Windows

## 1. Yêu cầu hệ thống
- **Hệ điều hành:** Windows 10 / Windows 11 (x64)
- **Python:** Python 3.11 (tạo môi trường ảo `.venv-v9` tại thư mục gốc dự án)
- **Dung lượng ổ đĩa:** ~6 GB trống cho trọng số mô hình `BAAI/bge-m3` và `BAAI/bge-reranker-v2-m3`

## 2. Cài đặt môi trường & Nạp dữ liệu
1. Tạo môi trường ảo và cài thư viện:
   ```bat
   py -3.11 -m venv .venv-v9
   .venv-v9\Scripts\python.exe -m pip install -r demo_v9\portable\requirements.txt