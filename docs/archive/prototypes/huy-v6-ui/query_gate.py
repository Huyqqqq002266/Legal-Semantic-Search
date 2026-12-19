"""Small demo guards for explicit out-of-domain and ambiguous requests."""
import re
import unicodedata


OFF_TOPIC = re.compile(r"\b(?:công thức (?:làm bánh|nấu ăn)|làm bánh|nấu món|dự báo thời tiết|kết quả bóng đá)\b")
TRAFFIC = re.compile(r"\b(?:xe|lái|giao thông|pháp luật|đường bộ|tốc độ|đèn đỏ|biển báo|giấy phép)\b")
ALTERED = re.compile(r"\b(?:xe độ(?: chế)?|độ chế xe)\b")
SPECIFIED = re.compile(r"\b(?:tự chế|tự lắp ráp|thay đổi kết cấu|đã đăng ký)\b")
UNSPECIFIED = re.compile(r"(?:lái xe|điều khiển xe|sử dụng xe|vi phạm|tham gia giao thông)?\s*(?:thì\s+)?(?:bị gì|bị phạt (?:thế nào|như thế nào|bao nhiêu)|mức phạt)")


def classify(value):
    """Return (decision, normalized query). Ready queries keep their wording."""
    query = unicodedata.normalize("NFC", value).strip()
    if not query:
        return "empty", query
    if len(query) > 1000 or not any(c.isalnum() for c in query):
        return "invalid", query
    text = query.casefold()
    if OFF_TOPIC.search(text) and not TRAFFIC.search(text):
        return "out_of_scope", query
    if ALTERED.search(text) and not SPECIFIED.search(text):
        return "clarify_vehicle", query
    if UNSPECIFIED.fullmatch(text.rstrip(" ?!.")):
        return "clarify_behavior", query
    return "search", query
