"""Opt-in evidence matching for ordinary-language traffic questions.

Rules match a semantic cue in both query and source; benchmark IDs/labels
are never loaded. Each promoted excerpt is read from the sealed consumer.
"""
from dataclasses import dataclass
from decimal import Decimal
import re

from . import precision_rank, speed_rank
from .precision_rank import normalize as norm

PENALTY = r"\b(?:bi phat|phat (?:tien|bao nhieu|may tien|khung|canh cao)|muc phat|xu (?:ly|phat))\b"
VEHICLES = {
    "motorcycle": r"\b(?:xe may(?! chuyen dung)|mo to|xe gan may)\b",
    "car": r"\b(?:o\s?to|xe hoi|xe tai)\b",
    "pedestrian": r"^(?:nguoi )?di bo\b",
}
DEFINITIONS = (
    # name, query cue, distinct cue in the original clause
    ("red_light", r"\b(?:vuot den do|vuot den tin hieu)\b", r"khong chap hanh hieu lenh cua den tin hieu giao thong"),
    ("wrong_way", r"\b(?:di|chay|lai)(?: (?:xe may|xe gan may|mo to|xe hoi|o to))? nguoc chieu\b", r"^(?:[a-z]+\)\s*)?(?:dieu khien xe )?di nguoc chieu cua duong mot chieu"),
    ("lane_signal", r"\bchuyen lan\b.*\b(?:bao hieu|xi nhan|xin han|tin hieu)\b", r"chuyen lan duong.{0,200}tin hieu bao truoc"),
    ("school", r"\b(?:cong truong|truong hoc)\b.*\b(?:giam toc|chay cham)\b", r"khu vuc co truong hoc"),
    ("lights_tunnel", r"\bham\b.*\bden\b", r"xe co gioi.{0,140}bat den chieu gan"),
    ("lights_turn", r"\bden pha\b.*\b(?:nga tu|re)\b", r"khi chuyen huong xe tai noi duong giao nhau"),
    ("lights_pedestrian", r"\b(?=.*nguoi di bo)(?=.*den pha)", r"(?:su dung den chieu xa khi gap|khi gap) nguoi di bo qua duong"),
    ("lights_missing", r"\b(?:quen|khong) bat den\b", r"khong su dung den chieu sang"),
    ("lights_hours", r"\b(?=.*(?:gio sang|gio toi|buoi toi|buoi sang))(?=.*bat den)", r"bat den chieu sang phia truoc trong thoi gian"),
    ("horn_warning", r"\b(?=.*bam coi)(?=.*(?:va cham|canh bao))", r"bao hieu cho nguoi tham gia giao thong.{0,65}mat an toan"),
    ("horn_night", r"\b(?=.*bam coi)(?=.*(?:gio dem|nua dem|\d+ gio toi))", r"su dung coi trong thoi gian tu 22 gio"),
    ("driving_side", r"\bben phai hay ben trai\b", r"phai di ben phai theo chieu di"),
    ("slow_side", r"\b(?:di|chay) cham hon\b.*\bben nao\b", r"di chuyen voi toc do thap hon phai di ve ben phai"),
    ("opening_moving", r"\b(?=.*(?:lan banh|dang chay))(?=.*mo cua)", r"chi duoc mo cua xe khi xe da dung, do"),
    ("parking_signal", r"\b(?=.*(?:cho do|vi tri do))(?=.*khong bao hieu)", r"khi ra, vao vi tri dung xe, do xe khong co tin hieu"),
    ("parking_sidewalk", r"\b(?:do|de) (?:xe |o to )?tren via he\b", r"do, de xe o via he trai quy dinh"),
    ("checkpoint", r"\b(?:canh sat giao thong|csgt).{0,35}(?:ra hieu|yeu cau) dung xe\b", r"chap hanh hieu lenh dung phuong tien"),
    ("signal_conflict", r"\b(?=.*den (?:giao thong|tin hieu))(?=.*(?:canh sat giao thong|csgt))(?=.*(?:nghe ai|uu tien|theo ai))", r"hieu lenh cua nguoi dieu khien giao thong.{0,24}tin hieu den giao thong"),
    ("highway_motorcycle", r"\b(?:xe may|mo to|xe gan may)\b.*\b(?:len|vao) (?:duong )?cao toc\b", r"dieu khien xe di vao duong cao toc, tru xe phuc vu"),
    ("helmet", r"\bmu bao hiem\b", r"(?:khong doi|khong cai quai) mu bao hiem"),
    ("phone", r"\b(?:cam|dung|su dung) dien thoai\b", r"(?:cam va su dung|dung tay cam|su dung) dien thoai"),
    ("alcohol", r"\b(?:nong do con|khi tho|uong ruou|uong bia)\b", r"nong do con"),
    ("no_license", r"\b(?:chua|khong) co bang\b", r"khong co giay phep lai xe"),
    ("no_belt", r"\bkhong (?:that|cai) day an toan\b", r"khong (?:that|cai) day (?:dai )?an toan"),
    ("no_plate", r"\bkhong gan bien so\b", r"khong gan bien so"),
)
LIMITS = re.compile(r"(\d+(?:[.,]\d+)?)\s*km\s*/\s*h")
FINE_INTERVAL = re.compile(r"chay qua toc do quy dinh (tu|tren) (\d+) km/h den (duoi )?(\d+) km/h")
LABELS = {"motorcycle": "Xe mô tô, xe gắn máy", "car": "Ô tô", "pedestrian": "Người đi bộ"}


