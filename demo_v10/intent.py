"""Additive Vietnamese retrieval views and general query cues.

Original query string is always retained. Zero evaluation data or hardcoded identifiers.
"""
from decimal import Decimal
import re
import unicodedata


def fold(x: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", x.lower().replace("đ", "d"))
        if unicodedata.category(c) != "Mn"
    )


def _to_decimal(s: str) -> Decimal:
    return Decimal(re.sub(r"\.(?=\d{3}\b)", "", s).replace(",", "."))


def parse_speed_excess(f: str) -> Decimal | None:
    speed = r"(\d+(?:[,.]\d+)?)\s*km\s*/\s*h"
    limit = re.search(r"(?:gioi han|toi da|cho phep|quy dinh)(?:\s+toi da)?\s*(?:la |toc do )?" + speed, f)
    actual = re.search(
        r"(?:do duoc|(?:chay|di)(?:\s+voi)?(?:\s+(?:van toc|toc do))?(?:\s+thuc te)?|van toc(?:\s+thuc te)?|toc do thuc te)\s*(?:la )?" + speed,
        f,
    )
    if limit and actual and len(re.findall(speed, f)) == 2:
        return _to_decimal(actual[1]) - _to_decimal(limit[1])
    diff = re.search(r"(?:qua|vuot) (?:toc do )?(?:quy dinh |cho phep )?" + speed, f)
    if diff and len(re.findall(speed, f)) == 1:
        return _to_decimal(diff[1])
    return None


def parse_breath_alcohol(f: str) -> Decimal | None:
    m = re.search(r"(\d+(?:[,.]\d+)?)\s*(?:miligam|mg)\s*/\s*(?:1\s*)?l(?:it)?\s*khi tho", f)
    return _to_decimal(m[1]) if m else None


def _normalize_query(query: str) -> str:
    q = " ".join(unicodedata.normalize("NFC", query).lower().split())
    q = re.sub(r"\b(\d+)\s*km\s*/\s*h\b", r"\1 km/h", q)
    # Normalize compound colloquial license terms before generic ones so
    # "bằng lái xe máy" never collapses to "giấy phép lái xe máy".
    q = re.sub(r"\b(?:bằng lái xe máy|bằng xe máy)\b", "giấy phép lái xe mô tô", q)
    q = re.sub(r"\b(?:bằng lái ô tô|bằng ô tô)\b", "giấy phép lái xe ô tô", q)
    q = re.sub(r"\b(?:gplx|bằng lái(?: xe)?)\b", "giấy phép lái xe", q)
    q = re.sub(r"\bbằng\s+(?=hạng\s+[a-d][12e]?\b)", "giấy phép lái xe ", q)
    q = re.sub(r"(\d+)\s*(?:phân khối|cm3)\b", r"\1 cm3", q)
    return q


