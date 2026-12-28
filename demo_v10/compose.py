"""Extractive answers with TT38 speed and distance clarify-expansion protection."""
import re
from decimal import Decimal
from hashlib import sha256

import evidence
from answers import fold, result
from question_parts import dat_requirements, driver_age, learning_format, split_facets, vehicle
from ranking import interval_match, query_facts


def text(links):
    return " ".join(x["text"].strip() for x in links)


def passages(hits, read):
    candidates = []
    for hit in hits:
        for unit in read(hit["record_id"]):
            candidates.append(dict(unit, hit=hit, value=fold(text(unit["body"])), lead=fold(text(unit["context"]))))
    return sorted(candidates, key=lambda u: u["role"].startswith("dependency:"))


def number(s):
    return Decimal(re.sub(r"\.(?=\d{3}\b)", "", s).replace(",", "."))


def bound(value, line, unit):
    limits = re.search(
        r"(tren|tu|den|duoi)\s+([\d.,]+)\s*" + unit + r"\b(?: den (duoi )?([\d.,]+)\s*" + unit + r"\b)?",
        line,
    )
    if not limits:
        return False
    op, low, strict, high = limits.groups()
    edge = number(low)
    valid = {"tren": value > edge, "tu": value >= edge, "den": value <= edge, "duoi": value < edge}
    return valid[op] and (not high or (value < number(high) if strict else value <= number(high)))


def excess(q):
    from intent import parse_speed_excess

    return parse_speed_excess(q)


def refers(action, consequence):
    """Resolve grouped references to a point or a whole clause in the same article."""
    address = re.fullmatch(r"(.+ > Điều \d+) > Khoản (\d+) > Điểm (\w)", action["path"])
    if not address or not consequence["path"].startswith(address[1] + " > "):
        return False
    if "Điều này" not in text(consequence["body"]) or " > Điểm " not in consequence["path"]:
        return False
    letters = []
    for token in re.finditer(r"điểm ([a-zđ])\b|khoản (\d+)|;", text(consequence["body"]).lower()):
        if token[1]:
            letters.append(token[1])
        else:
            if token[2] == address[2] and (not letters or address[3] in letters):
                return True
            letters = []
    return False


def sanction_action_phrases(q):
    """Return explicit affirmative action clauses after the stated vehicle."""
    match = re.search(r"\b(?:muc phat|xu phat|bi phat|phat bao nhieu|che tai)\b", q)
    if not match:
        return ()
    subject = re.search(r"\b(?:dieu khien|lai) xe (?:mo to|may|gan may|o to|con|hoi)\s+(.+)", q)
    if not subject:
        return ()
    action = re.split(r"\s*(?:[?!.;]|,|\bthi\b|\bbi (?:phat|tru)\b)", subject[1], maxsplit=1)[0]
    action = re.sub(r"\s+(?:phat (?:bao nhieu|the nao)|muc phat|nhu the nao)$", "", action)
    if re.search(r"\b(?:co duoc|khong|tru khi|ngoai le|uu tien|khan cap|gay tai nan)\b|\d", action):
        return ()
    phrases = tuple(re.split(r"\s+(?:hoac|va)\s+", action.strip()))
    return phrases if 1 <= len(phrases) <= 3 and all(len(p.split()) >= 3 for p in phrases) else ()


def matches_sanction_action(value, phrases):
    # The exception text must never count as affirmative evidence of the act.
    operative = " ".join(re.split(r"\btru\b", segment, maxsplit=1)[0] for segment in value.split(";"))
    return all(re.search(r"\b" + re.escape(phrase) + r"\b", operative) for phrase in phrases)


def alcohol_interval(line, suffix):
    """Parse only explicit sourced alcohol inequalities, without filling gaps."""
    value = r"(\d+(?:,\d+)?)"
    m = re.search(r"(chua vuot qua|vuot qua) " + value + r" miligam(?: den " + value + r" miligam)?/" + suffix, line)
    if not m:
        return None
    return (Decimal(0), number(m[2])) if m[1] == "chua vuot qua" else (number(m[2]), number(m[3]) if m[3] else None)


def covers_positive(intervals):
    if not intervals or any(x is None for x in intervals):
        return False
    end = Decimal(0)
    for low, high in sorted(set(intervals), key=lambda x: x[0]):
        if low != end:
            return False
        if high is None:
            return True
        if high <= low:
            return False
        end = high
    return False