@dataclass(frozen=True)
class Profile:
    family: str
    source_cue: str
    vehicle: str | None
    penalty: bool
    excess: Decimal | None = None


def detect_vehicle(query):
    text = norm(query)
    modes = [key for key, pattern in VEHICLES.items() if re.search(pattern, text)]
    return modes[0] if len(modes) == 1 else None


def classify(query):
    text = norm(query)
    penalty = re.search(PENALTY, text) is not None
    vehicle = detect_vehicle(query)
    # Both the measured speed and the limit must be explicit.
    speeds = list(LIMITS.finditer(text))
    if penalty and len(speeds) == 2:
        speed_role = re.compile(r"\b(?:gioi han|cho phep|toi da|bien|chay|di|lai)\b[^;,.!?\d]{0,36}$")
        roles = []
        for speed in speeds:
            label = speed_role.search(text[:speed.start()])
            roles.append(label[0].split()[0] if label else None)
        actual = [speed for speed, role in zip(speeds, roles) if role in {"chay", "di", "lai"}]
        limits = [speed for speed, role in zip(speeds, roles) if role in {"gioi", "cho", "toi", "bien"}]
        excess = (Decimal(actual[0][1].replace(",", ".")) - Decimal(limits[0][1].replace(",", "."))
                  if len(actual) == len(limits) == 1 else 0)
        if excess > 0:
            return Profile("speed_fine", r"chay qua toc do quy dinh", vehicle, True, excess)
    for label, q, source in DEFINITIONS:
        if re.search(q, text):
            return Profile(label, source, vehicle, penalty)
    return None


def gate(query, profile, vehicle, *, route=None):
    text = norm(query)
    if re.search(r"\b(?:xe may|mo to|xe gan may)\b", text) and re.search(
        r"\bcho\b.{0,35}(?:bao nhieu nguoi|may nguoi|moi lan|qua so nguoi)\b", text
    ):
        return "source_gap", "Bộ v6 chưa có căn cứ trực tiếp về số người xe máy được chở."
    if route and route.family == "scope":
        return "source_gap", precision_rank.SCOPE_MESSAGES[route.variant]
    if route is None and not vehicle and (profile and profile.penalty or re.search(PENALTY, text)):
        return "clarification", "Bạn đi ô tô hay xe máy? Hãy chọn phương tiện để tra đúng trường hợp."
    if profile and profile.penalty and re.search(
        r"\bgay tai nan\b", re.sub(r"\b(?:khong|chua) gay tai nan\b", "", text)
    ):
        return "source_gap", "Ca có tai nạn cần tra căn cứ riêng; bản demo chưa tự chọn mức phạt cho tình tiết này."
    if profile and profile.family == "alcohol":
        return "source_gap", "Bộ v6 đang dùng chưa có đủ nhóm căn cứ về nồng độ cồn để chốt mức phạt."
    return None


