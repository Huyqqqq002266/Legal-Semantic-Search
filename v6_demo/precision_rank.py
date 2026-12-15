"""Match whole source units when an explicit condition changes the answer."""
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import re
import unicodedata


def normalize(value):
    value = unicodedata.normalize("NFD", (value or "").casefold()).replace("đ", "d")
    return " ".join("".join(c for c in value if not unicodedata.combining(c)).split()).replace("o-to", "o to")


def has(pattern, text):
    return bool(re.search(pattern, text))


LICENCE = r"\b(?:bang lai|giay phep lai xe|gplx|bang (?:a1|a2|b1|b2|b|c1|c|d1|d2|d|be|ce|de))\b"
EXAM = r"\b(?:thi (?:lai|bang|lai xe)|du thi|sat hach)\b"


@dataclass(frozen=True)
class Route:
    family: str
    variant: str = ""


def identify(query):
    q = normalize(query)
    penalty = has(r"\b(?:phat|xu phat|mat bao nhieu tien)\b", q)
    if not penalty and "mui ten" in q and has(r"\bden\b", q) and not has(r"\bkhong co\b.{0,25}mui ten", q):
        main_green = has(r"\bden (?:chinh|tron)(?: mau| dang)? xanh\b", q)
        main_stop = has(r"\bden (?:chinh|tron)(?: mau| dang)? (?:do|vang)\b", q)
        green_arrow = has(r"\bmui ten(?: mau| dang)? xanh\b", q)
        red_arrow = has(r"\bmui ten(?:(?: re)? (?:trai|phai))?(?: mau| dang)? do\b", q)
        if main_green and red_arrow and not main_stop and not green_arrow:
            return Route("arrows", "red_with_green")
        if main_stop and green_arrow and not main_green and not red_arrow and "quay dau" not in q:
            return Route("arrows", "green_with_stop")
        if green_arrow and "quay dau" in q and "re trai" in q and not (main_stop or red_arrow):
            return Route("arrows", "u_turn")
    if has(LICENCE, q) and not penalty:
        lost = has(r"\b(?:bi mat|lam mat|mat (?:bang|giay phep))\b",
                   re.sub(r"\b(?:khong|chua) (?:bi |lam )?mat(?: (?:bang|giay phep))?\b", "", q))
        still_valid = has(r"\b(?:con han|van (?:con|co) hieu luc|chua het han)\b", q)
        expired = has(r"\b(?:qua han|het han|qua thoi han)\b",
                      re.sub(r"\b(?:chua|khong) het han\b", "", q))
        if lost and still_valid and not expired:
            return Route("scope", "valid_lost")
        if expired and not still_valid and has(EXAM, q):
            cl = re.search(r"\b(?:hang|bang)\s+(b|c1|c|d1|d2|d|be|c1e|ce|d1e|d2e|de)\b", q)
            if cl:
                if lost and has(r"\b(?:bi |dang )?(?:tam giu|thu giu)\b",
                                re.sub(r"\b(?:khong|chua) (?:bi )?(?:tam giu|thu giu)\b", "", q)):
                    return Route("scope", "licence_seized")
                return Route("expiry", ("lost:" if lost else "regular:") + cl[1])
        if has(r"\b(?:cap|lam) truoc (?:nam |ngay )?2025\b", q) and still_valid and not lost:
            return Route("transition")
        if (has(r"\b(?:hang|bang)\s+b\b", q) and has(EXAM, q) and has(r"\b\d{1,2}\s*tuoi\b", q)
                and not expired):
            return Route("exam_age_b")
        if has(r"\btuoi\b", q) and has(EXAM, q) and has(r"\b(?:ngay|thoi diem)\b", q) and not expired:
            return Route("exam_date")
    if (not penalty and has(r"\b(?:bang|hang)\s+a1\b", q) and has(r"\b(?:phan khoi|cm3|cm³|cc|xi lanh|dien)\b", q)
            and has(r"\b(?:cap moi|quy dinh moi|cap tu nam 2025|moi cap)\b", q)
            and not has(r"\b(?:bang cu|cap truoc)\b", q)):
        return Route("licence_a1")
    if (not penalty and has(r"\b(?:o to con|xe hoi|xe con)\b", q)
            and has(r"\b(?:toi da|gioi han toc do)\b", q)
            and has(r"\b(?:trong khu (?:vuc )?dong dan|khu dong dan)\b", q)
            and not has(r"\b(?:ngoai khu|cao toc)\b", q)
            and has(r"\b(?:khong|chua) co bien\b", q)):
        wide = has(r"\b(?:duong doi|duong mot chieu(?: co)? (?:tu )?(?:hai|ba|bon|[2-9]) lan)\b", q)
        narrow = has(r"\bduong (?:hai chieu|mot chieu(?: co)? (?:mot|1) lan)\b", q)
        if wide and not narrow:
            return Route("urban_speed", "wide")
        if narrow and not wide:
            return Route("urban_speed", "narrow")
    if not penalty and has(r"\b(?:khoang cach|cach xe|cu ly)\b", q):
        m = re.search(r"\b(?:duoi|chua den|thap hon)\s*(\d+(?:[.,]\d+)?)\s*km\s*/\s*h\b", q)
        if (m and len(re.findall(r"\d+(?:[.,]\d+)?\s*km\s*/\s*h\b", q)) == 1
                and not has(r"\b(?:mua|suong mu|tron truot|deo doc|quanh co|bien bao)\b", q)
                and not has(r"\b(?:so sanh|hay|hoac|va)\s+\d", q)):
            return Route("distance_under", m[1].replace(",", "."))
    if not penalty:
        if has(r"\b(?:giay|chung nhan) dang ky xe\b", q) and has(r"\b(?:cap lai|xin cap|lam mat|bi mat|mat giay)\b", q):
            return Route("scope", "registration")
        if has(r"\b(?:den vang|den chuyen vang|tin hieu vang)\b", q) and "mui ten" not in q:
            return Route("scope", "yellow")
        if has(r"\bden do\b", q) and "re phai" in q and "khong co" in q and "mui ten xanh" not in q:
            return Route("scope", "red_without_arrow")
        if has(r"\btre(?: em)? \d+ tuoi\b", q) and has(r"\b(?:ghe truoc|canh tai xe)\b", q):
            return Route("scope", "child_front")
        if has(r"\b(?:qua|sang) duong\b", q) and has(r"\bkhong co (?:vach|cau|den)\b", q) and has(r"\b(?:the nao|lam sao)\b", q):
            return Route("scope", "pedestrian")
    return None


