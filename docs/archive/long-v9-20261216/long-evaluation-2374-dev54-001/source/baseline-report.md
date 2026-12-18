# Tiếp nhận chọn lọc raw-structured vào demo ứng viên

Thực hiện ngày **15/12/2026**, snapshot **01/01/2025**. Demo đang phục vụ tại **http://127.0.0.1:8529/**, nhánh `feature/data-pipeline-huy`, HEAD `f755e989ec971bff42ab968b41ef2e6b34f94ce6`. Không commit, stage, push hoặc merge. Giữ giao diện và mã baseline8528 tại `staging/project2-answer-refinement-001/`; không đổi demo mặc định.

```powershell
.\staging\project2-structured-candidate-001\Mo_Demo_Final.cmd
```

Nếu8529 đã chạy, dùng URL; không mở thêm launcher trên cùng cổng. Cổng bận được báo lỗi, không tự dừng dịch vụ khác. Launcher dùng Python3.11.9 `.venv-v6-model`, cache offline có sẵn; không cài/tải model khi mở.

## Dữ liệu thực sự được dùng

ZIP đầu vào `raw-structured-v1.zip`, SHA256 `acfc9c422a806fcbf6f039428f218d36e2cacd6b3905bc35eb87e3ff82009e72`. Đã đọc README/REPORT/audit validation của gói và kiểm sáu proposal. Gói được giải nén riêng tại `staging/raw-structured-inspection-001/raw-structured-v1/`. Không thực thi script của gói hoặc dùng bản xuất2349 làm base.

Base là **LIVE2356**, manifest SHA `2b34d7e658db4518204b9acc03fc8fb01b31b96c27d40ab7ecb0a0dc8abfbdd1`. Đã đối chiếu frames, context, dependency và nested records của consumer thật. Kiểm riêng vị trí pháp lý ba điểm mới không trùng target cũ (`legal-position-duplicates.json`). Bảng TT35 không có target tương đương hoặc nested table-owner phù hợp trong base (`validation.json`). TT38 được kiểm đọc lại riêng, không suy vắng từ nhánh audit chỉ xét TT35.

| Proposal | Kết quả kỹ thuật | Bằng chứng chính |
|---|---|---|
| NĐ168 A7K6a | Thêm một chunk, đúng lead khung phạt và dẫn chiếu A7K13b | DOCX session2 được chọn, raw SHA e31ebb…; đối chiếu Công báo phần1 PDF22, ảnh `ND168-gazette-part1-p22.png` |
| NĐ168 A7K9d | Thêm một chunk, đúng lead và dẫn chiếu A7K12c | Cùng DOCX; đối chiếu Công báo phần1 PDF23, ảnh `ND168-gazette-part1-p23.png` |
| Luật36 A33K1c | Thêm một chunk ngoại lệ trẻ em, đọc cùng lead Khoản1 | DOCX raw SHA db16c0…; Công báo phần2 PDF7, ảnh `L36-gazette-part2-p7.png` |
| TT38 A11K2a/Bảng3 | Tái sử dụng bốn hàng khoảng cách cũ, không thêm bản ghi | `tt38-existing-readback.json`; kiểm HTTP nguồn PDF7 nguyên byte |
| TT35 A7K1, vùng PDF7 | Nhận cùng phần tiếp nối PDF8 thành một bảng logic | Ảnh `tt35-pdf7.png`, bounded PDFium/cell proof |
| TT35 A7K1, vùng PDF8 | 15 hàng chỉ tiêu tự tra cứu; một bảng đầy đủ đọc kèm, không tính thành target thứ16 | Ảnh `tt35-pdf8.png`; giữ header từPDF7 và continuation; đọc lại93ô |

Các trang trên là **số trang PDF**, không tự đổi thành trang in. Đây là đối chiếu vùng hẹp của agent, không xác minh provenance/edition toàn file hoặc hiệu lực pháp lý mọi điều khoản. Không nhập451vùng bảng tự động, toàn bộ parser nodes hoặc hình QCVN; không coi hai edition QCVN tương đương.

## Corpus và chỉ mục mới

