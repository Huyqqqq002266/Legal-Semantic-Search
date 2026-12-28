"""Public API error vocabulary. Keep exception details in server logs."""
import re

from fastapi.responses import JSONResponse

MESSAGES = {
    "INVALID_REQUEST": "Yêu cầu không hợp lệ.",
    "RECORD_NOT_FOUND": "Không tìm thấy bản ghi hoặc vị trí nguồn.",
    "METHOD_NOT_ALLOWED": "Phương thức HTTP không được hỗ trợ.",
    "INDEX_UNAVAILABLE": "Chỉ mục chưa sẵn sàng hoặc không đạt kiểm tra toàn vẹn.",
    "MODE_UNAVAILABLE": "Chế độ tìm kiếm chưa sẵn sàng. Kiểm tra cấu hình chỉ mục và mô hình.",
    "SOURCE_PROOF_INVALID": "Không xác thực được bằng chứng nguồn.",
    "SEARCH_QUEUE_TIMEOUT": "Yêu cầu hết thời hạn trong hàng đợi và chưa được gửi đến worker.",
    "SEARCH_TIMEOUT": "Tra cứu vượt thời hạn. Worker đang xử lý yêu cầu đã dừng.",
    "INVALID_IMAGE_NAME": "Tên tệp ảnh không hợp lệ.",
    "IMAGE_NOT_ALLOWED": "Ảnh không thuộc bản ghi này.",
    "IMAGE_PATH_BLOCKED": "Đường dẫn ảnh không hợp lệ.",
    "IMAGE_NOT_FOUND": "Không tìm thấy ảnh.",
    "IMAGE_CHECKSUM_MISMATCH": "Không xác thực được SHA-256 của ảnh.",
    "FORBIDDEN": "Tài nguyên này không được phép truy cập.",
    "INTERNAL_ERROR": "Không thể hoàn thành yêu cầu.",
}
DEFAULT_CODES = {400: "INVALID_REQUEST", 403: "FORBIDDEN", 404: "RECORD_NOT_FOUND",
                 405: "METHOD_NOT_ALLOWED", 409: "SOURCE_PROOF_INVALID", 422: "INVALID_REQUEST",
                 503: "INDEX_UNAVAILABLE", 504: "SEARCH_TIMEOUT"}
WINDOWS_PATH = re.compile(r"(?<![\w])[A-Za-z]:[\\/]|\\\\[^\s\\]+\\[^\s\\]+|file://", re.I)


def public_detail(code, request_id=None):
    result = {"code": code, "message": MESSAGES[code]}
    if request_id is not None:
        result["request_id"] = request_id
    return result


def public_json(value):
    """Redact local paths from free text after applying endpoint field schemas."""
    if isinstance(value, str):
        return "[Đã ẩn đường dẫn cục bộ]" if WINDOWS_PATH.search(value) else value
    if isinstance(value, dict):
        return {k: public_json(v) for k, v in value.items() if not WINDOWS_PATH.search(k)}
    if isinstance(value, (list, tuple)):
        return [public_json(v) for v in value]
    return value


class PublicJSONResponse(JSONResponse):
    def render(self, content):
        return super().render(public_json(content))