class Card:
    def __init__(self, entries):
        self.entries = entries
        self.parts = []
        self.missing = []
        self.ask = []

    def find(self, pattern, *, lead="", within=None):
        from legal_match import authority_rank, record_type_rank

        matches = [
            u
            for u in self.entries
            if re.search(pattern, u["value"])
            and re.search(lead, u["lead"])
            and (not within or u["path"].startswith(within))
        ]
        if not matches:
            return None
        # Prefer primary non-dependency sources and higher statutory authority
        # (Law > Decree > Circular > QCVN), keeping stable retrieval order on ties.
        return min(
            matches,
            key=lambda u: (
                u["role"].startswith("dependency:"),
                authority_rank(u["path"]),
                record_type_rank(u["hit"].get("record_type")),
            ),
        )

    def put(self, label, unit, *, context=False):
        if not unit:
            self.missing.append(label)
            return
        links = (unit["context"] if context else []) + unit["body"]
        excerpt = "\n".join(l["text"] for l in links)
        for row in unit.get("rows", []):
            excerpt += "\n" + " | ".join(text(cell) for cell in row)
            links = links + [l for cell in row for l in cell]
        if any(
            not l.get("locator")
            or not l.get("href")
            or not l.get("position")
            or not l.get("raw_sha256")
            or sha256(l["text"].encode()).hexdigest() != l.get("quote_sha256")
            for l in links
        ):
            raise ValueError("Căn cứ thiếu locator hoặc sai proof/quote binding")
        hit = unit["hit"]
        self.parts.append({
            "facet": label,
            "record_id": hit["record_id"],
            "rank": hit["rank"],
            "citation_path": unit["path"],
            "excerpt": excerpt,
            "source": links[0],
            "sources": links,
            "role": unit["role"],
        })
        if unit.get("training_row"):
            self.parts[-1]["typed_table_evidence"] = unit["training_row"]

    def finish(self):
        if self.ask:
            return result("clarify", " ".join(self.ask), self.parts, self.missing)
        if self.missing:
            return result(
                "partial" if self.parts else "related",
                "Chỉ đối chiếu được một phần." if self.parts else "Chưa tìm đủ nguồn áp dụng.",
                self.parts,
                self.missing,
            )
        if self.parts:
            return result("full", "Đã ghép các trích đoạn theo từng vế. Cần đối chiếu điều kiện đi kèm.", self.parts)