Dataset `vtls-project2-structured.v9-candidate.1`, BM25 `vtls-bm25s-project2-structured.v1`, Dense `vtls-dense-project2-structured.v1`. **2374target =2356cũ +3chunk +15hàng bảng**. Giữ nguyênID/payload/context/search input của2356bản ghi cũ. Cơ cấu:2122chunk.v1,228source-retrieval.v1,24table-retrieval.v1. Một whole-table supporting không phải target/view độc lập.

| Văn bản | Trước | Sau | Thêm |
|---|---:|---:|---:|
| Luật36/2024/QH15 |644|645|1|
| NĐ168/2024/NĐ-CP |513|515|2|
| Luật35/2024/QH15 |535|535|0|
| NĐ165/2024/NĐ-CP |226|226|0|
| TT38/2024/TT-BGTVT |31|31|0|
| TT51/2024/TT-BGTVT |227|227|0|
| TT35/2024/TT-BGTVT |180|195|15|

Hai ID chunk NĐ168 khác preview legacy vì **unit_id và context unit_ids** trong identity payload đổi theo cây DOCX session2. Luật36 giữ ID preview. Không thay record cũ hoặc chuyển offsets/assessment/qrels từ nhánh legacy. `text-dispositions.json` và `identity-diff.json` chỉ rõ từng trường.

Bảng TT35 giữ raw quote NFC/LF, các slot trống/ô gộp, header ba tầng, loại B số tự động/B số sàn/C1, đơn vị từng hàng. Search text chuẩn hóa là trường dẫn xuất riêng. Offsets trên extraction ô mới là Unicode codepoint, **không phải offset text trang PDF**; bbox dùng tọa độ PDF đã đo. Giữ điều kiện A7K2b và cha Khoản2 thật trong graph. Phạm vi profile đọc mới trong `ADMISSION_CONTRACT.md`: consumer thiếu `tt35-training-table-read.v1` bị từ chối; không giả payload này đã qua schema table-owner target v1 lịch sử.

BM25 giữ engine/tokenizer/cấu hình Lucene hiện có. Dense mã hóa lại **toàn bộ2374**, không ghép vector v6. Model BGE-M3 revision `5617a9f61b028005a4858fdac845db406aefb181`; reranker revision `953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e`. Vector2374×1024float32, hữu hạn, L2norm đúng, hash từng hàng và thứ tự khớp mapping. Không có ID thiếu/thừa/trùng. BGE toàn corpus max373token, không trường hợp vượt512;18bản ghi mới max178/unknown0. Preview theo encoder cũ max140/unknown0, budget256 giữ nguyên, không quarantine mới.

Preflight phát hiện cha TT35 Khoản2 còn thiếu, thiếu capability/binding whole-table và thứ tự unit_reads chưa khớp contract adapter. Đã bổ sung nguồn/graph/profile/binding, kiểm lại bằng `adapter.read_loaded`. Giữ metadata preflight riêng; `graph-completion-receipt.json` chứng minh projection/mapping/indexed payload/vector bytes không đổi khi hoàn thiện graph. Không sửa seal của base đã bàn giao. Các producer được cập nhật để run mới tạo đủ ngay.

## Bộ ghép thực sự dùng dữ liệu mới

`priority-before-after.csv` giữ nguyên câu hỏi, nguyên văn trước/sau, citations/locators và phần còn thiếu. Đây là ba ca lỗi đã biết từ hồ sơ cũ, **không phải đánh giá Test độc lập**.

| Ca đã biết | Trước8528 | Sau8529 | Phạm vi kết luận |
|---|---|---|---|
| Mô tô/nồng độ cồn |partial, chưa có đủ ngưỡng|full theo bộ ghép,6trích đoạn|Ba ngưỡng từ nguồn và dẫn chiếu GPLX; có nguồn bổ sung ngoàiTopK được ghi rank=null |
| Chở vợ/con10tuổi và hàng |partial, thiếu ngoại lệ trẻ em|full theo bộ ghép,3trích đoạn|Quy tắc, ngoại lệ dưới12tuổi, chiều cao02m; không coi khám thường là cấp cứu |
| DAT B/C1:km/giờ/phiên |related, chưa có số liệu|partial,3trích đoạn|Hai hàng đường trường và điều kiện tính km/giờ; vẫn thiếu điều kiện công nhận phiên DAT |