SCOPE_MESSAGES = {
    "registration": "Chưa có căn cứ đủ cụ thể trong bản dữ liệu này để trả lời thủ tục cấp lại đăng ký xe.",
    "yellow": "Chưa có căn cứ đủ cụ thể trong bản dữ liệu này cho tình huống đèn vàng bạn nêu.",
    "red_without_arrow": "Chưa có căn cứ đủ cụ thể trong bản dữ liệu này cho tình huống rẽ phải không có tín hiệu hoặc báo hiệu cho phép.",
    "child_front": "Chưa có căn cứ đã đối chiếu theo mốc thời gian để trả lời tình huống trẻ ngồi ghế trước.",
    "pedestrian": "Chưa có căn cứ đủ cụ thể trong bản dữ liệu này về cách qua đường tại nơi thiếu báo hiệu hoặc lối đi bộ.",
    "valid_lost": "Chưa có căn cứ đủ cụ thể về cấp lại bằng còn hạn bị mất. Không dùng quy định về bằng hết hạn để trả lời.",
    "licence_seized": "Bộ dữ liệu này chưa đối chiếu được trường hợp giấy phép đang bị tạm giữ. Không dùng quy định mất bằng để suy ra thủ tục.",
}


def _verified_units(detail):
    for row in detail.get("required_read", {}).get("unit_reads", []):
        unit = row.get("unit") or {}
        if row.get("source_proofs") and unit.get("text_original") and row.get("unit_id"):
            yield row["unit_id"], unit


def _answer(quote, cite, *, unit_id=None, attached=False, conditions=None, basis=None):
    return {"quote": quote, "citation": cite, "unit_id": unit_id,
            "evidence_kind": "attached" if attached else "direct",
            "conditions": conditions, "basis": basis or "Khớp tình huống trong nguồn đã truy xuất"}


def _urban_speed(record, citation, variant):
    rows = record.get("rows", [])
    if len(rows) != 1 or not record.get("source_proof"):
        return None
    row = rows[0]
    lead = row.get("owner_lead_original", "")
    if "trong khu vuc dong dan cu" not in normalize(lead) or row["owner_unit_id"] != record.get("owner_unit_id"):
        return None
    cells = {(c["row"], c["column"]): c for c in record.get("cells", [])
             if c["table_id"] == row["table_id"] and c["cell_id"] in row["source_cell_ids"]
             and c.get("source_pdf_sha256") and c.get("source_slices")
             and all(s.get("locator", {}).get("page_start") == c["page"]
                     and sha256(s["quote"].encode("utf-8")).hexdigest() == s.get("quote_sha256")
                     for s in c["source_slices"])}
    column, prefix = (1, "duong doi") if variant == "wide" else (2, "duong hai chieu")
    keys = (0, 1), (1, column), (row["row"], 0), (row["row"], column)
    if not all(key in cells for key in keys):
        return None
    header, road, vehicles, speed = (cells[key] for key in keys)
    if (not normalize(header["text"]).endswith("(km/h)") or not normalize(road["text"]).startswith(prefix)
            or not normalize(vehicles["text"]).startswith("cac loai xe co gioi")
            or not re.fullmatch(r"\d+", speed["text"].strip())):
        return None
    quote = " ".join(road["text"].split()) + ": " + speed["text"].strip() + " km/h"
    return _answer(quote, citation, conditions=lead + "\n" + vehicles["text"],
                   basis="Khớp khu vực và loại đường trong bảng tốc độ") | {
                       "source_cell_ids": [cells[key]["cell_id"] for key in keys]
                   }


