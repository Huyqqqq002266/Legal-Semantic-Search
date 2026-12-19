# Đối chiếu tích hợp các nhánh

Rà soát 19/12/2026. Bản chạy chính vẫn là demo_v10, dataset 2.824 record, snapshot 01/01/2025. Không khôi phục prototype cũ lên đường phục vụ hiện hành.

| Nhánh | Commit đã đối chiếu | Xử lý |
| --- | --- | --- |
| backup/main-before-integration-20261215 | `cf9c5ad85ea6a0ff80ad8a2170d9875c658e72d1` | Giữ bản dự phòng, không merge |
| backup/main-before-v10-20261218 | `6dc15c67b59f88ae6411764b4bbd38c3e37426e2` | Giữ bản dự phòng, không merge |
| demo/huy-v6-ui | `ce74ca2a505c5df5f16c703a4b73f97fa2f62c8a` | Ghi nhận lịch sử commit và lưu phần khác biệt trong docs/archive/prototypes |
| feat/hung-final-demo | `99b0a5819b42ed0b102b628546debbb470b90148` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| feature/data-pipeline-huy | `f755e989ec971bff42ab968b41ef2e6b34f94ce6` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| feature/demo-v10-final | `1a8db0f2d4f428bdd52bee7405768204005fefd8` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| handover/retrieval-tuning-16-12 | `87b48d2f62604e07daadaa63bd191f2a45c68963` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| hoang | `cf9c5ad85ea6a0ff80ad8a2170d9875c658e72d1` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| hung-feature | `f3bd2b463b610d7bec92fce77262dfcf11dda768` | Ghi nhận lịch sử commit và lưu phần khác biệt trong docs/archive/prototypes |
| integration/main-20261215 | `db14bd447a6ea3f653c4d1626b2cb1d95e3f28bd` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| integration/project2-v10-final-20261218 | `09becd6f75fbd0456bec78522c922100c243ef45` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| integration/v9-baseline-8529 | `50c3edf83a4255e3839a9318a2cb77d57beaca48` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| test/DiLo-v6 | `60b3038c126d9668f5055151c72b6caec7f7e4c0` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| test/Long-baseline-Dev54 | `62e83bdb054c7711a09841e2a5fab8d59143c7a4` | Đã nằm trong lịch sử main từ lần tích hợp trước |
| work/hoang-v6 | `dce1c3545c1b6199a894e52fe6bf96618572969f` | Đã nằm trong lịch sử main từ lần tích hợp trước |

Hai nhánh prototype còn khác main trước lượt này: demo/huy-v6-ui (1 commit) và hung-feature (3 commit). Snapshot công khai được lưu dưới docs/archive/prototypes; giữ nguyên branch gốc. Lịch sử commit được nối vào main nhưng không đưa backend/data prototype đè lên v10.

Bàn giao mới của Hùng/Long ngày 17/12 nằm trên Drive, đã được liên kết từ README. Không sao ZIP riêng tư sang repo công khai hoặc thay nhãn proposed/AI-reviewed thành human accepted.

Các tên có trong GitHub vẫn còn hiển thị sau merge; việc còn branch không có nghĩa là chưa tích hợp. Kiểm trạng thái bằng compare main...branch: các nhánh công việc đã xử lý phải có ahead_by=0.