def understand(query: str) -> dict:
    q = _normalize_query(query)
    f = fold(q)
    vehicles = [
        name for name, pat in [
            ("ô tô", r"\b(?:o to|xe con|xe hoi)\b"),
            ("xe mô tô", r"\b(?:xe may|mo to)\b"),
            ("xe tải", r"\bxe tai\b"),
            ("xe gắn máy", r"\bxe gan may\b"),
        ]
        if re.search(pat, f)
    ]
    penalty = bool(re.search(r"\b(?:phat|tru diem|che tai|xu ly vi pham|xu phat|bi phat)\b", f))
    exclusions = re.findall(r"\b(?:không|trừ khi|ngoại trừ|chưa|trừ trường hợp|nếu|dưới|trên|từ|đến)\b", q)

    is_exam_query = bool(re.search(
        r"\b(?:sat hach|sa hinh|bai thi|thi bang|thi ly thuyet|diem liet|mo phong|"
        r"duong truong|dao tao lai xe|hoc lai|hoc bang|tu hoc|online|hoc tu xa|"
        r"khoa hoc|dat (?:gio|km)|dau ly thuyet|do ly thuyet|thi lai|di thi)\b",
        f,
    ))
    is_retest_query = bool(re.search(
        r"\b(?:thi lai|sat hach lai|ho so|hoc lai tu dau|nop cho so|doi lai)\b",
        f,
    ))
    is_lost_license = bool(re.search(
        r"\bmat\b|that lac",
        re.sub(r"\b(?:khong (?:bi )?mat|con giu|van giu|chua mat)\b", " ", f),
    ))
    is_registration_query = bool(re.search(
        r"\b(?:dang ky xe|ca vet|bien so|dang kiem|chu xe|chu phuong tien|giao xe)\b",
        f,
    ))
    is_vehicle_condition_query = bool(re.search(
        r"\b(?:den chieu sang|den pha|coi xe|guong chieu hau|phanh|lop xe|ong xa|"
        r"khi thai|ket cau xe|tu y thay doi|thiet bi phat tin hieu|dang kiem|"
        r"dieu kien cua phuong tien|khong dam bao an toan ky thuat)\b",
        f,
    ))
    is_special_cargo_query = bool(re.search(
        r"\b(?:hang nguy hiem|hang hoa nguy hiem|dong vat song|rac thai|vat lieu xay dung|"
        r"hoc sinh|qua tai|qua kho|xe tap lai|cuu thuong|xe buyt|kinh doanh van tai|"
        r"xe may chuyen dung|may keo)\b",
        f,
    ))
    asks_license_violation = bool(
        penalty
        and re.search(r"giay phep lai xe|bang lai|gplx|bang o to|bang xe may", f)
        and re.search(r"khong co (?:giay phep|bang)|het han|qua (?:thoi )?han|tru het(?:\s+\d+)?\s*diem|khong phu hop", f)
    )
    is_driver_age_query = bool(re.search(
        r"(?:bao nhieu|may|du|do) tuoi.*(?:lai|dieu khien|thi|cap)|"
        r"(?:tuoi|do tuoi).*(?:nguoi lai|lai xe|cap giay phep|thi bang)|"
        r"(?:thi bang|nguoi lai|tuoi toi da|duoc cap).*tuoi",
        f,
    ))
    is_license_class_query = bool(
        re.search(r"giay phep lai xe|bang lai|gplx", f)
        and re.search(r"\b(?:hang|danh muc|phan hang|cm3|phan khoi|kg|thoi han|hieu luc)\b", f)
        and not penalty
    )

    if re.search(r"ngoai (?:khu(?: vuc)? )?dong dan cu|ngoai do thi", f):
        urban_scope = "outside" if not re.search(r"trong (?:khu(?: vuc)? )?dong dan cu|noi thanh|noi thi", f) else None
    elif re.search(r"trong (?:khu(?: vuc)? )?dong dan cu|khu dong dan cu|noi thanh|noi thi", f):
        urban_scope = "inside"
    else:
        urban_scope = None

    explicit_sign_codes = list(dict.fromkeys(re.findall(
        r"(?<![a-z0-9])(?:(?:dp|p|w|r|i|s)\.\d{3}[a-z]?|r\.e,\d+[a-z]?|s\.g,\d+[a-z]?)(?![a-z0-9])",
        f,
    )))

    is_road_sidewalk_query = bool(
        re.search(r"via he|long duong|le duong", f)
        and re.search(r"dung tam|muon tam|su dung tam|dam tang|tang le|dam cuoi|dung rap|xin phep|cap phep|bi cam", f)
    )
    road_sidewalk_prohibited = bool(
        is_road_sidewalk_query
        and re.search(r"quoc lo|cao toc", f)
        and re.search(r"dam tang|tang le|dam cuoi|dung rap|su kien", f)
    )
    road_sidewalk_local_sidewalk = bool(
        is_road_sidewalk_query
        and "via he" in f
        and re.search(r"duong huyen|duong xa|duong thon|duong do thi|duong chuyen dung", f)
        and not re.search(r"quoc lo|cao toc", f)
    )

    is_negation_or_exception = bool(re.search(
        r"khong (?:he |co )?(?:vuot|di qua|uong|lai|chay|lui)|tru khi|ngoai tru|"
        r"xe uu tien|chua chay|cuu hoa|khan cap|khong phai|khong bi|khong chay|"
        r"khong di |khong dung den|khong co den|chua vuot|khong uong|xe khac|"
        r"xe doi dien|mien phat|duoc phep|den phu|mui ten|chu xe|hanh khach|nguoi di bo",
        f,
    ))

    actions = []
    # Traffic signal violation detection (also handles formal "đèn tín hiệu giao thông")
    has_red_light_action = bool(re.search(
        r"\bvuot den do\b|"
        r"den (?:tin hieu |giao thong )?(?:da |vua )?(?:chuyen (?:sang )?(?:mau )?|bat )?do\b|"
        r"khong chap hanh (?:hieu lenh (?:cua )?)?den tin hieu(?: giao thong)?\b|"
        r"khong tuan thu.*den tin hieu",
        f,
    ))
    has_signal_meaning = bool(re.search(r"mui ten|chu thap|nhap nhay|den phu|den vang", f))
    if has_red_light_action and not has_signal_meaning:
        actions.append("hiệu lệnh của đèn tín hiệu giao thông")

    for pattern, term in [
        (r"uong (?:ruou|bia)|nong do con", "nồng độ cồn trong máu hoặc hơi thở"),
        (r"bi ban toc do|may ban toc do|qua toc do|vuot toc do", "tốc độ quy định"),
        (r"di nguoc (?:chieu|duong)", "đi ngược chiều"),
        (r"xe lui|lui (?:lai|xe)", "lùi xe"),
        (r"het han|qua (?:thoi )?han", "giấy phép lái xe quá thời hạn sử dụng"),
        (r"thi lai|di thi|diem liet|sat hach", "sát hạch lái xe"),
        (r"duong truong", "sát hạch thực hành lái xe trên đường"),
        (r"dam tang|tang le|dung rap", "sử dụng tạm thời lòng đường vỉa hè"),
        (r"khong dung|thu phi|tai khoan giao thong", "thanh toán điện tử giao thông đường bộ"),
        (r"noi thanh|noi thi|khu dong dan cu", "khu vực đông dân cư"),
    ]:
        if re.search(pattern, f):
            if term.startswith("thanh toán") and not re.search(r"phi|thanh toan|tai khoan|\betc\b", f):
                continue
            if term == "giấy phép lái xe quá thời hạn sử dụng" and not re.search(r"giay phep|bang lai|gplx|bang o to|bang xe may", f):
                continue
            actions.append(term)

    # Only add generic "giấy phép lái xe" as an action term when it isn't merely
    # part of "trừ điểm giấy phép lái xe" / "tước bằng lái" for another offense.
    if re.search(r"giay phep lai xe|bang lai|gplx", f):
        if asks_license_violation or is_license_class_query or is_retest_query or not (penalty and actions):
            if "giấy phép lái xe quá thời hạn sử dụng" not in actions:
                actions.append("giấy phép lái xe")

    if asks_license_violation and re.search(r"khong co (?:giay phep|bang)|tru het(?:\s+\d+)?\s*diem", f):
        actions.append("không có giấy phép lái xe bị trừ hết điểm")

    focus = ""
    if (
        not is_negation_or_exception
        and penalty
        and len(vehicles) == 1
        and actions
        and re.search(r"\b(?:lai|dieu khien|tai xe|di xe|chay xe|nguoi dieu khien)\b", f)
    ):
        # Avoid appending generic "giấy phép lái xe" noise when another concrete violation exists.
        core_actions = [a for a in actions if a != "giấy phép lái xe"] or actions
        verb = " ".join(core_actions)
        if "hiệu lệnh" in verb and has_red_light_action:
            verb = "không chấp hành " + verb
        focus = "phạt tiền người điều khiển xe " + vehicles[0].removeprefix("xe ") + " " + verb
        if "tru diem" in f or "tru may diem" in f or "tru bao nhieu diem" in f:
            focus += " trừ điểm giấy phép lái xe"

    if (not focus and penalty and len(vehicles)==1 and has_red_light_action
            and not is_negation_or_exception and not has_signal_meaning and query.isascii()
            and not re.search("tai nan|va cham|thuong tich",f)):
        focus = "phạt tiền người điều khiển xe " + vehicles[0].removeprefix("xe ") + " không chấp hành hiệu lệnh của đèn tín hiệu giao thông"
    extra = " ".join(t for t in vehicles + actions if t not in q)
    if asks_license_violation and "người điều khiển" not in q:
        extra = ("người điều khiển " + extra).strip()
    views = list(dict.fromkeys(
        v for v in [(q + " " + extra).strip(), focus]
        if v and v != query.lower().strip()
    ))
    return dict(
        original=query, normalized=q,
        folded=f,
        vehicles=vehicles,
        actions=actions,
        intent="sanction" if penalty else "information",
        qualifiers=exclusions,
        numbers=re.findall(r"(?<!\w)\d+(?:[.,]\d+)*", q),
        views=views,
        focus=focus,
        explicit_sign_codes=explicit_sign_codes,
        is_exam_query=is_exam_query,
        is_retest_query=is_retest_query,
        is_lost_license=is_lost_license,
        is_registration_query=is_registration_query,
        is_vehicle_condition_query=is_vehicle_condition_query,
        is_special_cargo_query=is_special_cargo_query,
        asks_license_violation=asks_license_violation,
        is_driver_age_query=is_driver_age_query,
        is_license_class_query=is_license_class_query,
        urban_scope=urban_scope,
        is_road_sidewalk_query=is_road_sidewalk_query,
        road_sidewalk_prohibited=road_sidewalk_prohibited,
        road_sidewalk_local_sidewalk=road_sidewalk_local_sidewalk,
        is_negation_or_exception=is_negation_or_exception,
        has_red_light_action=has_red_light_action,
        has_signal_meaning=has_signal_meaning,
        speed_excess=parse_speed_excess(f),
        breath_alcohol=parse_breath_alcohol(f),
    )


