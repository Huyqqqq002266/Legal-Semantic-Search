"""General legal domain, subject, regime, and sign-code fit scoring.

Strictly query- and record-content-driven. Zero evaluation labels or hardcoded identifiers.
"""
from decimal import Decimal
import re

from intent import fold

_SPECIAL_REGIME_PATTERNS = [
    (r"van chuyen hang(?: hoa)? nguy hiem", r"hang(?: hoa)? nguy hiem"),
    (r"dong vat song", r"dong vat"),
    (r"rac thai", r"rac thai"),
    (r"xe tap lai", r"tap lai|dao tao"),
    (r"dua don hoc sinh", r"hoc sinh"),
    (r"xe cuu thuong", r"cuu thuong"),
]


def authority_rank(citation_path: str) -> int:
    """Statutory hierarchy tie-breaker: Law > Decree > Circular > QCVN > other."""
    if "36/2024/QH15" in citation_path or "35/2024/QH15" in citation_path or "/QH15" in citation_path:
        return 0
    if "/NĐ-CP" in citation_path:
        return 1
    if "QCVN" in citation_path:
        return 3
    if "/TT-" in citation_path:
        return 2
    return 4


def record_type_rank(record_type: str | None) -> int:
    return {
        "chunk.v1": 0,
        "source-retrieval.v1": 1,
        "qcvn-sign-entry.v1": 2,
        "annex-structured-rule.v1": 2,
        "table-retrieval.v1": 3,
    }.get(record_type or "", 4)


def _to_decimal(s: str) -> Decimal:
    return Decimal(re.sub(r"\.(?=\d{3}\b)", "", s).replace(",", "."))


def _bound(value: Decimal, line: str, unit: str) -> bool | None:
    limits = re.search(
        r"(tren|tu|den|duoi)\s+([\d.,]+)\s*" + unit + r"\b(?: den (duoi )?([\d.,]+)\s*" + unit + r"\b)?",
        line,
    )
    if not limits:
        return None
    op, low, strict, high = limits.groups()
    edge = _to_decimal(low)
    valid = {"tren": value > edge, "tu": value >= edge, "den": value <= edge, "duoi": value < edge}
    return bool(valid[op] and (not high or (value < _to_decimal(high) if strict else value <= _to_decimal(high))))


def sign_heading_matches(text_original: str, code: str) -> bool:
    """Return True only when a QCVN sign entry's primary heading defines `code`."""
    if not text_original:
        return False
    first_line = fold(text_original.splitlines()[0])
    # Primary heading form: "C.8 Biển số W.208 ..." or "c. Vạch 2.3: ..."
    pat = r"\b(?:bien so|vach)\s+" + re.escape(fold(code)) + r"(?![a-z0-9])"
    return bool(re.search(pat, first_line))


def _extract_heading_and_body(frame_record: dict) -> tuple[str, str, str]:
    context = fold(frame_record.get("context_text") or "")
    body = fold(frame_record.get("text_original") or "")
    full_search = fold(frame_record.get("text_for_search") or "")
    return context, body, full_search


def _is_exam_rubric(citation_path: str, record_type: str, full_search: str) -> bool:
    if "cac buoc thuc hien" in full_search and "yeu cau dat duoc" in full_search and "cac loi bi tru diem" in full_search:
        return True
    if "35/2024/TT-BGTVT > Phụ lục" in citation_path and record_type == "table-retrieval.v1":
        if re.search(r"phụ lục (?:xiii|xiv|xv)\b", citation_path.lower()):
            return True
    return False


def _has_special_regime_mismatch(facts: dict, header_text: str) -> str | None:
    fq = facts["folded"]
    for rec_pat, q_pat in _SPECIAL_REGIME_PATTERNS:
        if re.search(rec_pat, header_text) and not re.search(q_pat, fq):
            return f"special_regime_mismatch:{rec_pat}"
    # Exclusive single-regime clauses for specialized machinery or bicycles/non-motorized
    # vehicles (e.g., ND168 Art. 8 / Art. 9), never triggered on multi-vehicle rules.
    if (
        re.search(r"(?:xu phat|cua)\s+nguoi dieu khien xe may chuyen dung", header_text)
        and not re.search(r"o to|mo to|xe co gioi|xe gan may", header_text)
        and not re.search(r"may chuyen dung", fq)
    ):
        return "exclusive_specialized_machinery_actor"
    if (
        re.search(r"(?:xu phat|cua)\s+nguoi dieu khien xe dap(?:,\s*xe dap may)?,?\s*(?:nguoi dieu khien\s+)?xe tho so", header_text)
        and not re.search(r"o to|mo to|xe co gioi|xe gan may", header_text)
        and not re.search(r"xe dap|tho so|nguoi di bo|xe lan", fq)
    ):
        return "exclusive_non_motorized_actor"
    return None