def penalties(q, card):
    car = re.search(r"\b(o to|xe con|xe hoi)\b", q)
    moto = re.search(r"\b(mo to|xe may|xe gan may)\b", q)
    if not car and not moto:
        card.ask.append("Bạn điều khiển loại phương tiện nào?")
        return
    if re.search(r"gay tai nan|gay thuong tich", re.sub("khong gay tai nan", "", q)):
        card.missing.append("Chế tài có xét hậu quả tai nạn")
        return
    expired = re.search(r"het han|qua (?:thoi )?han", q)
    absent = re.search(r"khong co (?:giay phep|bang)|tru het", q)
    if expired or absent:
        if absent:
            for vehicle_name, pattern in [("Mô tô", r"xe mo to hai banh"), ("Ô tô", "dieu khien xe o to")]:
                if (vehicle_name == "Mô tô" and moto) or (vehicle_name == "Ô tô" and car):
                    items = [
                        u
                        for u in card.entries
                        if "khong co giay phep lai xe" in u["value"]
                        and "phat tien tu" in u["lead"]
                        and re.search(pattern, u["lead"])
                    ]
                    for unit in items:
                        card.put(vehicle_name + " · không có giấy phép hoặc hết điểm", unit, context=True)
                    if len(items) < (2 if vehicle_name == "Mô tô" else 1):
                        card.missing.append("Các nhóm " + vehicle_name)
        if expired and car:
            for key, label in [("duoi", "Dưới"), ("tu", "Từ")]:
                unit = card.find(r"het han su dung " + key + r" 0?1 nam", lead="phat tien tu.*dieu khien xe o to")
                card.put(label + " một năm" + (" trở lên" if key == "tu" else ""), unit, context=True)
        if expired and moto and not re.search(r"o to (?:da )?het han", q):
            duration = card.find(r"giay phep lai xe cac hang a1, a, b1 khong thoi han")
            if car and absent and duration:
                card.put("Phạm vi GPLX không thời hạn · không gộp với khung hết hạn của ô tô", duration)
            else:
                card.ask.append(
                    "Hãy cho biết hạng giấy phép mô tô và tình trạng hiệu lực cụ thể; không áp khung hết hạn của ô tô sang mô tô."
                )
        return
    if car and moto:
        card.missing.append("Tách riêng chế tài cho từng loại xe")
        return
    actor = "nguoi dieu khien xe o to" if car else "nguoi dieu khien xe mo to"
    eligible = [u for u in card.entries if actor in u["lead"] and "phat tien tu" in u["lead"]]
    include_linked_consequence = False
    delta = excess(q)
    if re.search("khong (?:chay qua|vuot qua)|mien phat|xe uu tien|nhiem vu khan cap", q):
        card.missing.append("Ngoại lệ hoặc điều kiện loại trừ hành vi")
        return
    if delta is not None and delta <= 0:
        card.missing.append("Không xác định hành vi vượt tốc độ từ số thực chạy không lớn hơn giới hạn; không áp chế tài vượt tốc độ")
        return
    if delta is not None and delta > 0:
        label = f"Vượt {delta} km/h · hành vi và khung phạt"
        matches = [u for u in eligible if "chay qua toc do quy dinh" in u["value"] and bound(delta, u["value"], "km/h")]
    elif re.search(r"den (?:tin hieu |giao thong )?(?:da chuyen sang )?(?:mau )?do\b|khong chap hanh.*den tin hieu", q):
        if re.search(r"mui ten|csgt|nguoi dieu khien giao thong|khong vuot|den phu|duoc phep", q):
            card.missing.append("Hiệu lệnh và ngoại lệ tại vị trí giao nhau")
            return
        label = "Không chấp hành đèn tín hiệu · khung phạt"
        matches = [u for u in eligible if re.search(r"^\w\) khong chap hanh hieu lenh cua den tin hieu", u["value"])]
    elif "cao toc" in q and re.search("lui|quay dau|nguoc chieu", q):
        label = "Hành vi trên cao tốc · khung phạt và ngoại lệ"
        matches = [
            u
            for u in eligible
            if "lui xe tren duong cao toc" in u["value"] and "quay dau xe" in u["value"] and "nguoc chieu" in u["value"]
        ]
    elif re.search("khi tho|hoi tho|nong do con|ruou bia", q):
        sample = re.search(r"(\d+,\d+)\s*(?:miligam|mg)\s*/\s*(?:1\s*)?l", q)
        if not sample:
            tiers = list({u["path"]: u for u in eligible if "trong mau hoac hoi tho co nong do con" in u["value"]}.values())
            consequences = 0
            for unit in tiers:
                card.put("Nồng độ cồn · mức phạt theo ngưỡng", unit, context=True)
                penalty = next(
                    (u for u in card.entries if re.search("bi tru diem giay phep|bi tuoc quyen", u["value"]) and refers(unit, u)),
                    None,
                )
                if penalty:
                    card.put("Dẫn chiếu hình thức bổ sung", penalty)
                    consequences += 1
            complete_ranges = all(
                covers_positive([alcohol_interval(u["value"], suffix) for u in tiers])
                for suffix in ["1 lit khi tho", "100 mililit mau"]
            )
            if not complete_ranges:
                card.missing.append("Pool chưa có đủ các ngưỡng nồng độ cồn liên tục từ nguồn")
            if consequences != len(tiers) or not tiers:
                card.missing.append("Dẫn chiếu xử lý giấy phép của các ngưỡng chưa đầy đủ")
            return

        def breath_match(line):
            ranges = re.search(r"(chua vuot qua|vuot qua) (\d+,\d+) miligam(?: den (\d+,\d+) miligam)?/1 lit khi tho", line)
            if not ranges:
                return False
            v = number(sample[1])
            return (
                0 < v <= number(ranges[2])
                if ranges[1].startswith("chua")
                else v > number(ranges[2]) and (not ranges[3] or v <= number(ranges[3]))
            )

        label = "Nồng độ trong khí thở · khung phạt"
        matches = [u for u in eligible if breath_match(u["value"])]
    elif "qua toc do" in q and not re.search(r"(?:vuot|qua) \d", q):
        from interval_overview import overview

        if overview(q, card, eligible):
            return
        tiers = [u for u in eligible if re.search(r"^\w\) dieu khien xe chay qua toc do quy dinh (?:tu|tren) \d", u["value"])]
        for tier in tiers:
            card.put("Khung phạt theo tốc độ vượt", tier, context=True)
            points = next((u for u in card.entries if "bi tru diem giay phep" in u["value"] and refers(tier, u)), None)
            if points:
                card.put("Dẫn chiếu trừ điểm", points)
        card.missing.append("Chưa xác nhận đủ các khoảng tốc độ và trường hợp trừ điểm")
        return
    else:
        phrases = sanction_action_phrases(q)
        label = "Hành vi, khung phạt và ngoại lệ trong điều khoản"
        by_citation = {}
        for u in eligible:
            if (phrases and u["path"].startswith("168/2024/NĐ-CP > ")
                    and " > Điểm " in u["path"] and matches_sanction_action(u["value"], phrases)):
                by_citation.setdefault(u["path"], u)
        matches = list(by_citation.values())
        include_linked_consequence = bool(matches)
    action = matches[0] if len(matches) == 1 else None
    card.put(label, action, context=True)
    explicitly_asked = re.search(r"tru |diem|xu ly bang|tuoc", q)
    ask_consequence = include_linked_consequence or bool(re.search(r"\bxu ly\b|\bche tai\b|\bbi sao\b", q))
    if explicitly_asked or (ask_consequence and action):
        consequence = next(
            (
                u
                for u in card.entries
                if action and re.search(r"bi tru diem giay phep lai xe \d+ diem|bi tuoc quyen su dung", u["value"]) and refers(action, u)
            ),
            None,
        )
        if consequence or explicitly_asked:
            card.put("Xử lý giấy phép · dẫn chiếu đến hành vi", consequence)


