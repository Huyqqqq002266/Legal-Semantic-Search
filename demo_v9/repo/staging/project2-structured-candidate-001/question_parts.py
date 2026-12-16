"""Question-only facets, adapted selectively from the reference composer.

No corpus, reference labels or benchmark identifiers are inputs. Quantities and
entities remain in their original clause; a passenger's age is not driver age.
"""
import re
from answers import fold


def split_facets(query):
    # A conjunction splits requests only before another request/action. Do not
    # split a decimal comma, licence enumeration, or a vehicle's condition.
    return [p.strip(' ,?') for p in re.split(
        r';|\?\s+|,\s*(?=(?:và|còn|đồng thời)\b)|\s+(?:và|còn|đồng thời)\s+'
        r'(?=(?:nếu|khi|phải|được|có|buộc|bao|mấy|thời|xin|nộp|những|các|'
        r'mức|trừ|tước|phạt|học|thi|số|chiều|quy định)\b)', query, flags=re.I)
        if p.strip(' ,?')]


def vehicle(q):
    q = fold(q)
    car = bool(re.search(r'\b(?:o to|xe con|xe hoi)\b', q))
    moto = bool(re.search(r'\b(?:mo to|xe may|xe gan may)\b', q))
    return 'mixed' if car and moto else 'car' if car else 'moto' if moto else None


def driver_age(q):
    q = fold(q)
    return bool(re.search(r'(?:bao nhieu|may|du|do) tuoi.*(?:lai|dieu khien|thi|cap)|'
                          r'(?:tuoi|do tuoi).*(?:nguoi lai|lai xe|cap giay phep|thi bang)|'
                          r'(?:thi bang|nguoi lai|tuoi toi da|duoc cap).*tuoi', q))


def dat_requirements(q):
    q = fold(q)
    if not re.search(r'\bdat\b|thuc hanh lai xe tren duong', q):
        return []
    result = []
    if re.search(r'\bkm\b|so (?:cay so|kilomet)|quang duong', q):
        result.append('Số km thực hành DAT theo từng hạng được hỏi')
    if re.search(r'so gio|thoi (?:gian|luong)|bao nhieu gio', q):
        result.append('Số giờ thực hành DAT theo từng hạng được hỏi')
    if re.search(r'phien|buoi', q):
        result.append('Thời lượng và điều kiện công nhận mỗi phiên DAT')
    return result


def learning_format(q):
    q = fold(q)
    return bool(re.search(r'hinh thuc|tu xa|online|tu hoc|truc tuyen|tap trung|'
                          r'ly thuyet.*(?:o nha|o dau|hoc the nao)|hoc.*ly thuyet', q))


def requested_list(q):
    return bool(re.search(r'danh sach|liet ke|cac truong hop|nhung truong hop|cac muc|khung', fold(q)))