def match(route, row, detail):
    cite = row["citation_path"]
    r = detail["record"]
    raw = r.get("text_original") or r.get("source_original") or ""
    t = normalize(raw)
    units = _verified_units(detail)
    f, v = route.family, route.variant
    if row["record_type"] != "table-retrieval.v1" and not detail.get("source_proofs"):
        return None
    if f == "arrows" and cite.startswith("QCVN/") and row["record_type"] == "source-retrieval.v1":
        cue = {"u_turn": r"cho phep quay dau neu khong co bao hieu cam quay dau",
               "green_with_stop": r"mui ten mau xanh.{0,85}tin hieu do hoac vang.{0,150}phai nhuong",
               "red_with_green": r"mui ten mau do.{0,90}den chinh mau xanh.{0,90}khong duoc di theo huong mui ten"}[v]
        for uid, u in units:
            uq = u["text_original"]
            if normalize(uq) in t and has(cue, normalize(uq)):
                designation = u.get("designation", "")
                source_cite = r.get("source_record", {}).get("citation_path", "")
                scope, sep, parent = source_cite.rpartition(" > ")
                if sep and designation.startswith(parent + ".") and uq.startswith(designation + "."):
                    return _answer(uq, scope + sep + designation, unit_id=uid)
    if f == "urban_speed" and row["record_type"] == "table-retrieval.v1" and cite.startswith("38/2024/"):
        return _urban_speed(r, cite, v)
    if f == "distance_under" and row["record_type"] == "source-retrieval.v1" and cite.startswith("38/2024/"):
        for uid, u in units:
            ut = normalize(u["text_original"])
            m = re.search(r"toc do duoi\s*(\d+(?:[.,]\d+)?)\s*km/h", ut)
            if m and "chu dong giu khoang cach an toan phu hop" in ut and Decimal(v) <= Decimal(m[1].replace(",", ".")):
                return _answer(u["text_original"], u["citation_path"], unit_id=uid, attached=True)
    if f == "transition" and cite.startswith("36/2024/") and has(
        r"giay phep lai xe duoc cap truoc ngay luat nay co hieu luc thi hanh duoc tiep tuc su dung theo thoi han", t
    ):
        return _answer(raw, cite)
    if f == "exam_date" and cite.startswith("35/2024/TT-") and "du tuoi (tinh den ngay du sat hach lai xe)" in t:
        return _answer(raw, cite)
    if f == "expiry" and cite.startswith("35/2024/TT-") and "qua thoi han su dung" in t and "sat hach ly thuyet" in t:
        variant, cl = v.split(":")
        start = re.search(r"giay phep lai xe cac hang ([\w, ]+?) (?:bi mat|qua thoi han)", t)
        if start and cl in {c.strip() for c in start[1].split(",")} and ("bi mat" in t) == (variant == "lost"):
            return _answer(raw, cite, basis="Khớp hạng và tình trạng của giấy phép")
    if f == "exam_age_b" and cite.startswith("35/2024/TT-") and "du tuoi (tinh den ngay du sat hach lai xe)" in t:
        for uid, u in units:
            ut = normalize(u["text_original"])
            classes = re.search(r"tuoi tro len duoc cap giay phep lai xe hang ([a-z0-9 ,]+?)(?:, duoc|;|\.)", ut)
            if classes and "b" in {c.strip() for c in classes[1].split(",")} and u.get("law_id") == "36/2024/QH15":
                return _answer(u["text_original"], u["citation_path"], unit_id=uid, attached=True, conditions=raw)
    if f == "licence_a1":
        for uid, u in units:
            if u.get("law_id") == "36/2024/QH15" and has(r"hang a1 cap cho nguoi lai xe mo to hai banh.*dung tich xi-lanh",
                                                        normalize(u["text_original"])):
                return _answer(u["text_original"], u["citation_path"], unit_id=uid, attached=True,
                               basis="Phạm vi giấy phép hạng A1 theo hạng cấp mới")
    return None
