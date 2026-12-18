# Báo Cáo Hồi Quy & Danh Sách Lỗi Còn Mở (Tối 16/12)

## 1. Tổng Hợp Kết Quả 54 Câu Dev (hybrid_rerank + grounded)
- Trước (demo_v9): full=31, partial=7, clarify=4, related=12
- Sau (demo_v9_tuned): full=32 (+1), partial=6 (-1), clarify=4 (0), related=12 (0)
- Câu cải thiện rõ rệt:
  - Q056: partial (exc=1) -> full (exc=3, miss=[]) (bổ sung đủ thứ tự ưu tiên giữa người điều khiển giao thông và đèn tín hiệu tại Điều 11 Luật 36/2024/QH15).
  - Q127, Q128, Q129: giữ partial do thiếu phụ lục Thông tư 35 trong corpus, nhưng tăng gấp đôi số đoạn trích đối chiếu (exc: 2->4, 2->4, 1->2).

## 2. Báo Cáo Hồi Quy (Câu Bị Tụt)
- Q152 (status=clarify giữ nguyên): excerpts giảm 2 -> 1, phát sinh thêm missing=['Đoạn không bố trí biển báo'].
- Q153 (status=clarify giữ nguyên): excerpts giảm 2 -> 1, missing tăng từ ['Đoạn đường không bố trí biển tốc độ'] lên ['Đoạn đường không bố trí biển tốc độ', 'Nhận diện đường đôi'].
- Nguyên nhân kỹ thuật: Mở rộng expanded_pool từ 10+2 lên 12+6 kéo thêm các điều khoản tốc độ lân cận vào cross-encoder rerank, làm thay đổi điểm chuẩn hóa khiến đoạn trích thứ 2 bị rơi dưới ngưỡng cắt của compose.py.
- Khuyến nghị xử lý trước khi chốt production: Giữ cảnh báo / tắt nhánh mở rộng pool (12+6 -> 10+2) riêng cho nhóm truy vấn tốc độ (TT38) hoặc hạ nhẹ ngưỡng giữ trích dẫn trong compose.py khi status == "clarify".

## 3. Phân Tách Lỗi Còn Mở (22 câu chưa full)
1. Nhóm lỗi dữ liệu thiếu / chưa đóng phụ lục trong corpus (18 câu — chuyển Huy xử lý data pipeline):
   - Q055 (related): thiếu khoản quy định hiệu lệnh của người điều khiển giao thông (Luật 36 Điều 11/2).
   - Q064 (partial): thiếu danh sách đầy đủ các vị trí cấm dừng/đỗ (Luật 36 Điều 18/4).
   - Q106, Q107, Q108 (related): thiếu nội dung giải thích biển cấm P.123a, P.124a, P.124c trong dữ liệu QCVN 41.
   - Q118, Q119, Q120 (related/partial): thiếu nội dung giải thích biển nguy hiểm W.207, W.208, W.210, W.211, W.247.
   - Q127, Q128, Q129 (partial): thiếu phụ lục thời lượng toàn khóa đào tạo lái xe trong Thông tư 35/2024/TT-BGTVT.
   - Q136, Q137, Q138 (related): thiếu bảng đối chiếu chương trình và giờ thực hành DAT cho các hạng A, A1, C, D.
   - Q163 (partial): thiếu đầy đủ các khoản hành vi bị nghiêm cấm đối với kết cấu hạ tầng đường bộ (Luật 35).
   - Q172, Q173, Q174 (related): thiếu điều khoản tương ứng trong Nghị định 165.
2. Nhóm cần làm rõ điều kiện pháp lý từ người dùng (4 câu — giữ clarify đúng thiết kế):
   - Q040 (thiếu xác nhận khối lượng toàn bộ theo thiết kế), Q086 (thiếu vận tốc thiết kế lớn nhất của xe 50cc), Q152 (thiếu loại xe cụ thể), Q153 (dùng từ "nội thành" thay vì "khu đông dân cư").