def text_of(record):
    return record.get("text_original") or record.get("source_original") or record.get("derived_text") or ""


def contexts_of(detail):
    return " ".join(c.get("text_original") or c.get("text") or c.get("context_text")
                    or c.get("content") or "" for c in detail.get("contexts", []))


def unit_options(detail):
    reads = {u["unit_id"]: u for u in detail.get("required_read", {}).get("unit_reads", [])}
    for row in reads.values():
        u = row["unit"]
        bound_parent = reads.get(u.get("parent_unit_id"), {})
        parent = bound_parent.get("unit", {}) if bound_parent.get("source_proofs") else {}
        if row.get("source_proofs") and u.get("text_original"):
            yield u, parent.get("text_original", "")


def vehicle_for_fine(cite, context):
    # Bound to the sanction article/heading, never a mention in the body.
    if not cite.startswith("168/2024/"):
        return None
    a = re.search(r"> dieu\s+(\d+)\b", norm(cite))
    if a and a[1] in {"6", "7", "10"}:
        return {"6": "car", "7": "motorcycle", "10": "pedestrian"}[a[1]]
    return next((v for v, pattern in VEHICLES.items() if re.search(pattern, norm(context))), None)


def hit_from(row, hit, mode):
    if hit:
        return dict(hit)
    return {k: row[k] for k in ("record_id", "record_type", "law_id", "source_id", "citation_path", "unit_id")} | {
        "score": None, "score_type": "evidence_match_only", "detail_record_id": row["record_id"], "mode": mode
    }


def match_fine_amount(lead):
    return re.search(r"\b(?:phạt tiền từ [\d.,]+ đồng đến [\d.,]+ đồng|phạt cảnh cáo)\b",
                     " ".join(lead.split()), re.I)


def candidates(profile, vehicle, catalogue, law, record_type, base):
    for row, detail in catalogue:
        if (law and row["law_id"] != law) or (record_type and row["record_type"] != record_type):
            continue
        raw = text_of(detail["record"])
        context = contexts_of(detail) or detail["record"].get("context_text") or ""
        own_proof = detail.get("source_proofs") or detail["record"].get("source_proof")
        options = [(raw, row["citation_path"], context, None)] if own_proof else []
        # Surface only points with both their own proof and their bound lead.
        if profile.penalty or profile.family == "highway_motorcycle":
            options.extend((u["text_original"], u.get("citation_path", ""), lead, u["unit_id"])
                           for u, lead in unit_options(detail) if " > Điểm " in u.get("citation_path", ""))
        for quote, cite, lead, unit_id in options:
            if law and not cite.startswith(law + " > "):
                continue
            if not quote or not re.search(profile.source_cue, norm(quote)):
                continue
            if profile.excess is not None:
                m = FINE_INTERVAL.search(norm(quote))
                if not m:
                    continue
                lo, hi = map(Decimal, (m[2], m[4]))
                if not ((lo <= profile.excess if m[1] == "tu" else lo < profile.excess)
                        and (profile.excess < hi if m[3] else profile.excess <= hi)):
                    continue
            amount = None
            if profile.penalty:
                actual_vehicle = vehicle_for_fine(cite, lead)
                # A different actor, or an unknown actor, must not answer a liability question.
                if vehicle is None or actual_vehicle != vehicle:
                    continue
                if "gay tai nan giao thong" in norm(lead + " " + quote) and (
                    "tru truong hop gay tai nan" not in norm(lead + " " + quote)
                ):
                    continue
                amount = match_fine_amount(lead) or match_fine_amount(quote)
                if not amount:
                    continue
            elif profile.family == "highway_motorcycle":
                if vehicle_for_fine(cite, lead) != "motorcycle":
                    continue
            elif cite.startswith("168/2024/"):
                continue
            rank = base.get(row["record_id"], {}).get("rank", 10000)
            yield (unit_id is not None, rank, cite, row, {
                "citation": cite, "quote": quote, "unit_id": unit_id,
                "lead_excerpt": lead if amount and unit_id else None,
                "conditions": lead if profile.family == "school" and "giam toc do" in norm(lead) else None,
                "vehicle": LABELS.get(vehicle), "fine_excerpt": amount[0] if amount else None,
                "evidence_kind": "attached" if unit_id else "direct",
                "basis": "Khớp hành vi và điều kiện trong căn cứ" if profile.penalty else "Khớp tình huống trong căn cứ",
            })


