"""Conservative, source-bound extractive display. Retrieval order stays unchanged."""
import re
import unicodedata


def fold(value):
    return " ".join(
        "".join(
            c for c in unicodedata.normalize("NFD", value.lower())
            if unicodedata.category(c) != "Mn"
        ).replace("đ", "d").split()
    )


DEFINITIONS = {
    "dừng xe": r"\bdung xe la trang thai\b",
    "đỗ xe": r"\bdo xe la trang thai\b",
}
PENALTY = re.compile(r"\b(?:phat|tru diem|bi xu ly)\b")
SUBJECT = re.compile(r"\b(?:o to|xe may|mo to|xe gan may|xe tai|xe buyt|xe dap|nguoi di bo)\b")


def result(status, message, excerpts=(), missing=()):
    return {
        "status": status,
        "message": message,
        "excerpts": list(excerpts),
        "missing": list(missing),
        "review_status": "agent_proposed",
        "legal_verified": False,
    }


def select_answer(query, hits, material, checked_proof, link_for):
    folded = fold(query)
    if PENALTY.search(folded) and not SUBJECT.search(folded):
        return result(
            "clarify",
            "Hãy cho biết loại phương tiện hoặc chủ thể cần tra cứu mức phạt.",
            missing=("Loại phương tiện hoặc chủ thể",),
        )
    facets = []
    if re.search(r"\b(?:la gi|khai niem|dinh nghia|phan biet|khac nhau|khac (?:dung|do) xe)\b", folded) and not PENALTY.search(folded):
        facets = [label for label in DEFINITIONS if fold(label) in folded]
    if not facets:
        if not hits:
            return result("no_matches", "Chưa tìm thấy bản ghi trong phạm vi đã chọn.")
        return result("related", "Có kết quả để đối chiếu. Hãy mở căn cứ để kiểm chủ thể, hành vi và điều kiện áp dụng.")
    extra = []
    if re.search(r"\b(?:khoang cach|bao nhieu|may met)\b", folded):
        extra.append("Khoảng cách được hỏi")
    if re.search(r"\b(?:vi tri|noi nao|o dau|khong duoc phep|bi cam|duoc dung|duoc do)\b", folded):
        extra.append("Vị trí hoặc điều kiện được hỏi")
    if not extra and ("," in folded or ";" in folded or " dong thoi " in folded):
        simple = re.sub(r"(?:dung xe|do xe|khai niem|dinh nghia|phan biet|khac nhau|la gi|va|[ ,;?.])", "", folded)
        if simple:
            extra.append("Phần còn lại của câu hỏi")
    found = {}
    for hit in hits:
        try:
            detail, items = material(hit["record_id"])
        except (KeyError, OSError, ValueError):
            continue
        for i, item in enumerate(items):
            origin, _ = item
            if origin.get("use") != "target" and not str(origin.get("use", "")).endswith(":text_original"):
                continue
            for label in facets:
                if label in found or not re.search(DEFINITIONS[label], fold(origin.get("quote") or "")):
                    continue
                try:
                    proof, _ = checked_proof(item)
                except (KeyError, OSError, ValueError):
                    continue
                sentence = next((line.strip() for line in proof.splitlines() if re.search(DEFINITIONS[label], fold(line))), None)
                if sentence:
                    citation = hit["citation_path"]
                    if str(origin.get("use", "")).startswith("dependency:"):
                        dependency_id = origin["use"].split(":")[1]
                        unit = next(
                            (entry["unit"] for entry in detail["required_read"]["unit_reads"] if entry["unit_id"] == dependency_id),
                            {},
                        )
                        citation = unit.get("citation_path") or citation
                    found[label] = {
                        "facet": label,
                        "record_id": hit["record_id"],
                        "rank": hit["rank"],
                        "citation_path": citation,
                        "excerpt": sentence,
                        "source": link_for(hit["record_id"], hit["law_id"], item, i),
                    }
        if len(found) == len(facets):
            break
    missing = [label for label in facets if label not in found] + extra
    excerpts = [found[label] for label in facets if label in found]
    if not excerpts:
        return result("related", "Chưa nối được trích đoạn định nghĩa cho câu hỏi.", missing=missing)
    if missing:
        return result("partial", "Tìm được căn cứ cho một phần câu hỏi.", excerpts, missing)
    return result("full", "Đã nối được trích đoạn cho các phần định nghĩa được hỏi.", excerpts)