Ngưỡng nồng độ cồn lấy từ chính các bất đẳng thức nguồn; chỉ bỏ thông báo thiếu dải khi pool thực sự có các dải liên tục và đủ dẫn chiếu. Không gắn cứng query/record ID hay mức phạt. Trẻ đúng12tuổi không được gán ngoại lệ dưới12; có ca đối chứng. Không dùng tổng thời gian thực hành hoặc sân tập/cabin làm DAT đường trường. Nguyên văn, source proof và thứ hạng gốc không bị sửa bởi bộ ghép.

Không gọi trạng thái `full` của bộ ghép là quyết định pháp lý/human acceptance. Source/edition/applicability tiếp tục pending, scope proposal, origin=agent_review, experimental=true/release=false.

## Kiểm thực thi và hồi quy

- **88search HTTP**:4warm-up,30smoke,54DevHybrid; tất cả200, requested/executed mode khớp, không fallback. Bốn mode đều chạy inference/truy hồi thật; không phục vụ run lưu sẵn.
- Kiểm4mode ở Top3/7/10 và lọcNĐ165; mode được yêu cầu thực sự dùng corpus2374. Không chạy lại216lượt Dev×4 khi không cần; chỉ **Hybrid có fullDev54 mới**, ba mode còn lại có smoke. Không dùng số cũ làm benchmark corpus mới.
- **Dev54 Hybrid:30/54→30/54** vượt bộ kiểm đủ thành phần theo **cùng tham chiếu agent đề xuất**, không câu lên/tụt ở tiêu chí này. p50HTTP428.45ms,p95HTTP1034.77ms;0lỗi,0timeout. Warm-up không tính; đã có smoke/source-read trước lượt Dev. Đây không phải phép đo latency ghép cặp với8528 hoặc chứng minh chất lượng pháp lý tăng.
- Chỉ số Recall/nDCG chính thức vẫnnull; nhãn mới chưa được người rà chấp nhận. Không tự đổi unjudged thành0, sửa nhãn cũ hoặc chạy lại nguyên bộTest126. Ba ca lỗi đã biết ở trên chỉ là hồi quy vùng đã từng xem.
- **18/18full-read HTTP** qua consumer/adapter, đầy đủ context/dependencies;15hàng đều trả bảng93ô, profile và hai trang. **80URL nguồn** đã mở, quote/hash khớp. Tải PDF TT35 qua HTTP đúngrawhash53491f… vàlocatorPDF8; TT38 đúngrawhashe27582…/PDF7, hàngV=60→35m ởrank2 trong ca đường khô. Căn cứ ngoàiTopK không tính vào hit rankinggốc.
- Python16admission +8composition +14regression tests đạt exit0;9JScontroller/table fixtures đạt. Có negative cases saiowner, thiếuheader/cell/dependency/binding/capability, sai raw/offset, thiếucha, sai payload, và backend chưa nạp không fallback. Không dùng sốtests để xác minh pháp lý.
- Giữ nguyên `deadline_workers.py` so8528. Không chạy lại TC11 trong lượt này; bằng chứng deadline lịch sử không được mô tả là phép thử mới. Hash lỗi/binding được kiểm bằng fixtures và validator, không sửa gói thật để thử sai hash.
- Trình duyệt thật **chưa kiểm**: tab riêng trả `The browser access host is unavailable`. Đã kiểm HTML hai tab, JavaScript đúng file mới, controller/table qua NodeVM; không gọi các kiểm này là Chrome/Edge. Xem checklistREADME.

Lỗi còn mở quan sát thật: câu làm bánh vẫn trả10ứng viên và thẻ `related`, chưa có chặn ngoài phạm vi cứng; không trình bày chúng như đáp án. Câu thiếu phương tiện hỏi lại; ca chạy dưới giới hạn không bị chốt thành chế tài. Còn thiếu nguồn/binding về mỗi phiên DAT và các phần ngoài sáu proposal. Chưa chứng minh cải thiện độ chính xác toàn Dev/Test.