def distance_reference(query, hits, catalog):
    if re.search(r"\b(?:duong kho|kho rao|troi mua|suong mu|tron truot|tam nhin han che)\b", norm(query)):
        return speed_rank.explain(query, hits, catalog)
    return None


def promote(query, profile, vehicle, catalogue, hits, mode, law, top_k, distance, *, route=None):
    base = {h["record_id"]: h for h in hits}
    matches = []
    if route:
        for row, detail in catalogue:
            if law and row["law_id"] != law:
                continue
            evidence = precision_rank.match(route, row, detail)
            if evidence and (not law or evidence["citation"].startswith(law + " > ")
                             or route.family == "arrows"):
                matches.append((evidence["evidence_kind"] == "attached",
                                base.get(row["record_id"], {}).get("rank", 10000),
                                evidence["citation"], row, evidence))
        if not matches:
            return [], None, ("source_gap",
                              "Chưa tìm thấy căn cứ khớp điều kiện của câu hỏi trong dữ liệu và bộ lọc đã chọn.")
    elif profile:
        matches = list(candidates(profile, vehicle, catalogue, law, None, base))
    if not matches and distance and distance["reference"]:
        for row, detail in catalogue:
            if (law and row["law_id"] != law) or row["record_id"] != distance["reference"]["record_id"]:
                continue
            raw = detail["record"]
            ref = distance["reference"]
            quote = raw.get("text_original") if distance["adverse"] else f'{ref["interval"]} → {ref["metres"]} m'
            if quote:
                matches.append((False, base.get(row["record_id"], {}).get("rank", 10000),
                                row["citation_path"], row, {
                    "quote": quote, "citation": row["citation_path"], "evidence_kind": "direct",
                    "basis": "Quy định cho điều kiện bất lợi" if distance["adverse"] else "Hàng bảng khớp tốc độ, còn điều kiện áp dụng",
                    "conditions": raw.get("source_original") if not distance["adverse"] else None,
                }))
    if not matches:
        strict_families = {"red_light", "wrong_way", "helmet", "phone", "no_license",
                           "no_belt", "no_plate", "speed_fine"}
        if profile and profile.penalty and profile.family in strict_families:
            return [], None, ("source_gap", "Chưa tìm thấy căn cứ đủ rõ cho đúng hành vi và loại xe trong bộ dữ liệu.")
        return hits[:top_k], None, None
    _, _, _, row, evidence = min(matches, key=lambda item: item[:3])
    rid = row["record_id"]
    selected = hit_from(row, base.get(rid), mode)
    selected["base_rank"] = base.get(rid, {}).get("rank")
    selected["evidence_match"] = evidence
    rest = [h for h in hits if h["record_id"] != rid]
    ordered = [{**h, "rank": i} for i, h in enumerate([selected, *rest][:top_k], 1)]
    return ordered, evidence, None