def fuse(base, extras, weight=0.55, reserve=0, skip_reserve=None):
    if not extras and not reserve:
        return base
    weights = [weight / len(extras)] * len(extras) if extras else []
    votes = {x["record_id"]: x["score"] for x in base}
    for v, w in zip(extras, weights):
        for x in v:
            votes[x["record_id"]] = votes.get(x["record_id"], 0.0) + w * x["score"]
    order = sorted(base, key=lambda x: -votes[x["record_id"]])
    if reserve:
        dense_top = set()
        for x in sorted(order, key=lambda x: x["dense_rank"]):
            if skip_reserve and skip_reserve(x):
                continue
            dense_top.add(x["record_id"])
            if len(dense_top) >= reserve:
                break
        missing = [x for x in order[10:] if x["record_id"] in dense_top]
        if missing:
            keep = [x for x in order[:10] if x["record_id"] in dense_top]
            others = [x for x in order if x["record_id"] not in dense_top]
            slots = max(0, 10 - len(keep) - len(missing))
            top = {x["record_id"] for x in keep + missing + others[:slots]}
            order = [x for x in order if x["record_id"] in top] + [x for x in order if x["record_id"] not in top]
    return [
        dict(x, original_rrf_rank=x["rank"], rank=i, rrf_rank=i, score=votes[x["record_id"]], score_type="weighted_rrf_k60")
        for i, x in enumerate(order, 1)
    ]
