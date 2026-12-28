"""Question-only facets, adapted selectively from the reference composer."""
import re
from answers import fold


def split_facets(query):
    return [
        p.strip(" ,?")
        for p in re.split(
            r";|\?\s+|,\s*(?=(?:và|còn|đồng thời)\b)|\s+(?:và|còn|đồng thời)\s+"
            r"(?=(?:nếu|khi|phải|được|có|buộc|bao|mấy|thời|xin|nộp|những|các|"
            r"mức|trừ|tước|phạt|học|thi|số|chiều|quy định)\b)",
            query,
            flags=re.I,
        )
        if p.strip(" ,?")
    ]


def vehicle(q):
    q = fold(q)
    car = bool(re.search(r"\b(?:o to|xe con|xe hoi)\b", q))
    moto = bool(re.search(r"\b(?:mo to|xe may|xe gan may)\b", q))
    return "mixed" if car and moto else "car" if car else "moto" if moto else None


def driver_age(q):
    q = fold(q)
    return bool(
        re.search(
            r"(?:bao nhieu|may|du|do) tuoi.*(?:lai|dieu khien|thi|cap)|"
            r"(?:tuoi|do tuoi).*(?:nguoi lai|lai xe|cap giay phep|thi bang)|"
            r"(?:thi bang|nguoi lai|tuoi toi da|duoc cap).*tuoi",
            q,
        )
    )


def dat_requirements(query):
    """Require a practice context. Preserve 'đạt' until DAT is disambiguated."""
    import unicodedata
    raw = unicodedata.normalize("NFC",query).casefold()
    q = fold(query)
    explicit = re.search(r"\bdat\b(?!\s+(?:bao nhieu (?:diem|cau)|may diem|diem|yeu cau|toi thieu|duoc|bai|phan|ket qua))",raw)
    practice = re.search(r"thuc hanh|tap lai|chay|quang duong|\bkm\b|gio dat|hoc .*gio|thiet bi|giam sat",q)
    if not ((explicit and practice) or (re.search(r"thuc hanh lai xe tren duong",q)
                  and not re.search(r"sat hach|bai thi|diem dat",q))):
        return []
    needs = []
    if re.search(r"\bkm\b|cay so|kilomet|quang duong",q):
        needs.append("Số km thực hành DAT theo từng hạng được hỏi")
    if re.search(r"\bgio\b|thoi (gian|luong) (?:hoc|thuc hanh|dat|tap lai)",q):
        needs.append("Số giờ thực hành DAT theo từng hạng được hỏi")
    if re.search(r"\b(phien|buoi)\b",q):
        needs.append("Thời lượng và điều kiện công nhận mỗi phiên DAT")
    return needs


def learning_format(q):
    q = fold(q)
    return bool(
        re.search(
            r"hinh thuc|tu xa|online|tu hoc|truc tuyen|tap trung|"
            r"ly thuyet.*(?:o nha|o dau|hoc the nao)|hoc.*ly thuyet",
            q,
        )
    )


def requested_list(q):
    return bool(re.search(r"danh sach|liet ke|cac truong hop|nhung truong hop|cac muc|khung", fold(q)))
