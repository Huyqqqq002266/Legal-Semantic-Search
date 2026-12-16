"""Source-bound answer selection, independent of result rank."""
import json
import re

from . import precision_rank, public_rank, speed_rank


def source_choice(query, catalogue, law):
    """A small set of explicit situations with independently bound legal text."""
    q = precision_rank.normalize(query)
    penalty = re.search(public_rank.PENALTY, q)
    if penalty:
        return None
    if re.search(r"\b(?:den vang|den chuyen vang|tin hieu vang)\b", q) and "mui ten" not in q:
        if not re.search(r"\b(?:nhap nhay|qua vach dung|tren vach dung|truoc vach dung)\b", q):
            return None
        spec = ("36/2024/QH15", "Điều 11 > Khoản 4 > Điểm b", "mau vang nhap nhay", None)
    elif re.search(r"\b(?:qua|sang) duong\b", q) and re.search(r"\bkhong co vach\b", q):
        absent = ("khong co den", "khong co cau vuot", "khong co ham")
        missing = None if all(item in q for item in absent) else (
            "Cần xác định còn đèn tín hiệu, cầu vượt hoặc hầm dành cho người đi bộ hay không.")
        spec = ("36/2024/QH15", "Điều 30 > Khoản 1 > Điểm b", "tin hieu bang tay", missing)
    elif re.search(r"\b(?:che khuat|lam sai lech)\b.*\b(?:bien bao|bao hieu)\b", q):
        spec = ("35/2024/QH15", "Điều 7 > Khoản 4", "che khuat bao hieu", None)
    elif re.search(r"\b(?:lan chiem|lan, chiem)\b.*\b(?:hanh lang|ha tang)\b", q):
        spec = ("35/2024/QH15", "Điều 7 > Khoản 3", "pham vi bao ve", None)
    else:
        return None
    source, suffix, cue, missing = spec
    for row, detail in catalogue:
        if row["law_id"] != source or (law and source != law) or not row["citation_path"].endswith(suffix):
            continue
        quote = detail["record"].get("text_original", "")
        if cue in precision_rank.normalize(quote):
            return row, detail, {"citation": row["citation_path"], "quote": quote,
                                 "evidence_kind": "direct", "missing_conditions": missing}
    return None


def _answer(row, detail, evidence, hits):
    unit_id = evidence.get("unit_id")
    if unit_id:
        unit = next((u for u in detail["required_read"]["unit_reads"] if u["unit_id"] == unit_id), None)
        if not unit or unit["unit"]["text_original"] != evidence["quote"]:
            return None
        proofs = list(unit["source_proofs"])
        if evidence.get("lead_excerpt"):
            parent = next((u for u in detail["required_read"]["unit_reads"]
                           if u["unit_id"] == unit["unit"].get("parent_unit_id")), None)
            if not parent or parent["unit"]["text_original"] != evidence["lead_excerpt"] or not parent["source_proofs"]:
                return None
            proofs += parent["source_proofs"]
    elif detail["record_type"] == "table-retrieval.v1":
        record = detail["record"]
        proofs = record.get("source_proof") or []
        if isinstance(proofs, str):
            proofs = json.loads(proofs)
        cell_ids = set(evidence.get("source_cell_ids") or record["rows"][0]["source_cell_ids"])
        cells = [c for c in record["cells"] if c["cell_id"] in cell_ids]
        if not proofs or not cells or {c["cell_id"] for c in cells} != cell_ids or not all(c["source_slices"] for c in cells):
            return None
        proofs = [*proofs, *({**s, "cell_id": c["cell_id"], "raw_sha256": c["source_pdf_sha256"]}
                             for c in cells for s in c["source_slices"])]
    else:
        proofs = [p for p in detail.get("source_proofs", [])
                  if not p.get("original_locator", {}).get("use", "").startswith("dependency:")]
    if not proofs:
        return None
    record_id = row["record_id"]
    rank = next((hit["rank"] for hit in hits if hit["record_id"] == record_id), None)
    return {**evidence, "record_id": record_id, "law_id": row["law_id"],
            "original_rank": rank, "outside_top_k": rank is None,
            "source_proofs": proofs}


def choose(query, hits, mode, profile, vehicle, route, gate, catalogue, law, distance):
    explicit = source_choice(query, catalogue, law)
    if explicit and (not gate or gate[0] == "source_gap"):
        row, detail, evidence = explicit
        if answer := _answer(row, detail, evidence, hits):
            missing = answer.get("missing_conditions")
            return ("related" if missing else "direct"), answer, missing
    if gate:
        return ("clarify" if gate[0] == "clarification" else "not_found"), None, gate[1]
    scoped = public_rank.distance_reference(query, hits, distance) if distance else None
    if distance and not scoped:
        scoped = speed_rank.explain(query, hits, distance)
    if profile or route or scoped:
        order, evidence, failure = public_rank.promote(query, profile, vehicle, catalogue, hits, mode, law,
                                                        len(hits) or 1, scoped, route=route)
        if evidence:
            # Locate the same selected record, including a record outside the retrieval cut.
            record_id = order[0]["record_id"]
            row, detail = next((r, d) for r, d in catalogue if r["record_id"] == record_id)
            if answer := _answer(row, detail, evidence, hits):
                missing = None
                if detail["record_type"] == "table-retrieval.v1" and scoped and not scoped["adverse"]:
                    wording = precision_rank.normalize(query)
                    needed = ["kho rao", "khong co suong mu", "khong tron", "bang phang", "duong thang", "tam nhin bao dam"]
                    conflict = re.search(r"\b(?:khong|chua) (?:co )?(?:kho rao|bang phang|thang|tam nhin bao dam)\b", wording)
                    if conflict or not all(condition in wording for condition in needed):
                        missing = "Cần xác nhận mặt đường khô, không sương mù, không trơn trượt, đường thẳng và bằng phẳng, tầm nhìn bảo đảm."
                if missing:
                    answer["missing_conditions"] = missing
                return ("related" if missing else "direct"), answer, missing
        if failure:
            return "not_found", None, failure[1]
    return ("related", None, "Chưa đối chiếu được một căn cứ áp dụng trực tiếp.") if hits else ("not_found", None, None)
