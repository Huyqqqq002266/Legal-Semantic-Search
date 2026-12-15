"""Compare explicit query facts with proof-bound fields after Cross-Encoder ranking."""

import json
import re

from . import speed_rank as speed

POLICY = "source-conditions-after-cross-encoder.v1"
VEHICLES = re.compile(
    r"\b(?:xe chở (?:người|hàng) bốn bánh có gắn động cơ|xe ô tô|ô tô|(?:xe )?mô tô|xe gắn máy)\b"
)
ACTIONS = {
    "horn": (r"\b(?:còi)\b", r"\bsử dụng còi\b"),
    "signal": (r"\b(?:vượt đèn đỏ|đèn tín hiệu giao thông|tín hiệu đèn)\b",
               r"\bkhông chấp hành hiệu lệnh của đèn tín hiệu giao thông\b"),
}
PENALTY = re.compile(r"\b(?:phạt|bị xử lý|bị gì|trừ điểm|chế tài)\b")
SCOPE = re.compile(r"\bngười điều khiển (.+?) vi phạm quy tắc giao thông đường bộ\b")
DRY = ("mặt đường khô ráo", "không có sương mù", "mặt đường không trơn trượt",
       "địa hình bằng phẳng", "đường thẳng", "tầm nhìn bảo đảm")
OTHER_SPEED = re.compile(
    rf"(?:[<>≤≥≈≠+\-−]=?|!=)\s*{speed.NUMBER}\s*km\s*/\s*h\b"
    rf"|\bkhông\s+(?:phải|chạy|đi|ở|đạt|tới)\b[^?;.!]{{0,40}}?{speed.NUMBER}\s*km\s*/\s*h\b"
    rf"|{speed.NUMBER}\s*(?:m\s*/\s*s|mph|kph|kmh|km\s*/\s*giờ)\b"
)
PRIORITY_DUTY = re.compile(r"\bxe ưu tiên đang (?:đi )?làm nhiệm vụ\b")


def vehicle_types(text):
    return {name.removeprefix("xe ") for name in VEHICLES.findall(text)}


def positive_adverse(text):
    return set(speed.ADVERSE.findall(speed.NEGATED.sub("", text)))


def proof_refs(raw):
    """Keep portable IDs and locators from consumer proofs or table cells."""
    if isinstance(raw, str):
        raw = json.loads(raw)
    refs = []
    for item in raw or ():
        item = item.get("original_locator", item)
        loc = item.get("locator")
        if loc and item.get("quote_sha256"):
            ref = {key: item[key] for key in ("span_id", "locator", "quote_sha256", "char_start",
                   "char_end", "extraction_id", "raw_file_ref", "raw_ref") if key in item}
            if ref not in refs:
                refs.append(ref)
    return refs


def assess(query, record):
    """Status describes the checked facts only. 'unknown' can still have a verified partial fit."""
    data = record["record"]
    text = speed.normalized(data.get("text_original", ""))
    kind = record["record_type"]
    if speed.DISTANCE.search(query):
        adverse = positive_adverse(query)
        mixed_weather = bool(adverse and (speed.NEGATED.search(query)
                             or any(phrase in query for phrase in (" hoặc ", " so với ", "khô ráo"))))
        if mixed_weather:
            return None
        if kind == "source-retrieval.v1":
            refs = proof_refs(record.get("source_proofs"))
            source = data.get("source_record", {})
            if (adverse and adverse <= positive_adverse(text) and speed.DISTANCE.search(text)
                    and "lớn hơn" in text and source.get("own_source_locator")
                    and source.get("explicit_dependency_unit_id") and refs):
                return finding("match", "source_adverse_exception", "distance", refs[:6],
                               {"điều kiện bất lợi": sorted(adverse)}, eligible=True)
        if kind == "table-retrieval.v1":
            row = speed.distance_row(data)
            if row is not None:
                return distance_finding(query, data, row, adverse)
        return None
    if kind != "chunk.v1" or not PENALTY.search(query):
        return None
    families = [key for key, (pattern, _) in ACTIONS.items() if re.search(pattern, query)]
    if len(families) != 1 or not re.search(ACTIONS[families[0]][1], text):
        return None
    if re.search(r"\b(?:hay|hoặc|so với|không phải|không dùng|không bấm)\b", query):
        return None
    refs = proof_refs(data.get("source_locator")) or proof_refs(record.get("source_proofs"))
    if not refs:
        return None
    if ("trừ các xe ưu tiên đang đi làm nhiệm vụ" in text and PRIORITY_DUTY.search(query)
            and not re.search(r"\bkhông\b.{0,28}\b(?:ưu tiên|làm nhiệm vụ)\b", query)):
        return finding("conflict", "source_vehicle_exception", "vehicle", refs[:6],
                       {"ngoại lệ": "xe ưu tiên đang đi làm nhiệm vụ"})
    asked = vehicle_types(query)
    if len(asked) != 1 or re.search(r"\b(?:xe tương tự|xe máy\b(?! chuyên dùng))", query):
        return None
    conduct = re.sub(r"^[a-zđ]+\)\s*", "", text).rstrip(".; ")
    for context in record.get("contexts", ()):
        if context.get("field_name") != "title":
            continue
        heading = SCOPE.search(speed.normalized(context["text_original"]))
        heading_refs = proof_refs(context.get("source_locator"))
        if heading is None or not heading_refs:
            continue
        covered = vehicle_types(heading[1])
        facts = {"loại xe được nêu": sorted(asked), "loại xe trong tiêu đề": sorted(covered),
                 "hành vi trong nguồn": conduct}
        if len(covered) and asked.isdisjoint(covered):
            return finding("conflict", "other_vehicle_class", "vehicle", heading_refs + refs[:4], facts)
        if asked <= covered:
            return finding("match", "same_vehicle_and_conduct", "vehicle", heading_refs + refs[:4],
                           facts, eligible=True)
    return None