def licences(q, card):
    for pattern, unit, veh, label in [
        (r"(\d+)\s*(?:phan khoi|cc|cm3)", "cm3", "mo to hai banh", "Mô tô hai bánh · dung tích xi-lanh"),
        (r"([\d.]+)\s*kg", "kg", "o to tai", "Ô tô tải · khối lượng toàn bộ theo thiết kế"),
    ]:
        values = re.findall(pattern, q)
        if not values:
            continue
        if unit == "kg" and ("tai" not in q or "thiet ke" not in q or "tai trong" in q):
            card.ask.append("Đây có phải khối lượng toàn bộ theo thiết kế của xe tải không?")
            continue
        if unit == "cm3" and ("mo to" not in q or "ba banh" in q):
            card.missing.append("Phân loại xe theo số bánh và công suất")
            continue
        for value in values:
            match = next(
                (
                    u
                    for u in card.entries
                    if veh in u["value"] and re.search(r"hang \w+ cap cho nguoi lai", u["value"]) and bound(number(value), u["value"], unit)
                ),
                None,
            )
            card.put(f"{label} {value} {unit}", match)
    if "xe tai" in q and "kg" not in q:
        card.ask.append("Khối lượng toàn bộ theo thiết kế của xe tải là bao nhiêu?")


def age(q, card):
    if "xe gan may" in q or "50cc" in q:
        card.put("Điều kiện tuổi đối với xe gắn máy", card.find("nguoi du .*duoc dieu khien xe gan may"))
        if "50cc" in q:
            card.ask.append("Xe có vận tốc thiết kế lớn nhất bao nhiêu để xác định loại xe?")
    if re.search("toi da|giuong nam|tren .*cho", q):
        card.put("Giới hạn tuổi theo giới tính và loại xe", card.find("tuoi toi da cua nguoi lai.*giuong nam"))
    classes = re.findall(r"\b(?:[abcde]\d?e?)\b", re.sub(r"^.*?(?:thi bang|hang) ", "", q).split(" va ")[0])
    if "cac hang" in q:
        classes = ["a", "b", "c", "d1", "d"]
    for name in classes:
        unit = card.find(r"nguoi du \d+ tuoi.*duoc cap giay phep lai xe hang [^;]*\b" + name + r"\b")
        if not unit or all(x["citation_path"] != unit["path"] for x in card.parts):
            card.put("Tuổi cấp giấy phép · " + name.upper(), unit)


def retest(q, card):
    lost = re.search(r"\bmat\b", re.sub(r"khong (bi )?mat", "", q))
    pattern = "bi mat nhung qua thoi han" if lost else r"^(?!.*bi mat).*qua thoi han su dung"
    threshold = card.find(pattern + ".*qua han duoi.*qua han tu")
    card.put("Sát hạch lại · " + ("giấy phép bị mất" if lost else "giấy phép quá hạn"), threshold)
    if "hoc lai" in q:
        card.put("Điều kiện ôn tập", card.find("khong phai hoc lai theo chuong trinh"))
    if "ho so" in q:
        lead = card.find("do giay phep lai xe qua thoi han.*ho so bao gom")
        if not lead:
            lead = card.find("giay to quy dinh tai diem", lead="do giay phep lai xe qua thoi han")
        card.put("Hồ sơ và nơi nộp", lead, context=True)
        if not lead:
            return
        parent = lead["path"].split(" > Điểm")[0] + " > Điểm"
        for label, rule in [
            ("Giấy tờ", "giay to quy dinh tai diem"),
            ("Mẫu đơn", "don de nghi theo mau"),
            ("Giấy khám", "giay kham suc khoe"),
        ]:
            card.put(label, card.find(rule, within=parent))
        doc = card.find("the tam tru.*the thuong tru.*nguoi nuoc ngoai", within=lead["path"].split(" > Chương")[0])
        ref = card.find("giay to quy dinh tai diem", within=parent)
        if not ref:
            doc = None
        if doc and ref:
            match = re.search(r"điểm (\w) khoản (\d+) Điều (\d+)", text(ref["body"]))
            if not match or not doc["path"].endswith(f"Điều {match[3]} > Khoản {match[2]} > Điểm {match[1]}"):
                doc = None
        card.put("Giấy tờ được dẫn chiếu · chỉ với đối tượng nêu tại điểm này", doc, context=False)