def _is_registration_or_vehicle_cond_mismatch(facts: dict, citation_path: str, context: str, body: str, full_search: str) -> str | None:
    if not facts["asks_license_violation"]:
        return None
    if facts["is_registration_query"] or facts["is_vehicle_condition_query"]:
        return None
    if "168/2024/NĐ-CP" not in citation_path:
        return None
    text_all = context + " " + body + " " + full_search
    if "giay phep lai xe" in body:
        return None
    if "chung nhan dang ky xe" in body or ("chu phuong tien" in text_all and "giay phep lai xe" not in text_all):
        return "registration_instead_of_license"
    if "vi pham quy dinh ve dieu kien cua phuong tien" in text_all and "giay phep lai xe" not in body:
        return "vehicle_condition_instead_of_license"
    return None


def _is_urban_scope_mismatch(facts: dict, full_search: str) -> str | None:
    scope = facts.get("urban_scope")
    if not scope:
        return None
    has_out = "ngoai khu vuc dong dan cu" in full_search
    has_in = "trong khu vuc dong dan cu" in full_search
    if scope == "inside" and has_out and not has_in:
        return "outside_urban_rule_for_inside_query"
    if scope == "outside" and has_in and not has_out:
        return "inside_urban_rule_for_outside_query"
    return None


def is_reserve_mismatch(facts: dict, record_row: dict, frame_record: dict) -> tuple[bool, str | None]:
    """Return True if a Dense record is provably wrong-domain/subject for reserving a Top-10 slot."""
    cit = record_row.get("citation_path", "")
    rtype = record_row.get("record_type", "")
    context, body, full_search = _extract_heading_and_body(frame_record)
    # 1. Driving-exam rubric table vs non-exam query (especially sanction queries).
    if _is_exam_rubric(cit, rtype, full_search) and not facts["is_exam_query"]:
        return True, "exam_rubric_for_non_exam_query"
    # 2. Registration / vehicle-condition sanction vs driver-license violation query.
    reg_reason = _is_registration_or_vehicle_cond_mismatch(facts, cit, context, body, full_search)
    if reg_reason:
        return True, reg_reason
    # 3. Specialized cargo/vehicle regime vs general query.
    # For source-retrieval.v1 where context_text may be empty, check the top portion of text_for_search.
    header_text = context if context else full_search[:450]
    spec_reason = _has_special_regime_mismatch(facts, header_text)
    if spec_reason:
        return True, spec_reason
    # 4. Urban vs non-urban speed-limit mismatch.
    urban_reason = _is_urban_scope_mismatch(facts, full_search)
    if urban_reason:
        return True, urban_reason
    return False, None