def distance_finding(query, data, row, adverse):
    cells = {c["cell_id"]: c for c in data["cells"]}
    cell_ids = data["rows"][0]["source_cell_ids"]
    refs = [
        {**ref, "cell_id": cell_id, "source_pdf_sha256": cells[cell_id]["source_pdf_sha256"],
         "extraction_id": cells[cell_id]["extraction_id"]}
        for cell_id in cell_ids if cell_id in cells and cells[cell_id].get("source_pdf_sha256")
        for ref in proof_refs(cells[cell_id]["source_slices"])
    ]
    lead = speed.normalized(data.get("source_original", ""))
    lead_refs = proof_refs(data.get("source_proof"))
    if len({ref["cell_id"] for ref in refs}) < 4 or not lead_refs or not all(phrase in lead for phrase in DRY):
        return None
    provided = speed.SPEED.findall(query)
    wording = re.sub(r"\btầm nhìn\b", "tầm_nhìn", query)
    checked = len(provided) == 1 and not (speed.AMBIGUOUS.search(wording) or OTHER_SPEED.search(query))
    facts = {"điều kiện của bảng": DRY}
    if checked:
        value = speed.decimal(provided[0])
        facts.update(speed_kmh=str(value), lower_kmh=str(row.lower), upper_kmh=str(row.upper),
                     lower_inclusive=row.lower_inclusive, upper_inclusive=row.upper_inclusive)
        if not row.contains(value):
            return finding("conflict", "speed_outside_sourced_interval", "distance", refs, facts)
    if adverse or re.search(r"\bmặt đường (?:ướt|không khô ráo)\b", query):
        return finding("conflict", "table_conditions_conflict", "distance", lead_refs + refs, facts)
    if not checked:
        return finding("unknown", "no_unique_speed_in_kmh", "distance", refs, facts)
    # Explicit absence of rain alone establishes none of the remaining conditions.
    dry_wording = query.replace("không có sương mù", "").replace("mặt đường không trơn trượt", "")
    if all(phrase in query for phrase in DRY) and not re.search(r"\b(?:hoặc|hay|không)\b", dry_wording):
        return finding("match", "speed_and_table_conditions_match", "distance", lead_refs + refs,
                       facts, eligible=True)
    return finding("unknown", "speed_matches_conditions_unconfirmed", "distance", lead_refs + refs,
                   facts, eligible=True)


def finding(status, reason, facet=None, evidence=(), facts=None, *, eligible=False):
    return {"status": status, "reason": reason, "facet": facet, "evidence": list(evidence),
            "facts": facts or {}, "eligible": eligible}


def rerank(query, pool, read, top_k):
    """Promote one sourced alternative. Leave the other ranks and every score stable."""
    query = speed.normalized(query)
    checked = []
    distance_query = speed.DISTANCE.search(query)
    assessable = distance_query or (
        PENALTY.search(query) and any(re.search(pair[0], query) for pair in ACTIONS.values())
    )
    for rank, hit in enumerate(pool, 1):
        condition = None
        if assessable and (hit.get("record_type") in {"table-retrieval.v1", "source-retrieval.v1"}
                           if distance_query else hit.get("record_type") == "chunk.v1"):
            condition = assess(query, read(hit["record_id"]))
        checked.append({**hit, "rank_before_conditions": rank, "condition_check":
                        condition or finding("unknown", "no_supported_condition_comparison")})
    eligible = [hit for hit in checked if hit["condition_check"]["eligible"]]
    first = checked[0] if checked else None
    promote = None
    if len(eligible) == 1 and eligible[0]["condition_check"]["facet"] == "distance":
        promote = eligible[0]
    elif eligible and eligible[0]["condition_check"]["facet"] == "vehicle" and first is not None:
        # Keep a source whose relevance is undetermined. Move a like-for-like alternative
        # when the top-ranked penalty actually covers a different vehicle class.
        if first["condition_check"]["reason"] == "other_vehicle_class":
            conduct = first["condition_check"]["facts"]["hành vi trong nguồn"]
            promote = next((hit for hit in eligible
                            if hit["condition_check"]["facts"]["hành vi trong nguồn"] == conduct), None)
    ordered = [promote, *(hit for hit in checked if hit is not promote)] if promote else checked
    moved = promote if promote is not first else None
    return {
        "results": [dict(hit, rank=rank) for rank, hit in enumerate(ordered[:top_k], 1)],
        "condition_policy": {
            "policy": POLICY,
            "change": {"record_id": moved["record_id"], "from_rank": moved["rank_before_conditions"],
                       "to_rank": 1, "reason": moved["condition_check"]["reason"]} if moved else None,
            "candidate_trace": [{"record_id": hit["record_id"], "rrf_rank": hit.get("rrf_rank"),
                                 "rank_before_conditions": hit["rank_before_conditions"],
                                 "cross_encoder_scored": "reranker_logit" in hit,
                                 "status": hit["condition_check"]["status"],
                                 "reason": hit["condition_check"]["reason"]} for hit in checked],
        },
    }