def passenger(q, card):
    rule = card.find(r"nguoi lai xe mo to hai banh.*chi duoc cho mot nguoi")
    card.put("Số người được chở · quy tắc và phạm vi ngoại lệ", rule)
    child = card.find(r"tre em duoi 12 tuoi", within=rule["path"] if rule else None)
    age_m = re.search(r"(?:con|tre)(?: em)?\s+(\d+)\s*tuoi", q)
    threshold = re.search(r"duoi (\d+) tuoi", child["value"]) if child else None
    applies = bool(child and age_m and threshold and int(age_m[1]) < int(threshold[1]))
    if child and applies:
        card.put("Ngoại lệ chở trẻ em · giữ đúng phạm vi của điều khoản", child, context=True)
    elif child and not age_m:
        card.ask.append("Trẻ được chở bao nhiêu tuổi? Cần đối chiếu đúng ngưỡng tuổi trong ngoại lệ.")
    elif child and age_m and threshold:
        card.put("Đối chiếu ngưỡng tuổi · không khớp ngoại lệ trẻ em trong căn cứ này", child, context=True)
        card.missing.append(
            "Tuổi được nêu không dưới " + threshold[1] + " tuổi; chưa có căn cứ áp dụng ngoại lệ khác cho việc chở thêm người"
        )
    elif re.search(r"con|tre|tuoi", q):
        card.missing.append("Ngoại lệ chở trẻ em theo tuổi và số người thực tế; chưa có đủ đoạn quy định trong pool")
    if re.search(r"chieu cao|thung|hang hoa|buoc.*hang", q):
        card.put(
            "Hàng trên mô tô/xe gắn máy · chiều cao tính từ mặt đường",
            card.find(r"xe mo to, xe gan may.*chieu cao xep hang hoa.*02 met"),
        )
    if re.search(r"kham benh", q) and not applies:
        card.missing.append("Đi khám thông thường không tự chứng minh trường hợp cấp cứu; chỉ kết luận trong điều kiện ngoại lệ đã có nguồn")


def training(query, card):
    q = fold(query)
    """Select only source-typed road-practice rows, never total practice as DAT."""
    named = re.search(r"(?:hang|bang)\s+([^?;.]+)", q)
    classes = set(re.findall(r"\b[a-d]\d?e?\b", named[1])) if named else set()
    if classes - {"b", "c1"}:
        card.missing.append(
            "Chương trình cho hạng " + ", ".join(sorted(classes - {"b", "c1"})).upper() + " chưa được đối chiếu trong bảng B/C1 này"
        )
        return
    for need in dat_requirements(query):
        expected = "km" if "km" in need else "giờ" if "Số giờ" in need else None
        matches = [
            u
            for u in card.entries
            if u.get("training_row")
            and expected
            and u["training_row"]["unit"] == expected
            and "tren duong giao thong" in fold(u["training_row"]["indicator"])
        ]
        if matches:
            unit = matches[0]
            card.put(
                ("Quãng đường" if expected == "km" else "Thời gian")
                + " thực hành trên đường · đối chiếu riêng cột B số tự động/B số sàn/C1",
                unit,
            )
        else:
            card.missing.append(need)
    rows = [p for p in card.parts if p.get("typed_table_evidence")]
    if rows:
        article = rows[0]["citation_path"].rsplit(" > Khoản", 1)[0]
        condition = card.find(r"quang\s+duong tap lai xe duoc tinh cho tung hoc vien", within=article)
        card.put("Điều kiện tính quãng đường từng học viên và thời gian trên sân theo nhóm", condition)
    if not classes:
        card.ask.append("Bạn hỏi hạng giấy phép nào? Bảng này chỉ quy định B và C1.")


_SANCTION_QUERY_RE = re.compile(
    r"\bphat\b|\btru\s+(?:\w+\s+){0,2}diem\b|\bxu ly\b|\bche tai\b|\btuoc\b|\bbi sao\b|\bbao nhieu tien\b"
)
_STRONG_SANCTION_RE = re.compile(r"\b(?:phat|xu phat|che tai|tuoc)\b|\btru\s+(?:\w+\s+){0,2}diem\b")
_TRAFFIC_CONTEXT_RE = re.compile(
    r"\b(?:o to|xe con|xe hoi|mo to|xe may|xe gan may|xe tai|lai xe|dieu khien|nguoi lai|"
    r"den do|den tin hieu|toc do|nong do con|ruou bia|nguoc chieu|cao toc|via he|"
    r"giay phep|bang lai|gplx|giao thong|vi pham|168)\b"
)


def _is_excluded_from_sanction(query):
    q = fold(query)
    """Exclude pure traffic rules, TT 38 speed/distance, QCVN signs, TT 35 training, and out-of-scope fee queries."""
    strong = bool(_STRONG_SANCTION_RE.search(q))
    if re.search(r"\b(?:38/2024|tt\s*38|thong tu 38)\b", q):
        return True
    if re.search(r"\b(?:dong dan cu|khoang cach|cach xe|toc do toi da|toc do khai thac|chay toi da)\b", q) and not (
        strong or re.search(r"\b(?:qua toc do|vuot toc do)\b", q)
    ):
        return True
    if re.search(r"\b(?:51/2024|tt\s*51|thong tu 51|qcvn)\b", q) and not strong:
        return True
    if (
        re.search(r"\b(?:bien bao|vach ke duong)\b|\b(?:[a-z]{1,2}\.\d{1,3}[a-z]?|r\.e,\d+[a-z]?|s\.g,\d+[a-z]?)\b", q)
        and not strong
    ):
        return True
    if dat_requirements(query) or learning_format(q) or re.search(
        r"\b(?:35/2024|tt\s*35|thong tu 35|dao tao|sat hach|hoc lai|ho so|bao luu|phu luc|mau so 0[12]|bai thi)\b",
        q,
    ):
        return True
    if re.search(r"\b(?:het han|qua (?:thoi )?han)\b", q) and re.search(r"\b(?:thi|sat hach|ho so)\b", q) and not strong:
        return True
    if re.search(r"\b(?:la gi|khai niem|dinh nghia|phan biet|khac nhau|thu tu uu tien|tuoi toi da|duoc cap)\b", q) and not strong:
        return True
    if (driver_age(q) or ("cao toc" in q and re.search(r"thu phi|thanh toan|tai khoan", q))) and not strong:
        return True
    if re.search(r"\b(?:giay phep|bang lai|gplx)\b", q) and re.search(r"\b(?:phan khoi|cm3|kg|\dcc|thoi han|hieu luc|danh muc)\b", q) and not strong:
        return True
    if re.search(r"cho.*(?:con|tre|nguoi)|cho vo", q) and vehicle(q) == "moto" and not _SANCTION_QUERY_RE.search(q):
        return True
    if re.search(r"\b(?:hoc phi|le phi|gia |mua |ban |thue |sang ten|bao hiem|ho chieu|dang kiem)\b", q) and not strong:
        return True
    return False


