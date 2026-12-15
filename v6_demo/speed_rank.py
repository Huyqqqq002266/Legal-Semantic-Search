"""Conservative post-RRF ordering from the v6 consumer's sourced distance rows."""

from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata


POLICY = "distance-speed-after-rrf.v1"
NUMBER = r"[0-9]+(?:[.,][0-9]+)?"
SPEED = re.compile(rf"(?<![\w.,])({NUMBER})\s*km\s*/\s*h\b")
DISTANCE = re.compile(r"\bkhoảng cách\b|\bcách xe (?:(?:phía |liền )?trước)\b")
AMBIGUOUS = re.compile(
    r"\b(?:so với|so sánh|khác (?:lúc|khi|nhau)|lúc chạy|giữa(?! hai xe\b)|xấp xỉ|tầm)\b"
    rf"|\b(?:từ|trên|dưới|hơn|khoảng|tầm|cỡ|ít nhất|tối đa|tối thiểu)\s+{NUMBER}"
    rf"|\b{NUMBER}\s*(?:-|–|—|/|,\s+|và|hay|hoặc|đến|tới)\s*{NUMBER}"
)
ADVERSE = re.compile(
    r"\b(?:mưa|sương mù|trơn trượt|quanh co|đèo dốc|tầm nhìn hạn chế|điều kiện bất lợi)\b"
)
NEGATED = re.compile(
    r"\bkhông\s+(?:có\s+|bị\s+)?(?:mưa|sương mù|trơn trượt|quanh co|đèo dốc"
    r"|(?:bị\s+)?hạn chế tầm nhìn|điều kiện bất lợi)\b"
)
HEADERS = ("tốc độ lưu hành (v km/h)", "khoảng cách an toàn (m)")
NON_POINT = re.compile(rf"(?:[<>≤≥≈≠+\-−]=?|!=)\s*{NUMBER}\s*km\s*/\s*h\b"
                       rf"|\bkhông\s+(?:phải|chạy|đi|ở|đạt)\b[^?.;]{{0,35}}?{NUMBER}\s*km\s*/\s*h\b"
                       rf"|{NUMBER}\s*(?:m\s*/\s*s|mph|kph)\b")


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def decimal(text):
    return Decimal(text.replace(",", "."))


@dataclass(frozen=True)
class DistanceRow:
    owner: str
    lower: Decimal
    upper: Decimal
    lower_inclusive: bool
    upper_inclusive: bool
    interval: str
    metres: str

    def contains(self, speed):
        return (
            (speed > self.lower or (self.lower_inclusive and speed == self.lower))
            and (speed < self.upper or (self.upper_inclusive and speed == self.upper))
        )


def distance_row(record):
    rows = record.get("rows", [])
    if len(rows) != 1 or not record.get("source_proof"):
        return None
    row = rows[0]
    owner = row["owner_unit_id"]
    if owner != record.get("owner_unit_id") or row["row"] <= 0:
        return None
    cells = {(cell["row"], cell["column"]): cell for cell in record.get("cells", [])
             if cell["table_id"] == row["table_id"] and cell["source_slices"]
             and cell["cell_id"] in row["source_cell_ids"]}
    keys = ((0, 0), (0, 1), (row["row"], 0), (row["row"], 1))
    if not all(key in cells for key in keys):
        return None
    speed_header, distance_header, speed, value = (
        normalized(cells[key]["text"]) for key in keys
    )
    if (speed_header, distance_header) != HEADERS or not re.fullmatch(NUMBER, value):
        return None
    exact = re.fullmatch(rf"v\s*=\s*({NUMBER})", speed)
    if exact:
        bound = decimal(exact[1])
        return DistanceRow(owner, bound, bound, True, True, cells[keys[2]]["text"], value)
    interval = re.fullmatch(rf"({NUMBER})\s*(<=|≤|<)\s*v\s*(<=|≤|<)\s*({NUMBER})", speed)
    if interval:
        lower, upper = decimal(interval[1]), decimal(interval[4])
        if lower < upper:
            return DistanceRow(owner, lower, upper, interval[2] != "<", interval[3] != "<",
                               cells[keys[2]]["text"], value)
    return None


