"""Source-complete interval overviews, never a lookup by query/answer IDs."""
import json
import re
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SETS = json.loads((HERE / "source_read_sets.json").read_text("utf8"))


def verified_fields(descriptor, entries):
    result = []
    for field in descriptor:
        unit = next(
            (
                u
                for u in entries
                if u["path"] == field["path"]
                and sha256("\n".join(x["text"] for x in u["body"]).encode()).hexdigest() == field["sha256"]
            ),
            None,
        )
        if not unit:
            return None
        result.append(unit)
    return result


def tier(unit):
    from compose import text
    from answers import fold

    value = fold(text(unit["body"])).rstrip(";.")
    prefix = re.search(r"chay qua toc do quy dinh (tu|tren) (\d+) km/h(?: den (duoi )?(\d+) km/h)?$", value)
    if not prefix:
        return None
    low = Decimal(prefix[2])
    high = Decimal(prefix[4]) if prefix[4] else Decimal("Infinity")
    return low, high, prefix[1] == "tu", not bool(prefix[3]), unit


def overview(query, card, eligible):
    from compose import refers
    from answers import fold

    q = fold(query)
    if "toc do" not in q or not re.search(r"khung|cac muc|cac.*toc do", q):
        return False
    articles = {u["path"].split(" > Khoản")[0] for u in eligible if tier(u)}
    if len(articles) != 1:
        return False
    article = next(iter(articles))
    expected = SETS["speed_families"].get(article)
    closure = SETS["deduction_lists"].get(article)
    if not expected or not closure or not closure["complete_native_fields"]:
        return False
    units = verified_fields(expected, eligible)
    points = verified_fields(closure["fields"], card.entries)
    if not units or not points:
        return False
    intervals = [tier(u) for u in units]
    if any(i is None for i in intervals):
        return False
    intervals.sort(key=lambda i: i[0])
    if intervals[-1][1] != Decimal("Infinity"):
        return False
    if any(a[1] != b[0] or a[3] == b[2] for a, b in zip(intervals, intervals[1:])):
        return False
    card.parts = []
    card.missing = []
    for low, high, li, ui, u in intervals:
        card.put("Khung phạt theo dải vượt tốc độ · giữ nguyên biên và chủ thể", u, context=True)
        matches = [p for p in points if refers(u, p)]
        if len(matches) > 1:
            card.missing.append("Dẫn chiếu trừ điểm chưa duy nhất")
            continue
        if matches:
            card.put("Trừ điểm · dẫn chiếu đúng hành vi", matches[0])
        else:
            for p in points:
                if all(x["citation_path"] != p["path"] for x in card.parts):
                    card.put("Đối chiếu toàn bộ danh sách trừ điểm cùng Điều · dải này không được dẫn chiếu trong danh sách", p)
    return True