def _has_majority_nd168_sanction_hits(hits, entries):
    top_hits = [h for h in hits if h.get("rank") is not None] or list(hits)
    if not top_hits:
        return False
    sanction_rids = {
        u["hit"]["record_id"]
        for u in entries
        if not u["role"].startswith("dependency:")
        and u["path"].startswith("168/2024/NĐ-CP > ")
        and "phat tien tu" in u["lead"]
    }
    count = sum(1 for h in top_hits if h["record_id"] in sanction_rids)
    return count * 2 > len(top_hits)


def is_sanction_intent(query, hits=None, entries=None):
    """Detect natural sanction/consequence queries (for penalties branch and carrier expansion)."""
    q = fold(query)
    if _is_excluded_from_sanction(query):
        return False
    if _SANCTION_QUERY_RE.search(q):
        if _STRONG_SANCTION_RE.search(q) or _TRAFFIC_CONTEXT_RE.search(q):
            return True
        if hits and entries and any(
            not u["role"].startswith("dependency:")
            and u["path"].startswith("168/2024/NĐ-CP > ")
            and "phat tien tu" in u["lead"]
            for u in entries
        ):
            return True
        return False
    if hits is not None and entries is not None:
        return _has_majority_nd168_sanction_hits(hits, entries)
    return False


def _qcvn_sign_match(q, hits, entries):
    if not hits or hits[0].get("record_type") != "qcvn-sign-entry.v1":
        return None
    top_id = hits[0]["record_id"]
    unit = next(
        (u for u in entries if u["hit"]["record_id"] == top_id and not u["role"].startswith("dependency:")),
        None,
    )
    if not unit:
        return None
    codes = re.findall(
        r"\b(?:[a-z]{1,2}\.\d{1,3}[a-z]?|r\.e,\d+[a-z]?|s\.g,\d+[a-z]?|[gh],\d+[a-z]?|vach\s+\d+(?:\.\d+)?[a-z]?)\b",
        q,
    )
    if not codes:
        return None
    matched = [
        code for code in codes
        if re.search(r"(?<![a-z0-9])" + re.escape(code) + r"(?![a-z0-9])", unit["value"])
    ]
    if not matched:
        return None
    return matched[0].upper(), unit


def _extract_asked_sign_codes(q):
    codes = []
    for m in re.finditer(r"(?<![a-z0-9])([a-z]{1,2}\.\d{3})([a-z])(?:/([a-z]))?(?![a-z0-9])", q):
        codes.append(m[1] + m[2])
        if m[3]:
            codes.append(m[1] + m[3])
    for m in re.finditer(r"(?<![a-z0-9])([a-z]{1,2}\.\d{3}|r\.e,\d+[a-z]?|s\.g,\d+[a-z]?)(?![a-z0-9])", q):
        if not any(c.startswith(m[1]) for c in codes):
            codes.append(m[1])
    return list(dict.fromkeys(codes))


def _match_explicit_sign_codes(q, card):
    """Match asked QCVN sign codes by primary sign heading across the whole evidence pool."""
    from legal_match import sign_heading_matches

    codes = _extract_asked_sign_codes(q)
    if not codes:
        return False
    # Only engage direct sign-entry answer when the query actually asks about sign(s).
    found_any = False
    for code in codes:
        unit = next(
            (
                u for u in card.entries
                if u["hit"].get("record_type") == "qcvn-sign-entry.v1"
                and not u["role"].startswith("dependency:")
                and sign_heading_matches("\n".join(x["text"] for x in u["body"]), code)
            ),
            None,
        )
        if unit:
            found_any = True
            card.put(f"Biển báo / báo hiệu {code.upper()}", unit, context=True)
        else:
            card.missing.append(f"Ý nghĩa và điều kiện của biển {code.upper()} chưa được trích từ nguồn tương ứng")
    if found_any:
        if re.search(r"bao nhieu met|khoang cach|dat cach", q) and len(codes) > 1:
            card.missing.append("Cần đối chiếu riêng điều kiện khoảng cách đặt từng biển được hỏi")
        return True
    card.missing.clear()
    return False


