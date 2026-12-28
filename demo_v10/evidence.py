"""Bind each extract to an actual consumer proof, retaining ordered lines and parent leads."""
from collections import defaultdict
from functools import lru_cache
import re
import demo


@lru_cache(maxsize=2048)
def read(rid):
    detail, proofs = demo.material(rid)
    mapping = demo.active.mapping[rid]
    paths = {
        r["unit_id"]: r["unit"].get("citation_path")
        for r in detail["required_read"]["unit_reads"]
    }
    grouped = defaultdict(list)
    for i, item in enumerate(proofs):
        origin = item[0]
        role = origin.get("use", "")
        if not (
            role in {"target", "table_cell", "table_owner", "table_note"}
            or role.startswith("context:")
            or (role.startswith("dependency:") and role.endswith(":text_original"))
        ):
            continue
        try:
            text, _ = demo.checked_proof(item)
        except (KeyError, OSError, ValueError):
            continue
        link = demo.link_for(rid, mapping["law_id"], item, i)
        key = role
        if role == "table_cell" and origin.get("locator", {}).get("cell_id"):
            key += ":" + origin["locator"]["cell_id"]
        grouped[key].append({
            **link,
            "quote_sha256": origin.get("quote_sha256", ""),
            "raw_sha256": origin.get("raw_sha256", ""),
            "text": text,
        })
    units = []
    citation = mapping["citation_path"]
    contexts = [l for key in sorted(grouped) if key.startswith("context:") for l in grouped[key]]
    for key, links in grouped.items():
        if key.startswith("dependency:"):
            path = paths.get(key.split(":")[1])
            if not path:
                continue
        elif key == "target":
            path = citation
        else:
            continue
        pieces = []
        for link in links:
            if not pieces or re.match(r"^\d+(?:\.\d+){2,}\.\s", link["text"]):
                pieces.append([])
            pieces[-1].append(link)
        for part in pieces:
            units.append(dict(path=path, role=key, body=part, context=contexts if key == "target" else []))
    rec = detail["record"]
    native = rec.get("policy_version") == "tt35-p2-domain-table-cell-proof.v1"
    if "table_owner" in grouped or (native and "table_note" in grouped):
        cells = sorted(detail["record"]["cells"], key=lambda c: (c["row"], c["column"]))
        rows = defaultdict(list)
        for cell in cells:
            key = "table_cell:" + cell["cell_id"]
            links = grouped.get(key)
            normalize = lambda s: re.sub(r"\s+", "", s)
            if not links or normalize(cell.get("text", "")) != normalize("".join(x["text"] for x in links)):
                break
            rows[cell["row"]].append(links)
        else:
            if not rows:
                return units
            if native:
                width = len(rows[0])
                if not width or any(len(v)!=width for v in rows.values()):
                    return units
            unit = dict(path=citation, role="table_owner", body=grouped["table_owner"] or grouped["table_note"], context=[], rows=list(rows.values()))
            if detail["record"].get("policy") == "tt35-training-table-row.v1":
                rec = detail["record"]
                selected = {x["row"] for x in rec["rows"]}
                data = {c["column"]: c["normalized_text"] for c in rec["cells"] if c["row"] in selected}
                unit["training_row"] = dict(
                    policy=rec["policy"],
                    indicator=data.get(1) or data.get(0),
                    unit=data[2],
                    columns=rec["column_paths"],
                    logical_table_id=rec["logical_table_id"],
                )
            units.append(unit)
    return units