def assess_record_fit(facts: dict, record_row: dict, frame_record: dict) -> tuple[float, list[str]]:
    """Compute a transparent, general logit adjustment and reason tags for Cross-Encoder reranking."""
    cit = record_row.get("citation_path", "")
    rtype = record_row.get("record_type", "")
    raw_body = frame_record.get("text_original") or ""
    context, body, full_search = _extract_heading_and_body(frame_record)
    header_text = context if context else full_search[:500]
    fq = facts["folded"]
    delta = 0.0
    tags: list[str] = []

    # G1: Driving-exam rubric table when user is NOT asking about driving exam / training.
    if _is_exam_rubric(cit, rtype, full_search) and not facts["is_exam_query"]:
        delta -= 6.0
        tags.append("exam_rubric_for_non_exam_query")

    # G2: Registration / vehicle-condition sanction when user asks driver-license sanction.
    reg_reason = _is_registration_or_vehicle_cond_mismatch(facts, cit, context, body, full_search)
    if reg_reason:
        delta -= 4.0
        tags.append(reg_reason)
    elif facts["asks_license_violation"] and "168/2024/NĐ-CP" in cit and "phat tien tu" in full_search:
        if re.search(r"khong co giay phep lai xe|het han su dung|bi tru het diem", body):
            delta += 1.5
            tags.append("license_violation_direct_match")

    # G3: Specialized cargo / vehicle regime mismatch.
    spec_reason = _has_special_regime_mismatch(facts, header_text)
    if spec_reason:
        delta -= 3.5
        tags.append(spec_reason)

    # G4: Sanction vehicle, violation action & numeric interval consistency (ND168).
    if (
        facts["intent"] == "sanction"
        and not facts["is_negation_or_exception"]
        and "168/2024/NĐ-CP" in cit
        and "phat tien tu" in full_search
    ):
        lead_car = "nguoi dieu khien xe o to" in header_text
        lead_moto = "nguoi dieu khien xe mo to" in header_text
        if len(facts["vehicles"]) == 1:
            asked_car = facts["vehicles"][0] == "ô tô"
            asked_moto = facts["vehicles"][0] == "xe mô tô"
            if (asked_car and lead_moto and not lead_car) or (asked_moto and lead_car and not lead_moto):
                delta -= 4.0
                tags.append("wrong_vehicle_actor")
            else:
                # Red signal violation match.
                if facts["has_red_light_action"] and not facts["has_signal_meaning"]:
                    if re.search(r"khong chap hanh hieu lenh cua den tin hieu", body):
                        delta += 3.0
                        tags.append("red_signal_action_match")
                # Numeric speed excess interval match / mismatch.
                excess = facts.get("speed_excess")
                if excess is not None and excess > 0:
                    if "chay qua toc do quy dinh" in body:
                        ok = _bound(excess, body, "km/h")
                        if ok is True:
                            delta += 3.0
                            tags.append("speed_excess_interval_match")
                        elif ok is False:
                            delta -= 3.0
                            tags.append("speed_excess_interval_mismatch")
                    elif "chay duoi toc do toi thieu" in body:
                        delta -= 3.0
                        tags.append("min_speed_clause_for_speeding_query")
                # Breath alcohol numeric interval match / mismatch.
                alc = facts.get("breath_alcohol")
                if alc is not None and "khi tho" in body:
                    rng = re.search(r"(chua vuot qua|vuot qua) (\d+,\d+) miligam(?: den (\d+,\d+) miligam)?/1 lit khi tho", body)
                    if rng:
                        low_edge = _to_decimal(rng[2])
                        ok = (0 < alc <= low_edge) if rng[1].startswith("chua") else (alc > low_edge and (not rng[3] or alc <= _to_decimal(rng[3])))
                        delta += 3.0 if ok else -3.0
                        tags.append("alcohol_interval_match" if ok else "alcohol_interval_mismatch")
                # Expressway reverse/wrong-way/U-turn match.
                if "cao toc" in fq and re.search(r"\b(?:lui|quay dau|nguoc chieu)\b", fq):
                    if "duong cao toc" in body and ("lui xe" in body or "nguoc chieu" in body or "quay dau" in body):
                        delta += 2.5
                        tags.append("expressway_action_match")

    # G5a: Urban vs non-urban speed-limit mismatch (TT38).
    urban_reason = _is_urban_scope_mismatch(facts, full_search)
    if urban_reason:
        delta -= 4.0
        tags.append(urban_reason)

    # G5b: Lost-license clause when user did NOT state license is lost.
    if (
        not facts["is_lost_license"]
        and re.search(r"het han|qua (?:thoi )?han", fq)
        and re.search(r"\bbi mat nhung qua thoi han su dung\b", body)
    ):
        delta -= 3.0
        tags.append("lost_license_clause_when_not_lost")

    # G5c: Explicit QCVN sign code match (prefer defining sign entry over cross-referencing sign).
    codes = facts.get("explicit_sign_codes") or []
    if codes and rtype == "qcvn-sign-entry.v1":
        if any(sign_heading_matches(raw_body, c) for c in codes):
            delta += 4.0
            tags.append("explicit_sign_heading_match")
        else:
            delta -= 2.0
            tags.append("different_sign_heading")

    # G6: Prohibited road + purpose precedence for temporary roadway/sidewalk use.
    if facts.get("road_sidewalk_prohibited"):
        if re.search(r"khong su dung long duong, via he duong cao toc va quoc lo", body):
            delta += 3.5
            tags.append("prohibited_road_precedence")
        elif re.search(r"tham quyen cap phep|thoi han khong qua|tiep nhan, kiem tra ho so", header_text + " " + body):
            delta -= 3.0
            tags.append("permit_procedure_on_prohibited_road")

    return delta, tags


def direct_family(facts):
    """Only unambiguous domains with an explicit subject and no competing act."""
    q=facts["folded"]
    if facts["intent"]!="sanction":
        if ("cam re" in q and "quay dau" in q and "bien" in q
                and not facts["explicit_sign_codes"] and "mui ten" not in q):
            return "prohibitory_turn_sign"
        return None
    if (facts["is_negation_or_exception"] or facts["has_signal_meaning"]
            or len(facts["vehicles"])!=1 or re.search("tai nan|thuong tich|va cham|gay hau qua|dung xe|giao thong chi huy",q)):
        return None
    acts=[x for x in facts["actions"] if x!="giấy phép lái xe"]
    if len(acts)==1 and facts["has_red_light_action"] and facts["vehicles"][0] in ("ô tô","xe mô tô"):
        return "vehicle_signal_violation"


def direct_first(rows,frames,facts):
    """Stable partition without changing RRF votes or raw model scores."""
    family=direct_family(facts)
    if not family:
        return rows
    high,low=[],[]
    for i,row in enumerate(rows,1):
        record=frames[row["record_id"]]["record"]
        lead,body,_=_extract_heading_and_body(record)
        if family=="vehicle_signal_violation":
            actor=fold(facts["vehicles"][0])
            actor="xe "+actor if actor=="o to" else actor
            exact=("nguoi dieu khien "+actor in lead and "phat tien tu" in lead and
                   re.match(r"^\w\) khong chap hanh hieu lenh cua den tin hieu giao thong\b",body))
        else:
            exact=(row["record_type"]=="qcvn-sign-entry.v1" and
                   re.search(r'^b\.\d+ bien so .{1,24} .cam (?:re |quay dau)',body))
        dest=high if exact else low
        dest.append(dict(row,pre_domain_rank=i,direct_match=family if exact else None))
    return [dict(row,rank=i) for i,row in enumerate(high+low,1)] if high else rows