def build_catalog(records):
    """Read only typed records from the sealed consumer, including their proof."""
    rows, source_rules = {}, {}
    for response in records:
        record = response["record"]
        if response["record_type"] == "table-retrieval.v1":
            row = distance_row(record)
            if row:
                rows[response["record_id"]] = row
        elif response["record_type"] == "source-retrieval.v1":
            source = record.get("source_record", {})
            text = normalized(record.get("text_original", ""))
            owner = source.get("explicit_dependency_unit_id")
            if (owner and response.get("source_proofs") and source.get("own_source_locator")
                    and ADVERSE.search(NEGATED.sub("", text)) and DISTANCE.search(text)):
                source_rules[response["record_id"]] = owner
    owners = {row.owner for row in rows.values()}
    return rows, {rid: owner for rid, owner in source_rules.items() if owner in owners}


def exact_speed(query):
    wording = re.sub(r"\btầm nhìn\b", "tầm_nhìn", query)
    speeds = SPEED.findall(query)
    weather_comparison = adverse_weather(query) and (
        NEGATED.search(query) or any(cue in query for cue in (" hoặc ", "khô ráo"))
    )
    if len(speeds) == 1 and not (AMBIGUOUS.search(wording) or NON_POINT.search(query) or weather_comparison):
        return decimal(speeds[0])
    return None


def adverse_weather(query):
    return bool(ADVERSE.search(NEGATED.sub("", query)))


def explain(query, hits, catalog):
    """Show a source-based cross-check alongside the unchanged ranking."""
    query = normalized(query)
    speed = exact_speed(query)
    if speed is None or not DISTANCE.search(query):
        return None
    rows, rules = catalog
    adverse = adverse_weather(query)
    eligible = list(rules) if adverse else [rid for rid, row in rows.items() if row.contains(speed)]
    statuses = {}
    for hit in hits:
        rid = hit["record_id"]
        if rid in rows:
            row = rows[rid]
            statuses[rid] = ("table_conditions_conflict" if adverse else
                             "speed_matches_conditions_unconfirmed" if row.contains(speed) else "speed_outside")
        elif adverse and rid in rules:
            statuses[rid] = "adverse_rule"
    reference = None
    if len(eligible) == 1:
        rid = eligible[0]
        reference = {"record_id": rid, "rank": next((h["rank"] for h in hits if h["record_id"] == rid), None)}
        if not adverse:
            reference.update(interval=rows[rid].interval, metres=rows[rid].metres)
    return {"speed_kmh": str(speed), "adverse": adverse, "reference": reference, "statuses": statuses}


def rerank(query, answer, catalog, top_k):
    """Promote one eligible record from the existing RRF pool, preserving all scores."""
    query = normalized(query)
    decision = {"policy": POLICY, "reason": "not_a_distance_query"}
    if not DISTANCE.search(query):
        return {**answer, "ranking": decision}
    decision["reason"] = "no_unique_speed"
    speed = exact_speed(query)
    if speed is None:
        return {**answer, "ranking": decision}

    adverse = adverse_weather(query)
    rows, source_rules = catalog
    pool = answer["rrf_top_pool"]
    if adverse:
        eligible = set(source_rules)
        decision["reason"] = "no_adverse_rule_in_pool"
    else:
        eligible = {rid for rid, row in rows.items() if row.contains(speed)}
        decision["reason"] = "no_matching_speed_row" if not eligible else "matching_row_not_in_pool"
    decision.update(speed_kmh=str(speed), adverse_conditions=adverse)
    matches = [item for item in pool if item["record_id"] in eligible]
    if len(matches) != 1:
        if matches:
            decision["reason"] = "multiple_supported_matches"
        return {**answer, "ranking": decision}

    selected = matches[0]
    ordered = [selected, *(item for item in pool if item is not selected)]
    decision.update(reason="adverse_condition_rule" if adverse else "matching_speed_row",
                    record_id=selected["record_id"], original_rank=selected["rank"])
    return {**answer, "results": [dict(item, rank=rank)
                                 for rank, item in enumerate(ordered[:top_k], 1)],
            "ranking": decision}