def compose_existing(query, hits, read=evidence.read):
    q = fold(query)
    if not hits:
        return result("no_matches", "Chưa tìm thấy bản ghi trong phạm vi đã chọn.")
    card = Card(passages(hits, read))
    explicit_sanction = is_sanction_intent(query)
    if explicit_sanction:
        penalties(q, card)
    elif is_sanction_intent(query, hits=hits, entries=card.entries):
        penalties(q, card)
        if not card.parts and not card.ask:
            card.missing.clear()
    elif _match_explicit_sign_codes(q, card):
        return card.finish()
    elif (sign_match := _qcvn_sign_match(q, hits, card.entries)):
        code, unit = sign_match
        card.put(f"Biển báo / báo hiệu {code}", unit, context=True)
        return result("full", "Đã đối chiếu trực tiếp quy chuẩn biển báo theo mã được hỏi.", card.parts)
    elif "mui ten" in q:
        if "quay dau" in q or "re trai" in q:
            card.put("Mũi tên rẽ trái và ngoại lệ quay đầu", card.find("mui ten cho phep re trai.*quay dau"))
        if "nhuong" in q or "den chinh" in q:
            card.put("Hướng đi và nghĩa vụ nhường đường", card.find("mui ten mau xanh.*do hoac vang.*nhuong duong"))
        if "chu thap" in q or "nhap nhay" in q:
            card.missing.append("Các tín hiệu còn lại và trường hợp đèn tắt")
    elif "den vang" in q or "sang vang" in q:
        card.put("Vị trí so với vạch dừng", card.find("tin hieu den mau vang phai dung lai truoc vach"))
        if "tam thoi" in q:
            card.put("Báo hiệu tạm thời và cố định", card.find("co dinh.*tam thoi.*khac nhau"))
        if "csgt" in q:
            card.missing.append("Thứ tự ưu tiên giữa người điều khiển giao thông và đèn")
    elif "duong nhanh" in q and "nhuong" in q:
        card.put("Nhường đường khi đi từ đường nhánh", card.find("duong nhanh.*phai nhuong duong"))
    elif re.search(r"\b(?:dung xe|do xe)\b", q) and re.search(r"tat may|le duong|via he|khac do xe|khai niem", q):
        card.put("Dừng xe và điều kiện rời xe", card.find("dung xe la trang thai"))
        if "khac do xe" in q or "khai niem" in q:
            card.put("Đỗ xe", card.find("do xe la trang thai"))
        if "doi dien" in q:
            card.put("Đỗ đối diện trên đường hẹp", card.find("cach xe o to dang do nguoc chieu", lead="khong duoc"), context=True)
        if "via he" in q or "le duong" in q:
            card.put("Vị trí bánh xe", card.find("banh xe gan nhat"))
        if "nga tu" in q:
            card.put("Phạm vi giao nhau", card.find("noi duong giao nhau va trong pham vi", lead="khong duoc"), context=True)
        if "vi tri" in q:
            card.missing.append("Danh sách đầy đủ vị trí cấm")
    elif re.search(r"cho.*(?:con|tre|nguoi)|cho vo", q) and vehicle(q) == "moto":
        passenger(q, card)
    elif driver_age(q):
        age(q, card)
    elif dat_requirements(query):
        training(query, card)
    elif re.search(r"het han|qua (?:thoi )?han", q) and re.search("thi|sat hach|ho so", q):
        retest(q, card)
    elif re.search(r"giay phep|bang lai|gplx", q) and re.search(r"phan khoi|cm3|kg|\dcc", q):
        licences(q, card)
    elif "cao toc" in q and ("thu phi" in q or "thanh toan" in q or "tai khoan" in q):
        if "tai khoan" in q:
            card.put("Tài khoản giao thông", card.find("tai khoan giao thong la tai khoan"))
        card.put("Hình thức thanh toán", card.find("thanh toan tien su dung duong bo tren duong cao toc phai"))
        if "tam" in q:
            for phrase in ["cong trinh bi hu hong", "khi xay ra su co chay", "khi co yeu cau phuc vu quoc phong"]:
                card.put("Tạm dừng khai thác", card.find(phrase, lead="tam dung khai thac"), context=True)
        if "nghiem cam" in q:
            card.missing.append("Hành vi bị nghiêm cấm đối với hạ tầng")
    elif "dong dan cu" in q and "ngoai khu" not in q and "toc do" in q:
        table = next((u for u in card.entries if "rows" in u and "trong khu vuc dong dan cu" in u["value"]), None)
        card.put("Bảng tốc độ theo loại xe và loại đường", table)
        card.put("Đoạn không bố trí biển báo", card.find("khong bo tri bien bao toc do"))
        if not re.search(r"o to con|xe co gioi", q):
            card.ask.append("Bạn điều khiển loại xe nào để đối chiếu các ngoại lệ của bảng?")
    elif "khoang cach" in q or "cach xe" in q:
        facts = query_facts(query, 2)
        if facts["weather"] == "adverse":
            card.put("Điều kiện bất lợi", card.find("trong dieu kien troi mua.*khoang cach"))
            card.missing.append("Đối chiếu mức cơ sở theo điều kiện của bảng")
        elif facts["speed"] is not None:
            table = next(
                (
                    u
                    for u in card.entries
                    if any(interval_match(text(c), facts["speed"]) for row in u.get("rows", []) for c in row)
                ),
                None,
            )
            card.put("Khoảng cách theo điều kiện của bảng", table)
            if not facts["weather"]:
                card.ask.append("Mặt đường, địa hình và tầm nhìn cụ thể như thế nào?")
    return card.finish() or result(
        "related",
        "Tra cứu ngữ nghĩa tổng quát — đối chiếu trực tiếp các điều khoản khớp nhất bên dưới và bấm Đọc căn cứ để xem nguyên văn.",
    )


