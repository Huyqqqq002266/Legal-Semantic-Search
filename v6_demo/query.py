"""Classify explicit scope/ambiguity before touching either retrieval mode."""
import re
import unicodedata


OFF_TOPIC = re.compile(r"\b(?:làm bánh|nướng bánh|nấu món|nấu ăn|dự báo thời tiết|kết quả bóng đá)\b")
TRAFFIC = re.compile(r"\b(?:xe|lái|giao thông|đường bộ|tốc độ|đèn đỏ|biển báo|giấy phép)\b")
ALTERED = re.compile(r"\b(?:xe độ(?: chế)?|độ chế xe)\b")
SPECIFIC = re.compile(r"\b(?:tự chế|tự lắp ráp|thay đổi kết cấu|đã đăng ký)\b")


def classify(query):
    query = unicodedata.normalize("NFC", query).strip()
    if not query or not any(c.isalnum() for c in query):
        return query, "empty", "Hãy nhập câu hỏi có chữ hoặc số."
    text = query.casefold()
    if OFF_TOPIC.search(text) and not TRAFFIC.search(text):
        return query, "out_of_scope", "Câu hỏi ngoài phạm vi tra cứu pháp luật giao thông đường bộ."
    if ALTERED.search(text) and not SPECIFIC.search(text):
        return query, "clarify", (
            "Bạn đang hỏi xe tự chế/lắp ráp hay xe đã đăng ký bị thay đổi kết cấu? "
            "Hãy cho biết loại xe và phần đã thay đổi."
        )
    return query, "search", ""