## Lệnh đã chạy và giới hạn công cụ

`prepare_cells.py`, `prepare_text.py`, `prepare_tables.py`, `package.py` đã tạo nguồn/candidate; BM25build/readback hoàn tất. Densebuild xuất đủ vector và in `Dense rebuild validated:2374 1024`; **wrapperPowerShell trả1 và có NativeCommandError khi chuyển hướngstderr/tqdm**. Không giấu exit này. Sau đó chạy validator độc lập trên bản graph hoàn chỉnh: **VALIDATE_EXIT=0**; vector/manifest/mapping được kiểm lại toàn bộ.

Các lệnh kiểm chính đã chạy:

```powershell
$py = '.\.venv-v6-model\Scripts\python.exe'
& $py -X utf8 -B staging/project2-structured-candidate-001/validate_candidate.py
& $py -X utf8 -B staging/project2-structured-candidate-001/test_admission.py
& $py -X utf8 -B staging/project2-structured-candidate-001/test_composition.py
& $py -X utf8 -B staging/project2-structured-candidate-001/test_refinement.py
& $py -X utf8 -B staging/project2-structured-candidate-001/http_regression.py
& $py -X utf8 -B staging/project2-structured-candidate-001/detail_smoke.py
& $py -X utf8 -B staging/project2-structured-candidate-001/verify_handoff.py
git diff --check
```

HTTPregression từ chối ghi đè log đã có; lưu run/output mới nếu muốn đo lại. `repair_graph.py` là bước hoàn thiện preflight một lần, không áp lại lên bundle đã chốt. Model không tải lại hoặc nâng phiên bản; Torch2.14.1+cpu import/tensor và inference chạy thật. Có StarletteDeprecationWarning của môi trường, không đổi dependency để giấu cảnh báo.

## Bàn giao và bảo toàn

`packages/vtls-project2-structured-corpus-001.zip` (91,135,121byte), SHA256 **d84f0d98e17fd6a511a3921b17c1608332ab18fccdc44792bedd95a3ee9c2bb4**.

`packages/vtls-project2-structured-retrieval-001.zip` (12,063,080byte), SHA256 **7730917845983afcf3dba4d17fdd3f0787b657acbf6a5f46e6dc8872e3228324**.

Có sidecar.sha256; `verify_handoff.py` đã đọc CRC và kiểm manifest bytes trong haiZIP khớp bundle. Giải nén haiZIP cùng thư mục sẽ có dataset/bm25/dense và recipe. Đây là gói dữ liệu/chỉ mục; app vẫn cần các module repo, venv và cache ghi trongREADME, không phải kiểm trên máy khác. Không đóng venv/cache hoặc toàn lịch sử staging.

17file khóa8528 và20raw khớp hash. So ledger lịch sử8527:1166/1167file khớp, riêng `launcher-reopen.log` đã đổi từ tối14/12; ghi rõ expected/actual trongpreservation, không coi toàn thư mục nguyênbyte hoặc xóa log để pass. Không có sai khác file nguồn/code khóa. Gitstatus đầu/cuối vẫn chỉ `M docs/progress/STATUS.md` có trước phiên; không sửa STATUS này. `git diff --check` đạt.

Mã/recipe/kiểm chứng mới nằm trong staging đượcGitignore, vì vậy xem thêm **`code.diff` và `changed-files.json`**, không chỉgitdiff. Giữ nguyênweb/index.html/styles.css; JS chỉ bổ sung đọc bảng/profile/ôgộp. Backend sửa compose/evidence/answer_checks; consumer/producer/build/config/manifest riêng cho ứng viên. Dời bản metric2349 được copy vào ứng viên ra ngoài thư mục static, không hiển thị như metric2374; baseline gốc không bị sửa.

Quay lại8528 bằng `.\staging\project2-answer-refinement-001\Mo_Demo_Final.cmd`, URL http://127.0.0.1:8528/. Mã và gói8528 vẫn nguyên; việc lưu baseline không có nghĩa tiến trình cũ đang chạy. Không tự dừng hoặc chuyển demo cũ sang candidate.