def compose(query, hits, read=evidence.read):
    from coverage_parts import specific
    focused = specific(query, hits, read)
    if focused:
        return focused
    original = compose_existing(query, hits, read)
    from coverage_parts import supported
    if original["status"] == "full" and supported(query, original):
        return original
    from facets import additional

    candidate = additional(query, hits, read)
    if candidate:
        if original["status"] == "clarify":
            if len(candidate["excerpts"]) > len(original["excerpts"]):
                return candidate
            return original
        if candidate["status"] == "full" or len(candidate["excerpts"]) > len(original["excerpts"]):
            return candidate
    return original


def expand(query, hits, trace, mapping, carriers, law=None, record_type=None):
    """Secondary evidence pool, never relabel an extra passage as a top-K hit."""
    ids = {h["record_id"] for h in hits}
    extra = []

    def include(rid, channel):
        m = mapping[rid]
        if rid not in ids and (not law or law == m["law_id"]) and (not record_type or record_type == m["record_type"]):
            ids.add(rid)
            extra.append(dict(m, rank=None, channel=channel))

    for key in ("dense_top60", "rrf_top60", "dense_top20", "rrf_top20"):
        for row in trace.get(key) or ():
            include(row["record_id"], key)
    if is_sanction_intent(query):
        articles = {h["citation_path"].split(" > Khoản")[0] for h in hits + extra}
        for article in sorted(articles):
            for rid in carriers.get(article, []):
                include(rid, "same_article_reference")
    return extra


def _is_tt38_speed_query(query):
    """Detect TT 38 speed/distance queries (including speed and distance) needing excerpt preservation under expanded pool."""
    q = fold(query)
    return ("toc do" in q or "khoang cach" in q or "dong dan cu" in q) and (
        "bien" in q or "dong dan cu" in q or "duong doi" in q or "khong" in q
    )


def _complete(query, hits, extra, read=evidence.read):
    base = compose(query, hits, read)
    from coverage_parts import choose, supported
    if not extra or (base["status"] == "full" and supported(query,base)):
        return base
    # Safeguard for TT 38 speed queries (speed and distance): even when base status is 'clarify',
    # allow secondary expansion from Top-60 trace if excerpts were pushed below cut-off.
    if base["status"] == "clarify" and "requirements" not in base and not (base.get("missing") or _is_tt38_speed_query(query)):
        return base
    candidate = compose(query, hits + extra, read)
    preferred = choose(query, base, candidate)
    if preferred is not None:
        return preferred
    old = {x["citation_path"] for x in base["excerpts"]}
    new = {x["citation_path"] for x in candidate["excerpts"]}
    if old <= new and len(candidate["excerpts"]) > len(base["excerpts"]):
        if base["status"] == "clarify" and candidate["status"] != "clarify":
            return {**candidate, "status": "clarify", "message": base["message"]}
        return candidate
    return base


def complete(query, hits, extra, read=evidence.read):
    answer = _complete(query, hits, extra, read)
    from answer_checks import check

    answer = check(query, answer)
    fragments = split_facets(query)
    if "requirements" not in answer and answer["status"] in {"partial", "related"} and 1 < len(fragments) <= 3:
        signatures = {(p["citation_path"], p["excerpt"]) for p in answer["excerpts"]}
        for fragment in fragments:
            if len(fragment.split()) < 6:
                continue
            if re.search(r"\b(?:do|nay|tren)\b", fold(fragment)):
                continue
            part = check(fragment, compose(fragment, hits + extra, read))
            for excerpt in part["excerpts"]:
                sig = (excerpt["citation_path"], excerpt["excerpt"])
                if sig not in signatures:
                    signatures.add(sig)
                    answer["excerpts"].append(excerpt)
        if answer["excerpts"]:
            answer["status"] = "partial"
            answer["message"] = "Các phần có căn cứ được trình bày dưới đây."
    return answer
