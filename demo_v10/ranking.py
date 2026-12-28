"""V10 legal-match reranking with Hoang's expanded pool (12+6) and Top-60 traces."""
import re

from answers import fold

PROFILE = "evidence-pool18.v3-top60"
LEGACY_PROFILE = "evidence-pool18.v1-top60"
BONUS = 0.75
CONFLICT = -2.0
MAX_CONTEXT_CHARS = 260
ACTORS = {
    "car": re.compile(r"\b(?:o to|xe con|xe tai)\b"),
    "motorcycle": re.compile(r"\b(?:mo to|xe may(?! chuyen dung)|xe gan may)\b"),
}
ACTIONS = {
    "red-signal": re.compile(r"\b(?:vuot den do|den (?:tin hieu |giao thong )?mau do|(?:khong chap hanh|khong tuan thu).*den tin hieu giao thong)\b"),
    "wrong-way": re.compile(r"\bnguoc chieu\b"),
    "horn": re.compile(r"\b(?:bam|dung|su dung) coi\b"),
    "license-expired": re.compile(r"\b(?:giay phep lai xe|bang lai)(?:\s+\w+){0,5} (?:het han|qua han|qua thoi han)\b"),
}
PENALTY = re.compile(r"\b(?:phat|tru diem|bi xu ly)\b")
SPEED = re.compile(r"(?<![\d.,])([0-9]{1,3}(?:[.,][0-9]+)?)\s*km\s*/\s*h\b")


def unique_match(patterns, text):
    found = [key for key, pattern in patterns.items() if pattern.search(text)]
    return found[0] if len(found) == 1 else None


def query_facts(query, revision=1):
    q = fold(query)
    speeds = {float(value.replace(",", ".")) for value in SPEED.findall(q)}
    speed = (
        next(iter(speeds))
        if len(speeds) == 1
        and ("khoang cach" in q or re.search(r"\bcach xe\b", q))
        and not re.search(r"\b(?:tren|duoi|hon|den|tu)\s+\d+\s*km\s*/\s*h", q)
        else None
    )
    if revision == 1:
        dry = bool(re.search(r"\b(?:duong|mat duong) kho(?: rao)?\b", q))
        wet = bool(re.search(r"\b(?:troi mua|mua lon|suong mu|duong tron|duong uot|mat duong tron)\b", q))
    else:
        adverse = r"(?:troi mua|mua lon|suong mu|(?:mat )?duong tron|(?:mat )?duong uot)"
        dry = bool(re.search(r"\b(?:mat )?duong(?: thang| bang phang| pho)? kho(?: rao)?\b", q))
        known_conditions = re.sub(
            rf"\b(?:(?:co\s+)?(?:khong|chua|chang)(?:\s+co)?|troi khong)\s+{adverse}\b", " ", q
        )
        wet = bool(re.search(rf"\b{adverse}\b", known_conditions))
    result = {
        "actor": unique_match(ACTORS, q) if PENALTY.search(q) else None,
        "action": unique_match(ACTIONS, q),
        "penalty": bool(PENALTY.search(q)),
        "speed": speed,
        "weather": ("dry" if dry else "adverse") if dry != wet else None,
    }
    if revision == 2:
        result["retains_license"] = bool(
            re.search(
                r"\b(?:con giu|van giu|khong (?:bi )?mat) "
                r"(?:(?:ban goc|chiec|tam) )?(?:giay phep lai xe|bang lai)\b",
                q,
            )
            and re.search(r"\b(?:qua han|het han|qua thoi han)\b", q)
        )
    return result


def interval_match(text, speed):
    label = re.sub(r"\s+", "", text).upper().replace("<=", "≤")
    number = r"(\d{1,3}(?:[.,]\d+)?)"
    eq = re.fullmatch("V=" + number, label)
    if eq:
        return speed == float(eq[1].replace(",", "."))
    bounded = re.fullmatch(number + "([<≤])V([<≤])" + number, label)
    if bounded:
        low, high = float(bounded[1].replace(",", ".")), float(bounded[4].replace(",", "."))
        if low >= high:
            return None
        return (
            (speed > low or (speed == low and bounded[2] == "≤"))
            and (speed < high or (speed == high and bounded[3] == "≤"))
        )
    return None


def expanded_pool(scoped):
    """Hoang's tuned pool: retain RRF Top-12 candidates; add up to 6 unseen Dense Top-15, trace Top-60."""
    original = scoped[:12]
    ids = {row["record_id"] for row in original}
    dense = sorted(scoped, key=lambda row: row["dense_rank"])
    added = [row for row in dense[:15] if row["record_id"] not in ids][:6]
    return original + added, original, added, dense[:60]


def checked_parts(record_id, material, verify):
    try:
        detail, items = material(record_id)
    except (KeyError, OSError, ValueError):
        return {}, []
    parts = []
    for ordinal, item in enumerate(items):
        origin, _ = item
        use = origin.get("use", "")
        if use not in {"target", "context:0", "context:1", "table_owner", "table_cell"}:
            continue
        try:
            body, _ = verify(item)
        except (KeyError, OSError, ValueError):
            continue
        if body.strip():
            parts.append({
                "role": use,
                "body": body,
                "locator": origin.get("locator", {}),
                "href": f"/sources/{record_id}/{ordinal}",
                "quote_sha256": origin.get("quote_sha256", ""),
            })
    return detail, parts


def adjustment(facts, detail, parts, revision=1):
    tags = []
    citations = []
    delta = 0.0
    target = [x for x in parts if x["role"] == "target"]
    context = [x for x in parts if x["role"].startswith("context:")]
    target_string = fold(" ".join(x["body"] for x in target))
    context_string = fold(" ".join(x["body"] for x in context))
    subject = unique_match(ACTORS, context_string)
    sanction = "phat tien" in context_string
    if facts["actor"] and facts["action"] and sanction and subject and ACTIONS[facts["action"]].search(target_string):
        tags.append("same_action_and_vehicle" if subject == facts["actor"] else "same_action_wrong_vehicle")
        delta = BONUS if subject == facts["actor"] else CONFLICT
        citations.extend(target + context)
    if facts["speed"] is not None and detail.get("record_type") == "table-retrieval.v1":
        heads = [fold(c.get("text", "")) for c in detail["record"].get("cells", [])]
        if any("khoang cach an toan" in h and "(m)" in h for h in heads):
            evaluated = [(x, interval_match(x["body"], facts["speed"])) for x in parts if x["role"] == "table_cell"]
            numeric = [(x, ok) for x, ok in evaluated if ok is not None]
            owners = [x for x in parts if x["role"] == "table_owner" and "kho rao" in fold(x["body"])]
            if numeric and all(ok == numeric[0][1] for _, ok in numeric):
                supported = numeric[0][1]
                if not supported:
                    tags.append("speed_interval_excludes_value")
                    delta = CONFLICT
                    citations.extend(x for x, _ in numeric)
                elif owners and facts["weather"] == "adverse":
                    tags.append("dry_table_under_adverse_weather")
                    delta = CONFLICT
                    citations.extend([*(x for x, _ in numeric), *owners])
                elif owners and facts["weather"] == "dry":
                    tags.append("speed_interval_and_dry_condition")
                    delta = BONUS
                    citations.extend([*(x for x, _ in numeric), *owners])
    if revision == 2 and facts["speed"] is not None and facts["weather"] == "dry":
        adverse = [
            part
            for part in target
            if re.search(r"\btrong dieu kien troi mua(?:,| co suong mu| mat duong tron)", fold(part["body"]))
        ]
        if adverse:
            tags.append("adverse_rule_for_explicit_dry_conditions")
            delta = CONFLICT
            citations.extend(adverse)
    if revision == 2 and facts.get("retains_license"):
        loss = [part for part in target if re.search(r"\bbi mat nhung qua thoi han su dung\b", fold(part["body"]))]
        if loss:
            tags.append("lost_license_rule_when_license_retained")
            delta = CONFLICT
            citations.extend(loss)
    return delta, tags, [{k: x[k] for k in ("role", "href", "locator", "quote_sha256")} for x in citations]


def context_input(text, parts, tokenizer, query):
    additions = []
    for part in parts:
        quote = " ".join(part["body"].split())
        if (
            part["role"] not in {"context:0", "context:1", "table_owner"}
            or len(quote) > MAX_CONTEXT_CHARS
            or fold(quote) in fold(text)
            or quote in additions
        ):
            continue
        proposed = "\n\n".join([text, *additions, quote])
        if len(tokenizer.encode(query, text_pair=proposed, truncation=False)) <= 1024:
            additions.append(quote)
        if len(additions) == 2:
            break
    return "\n\n".join([text, *additions]), len(additions)


def execute(runtime, state, query, top_k, law, material, verify, revision=2, record_type=None):
    with runtime.compute_lock:
        size = len(state["mapping"])
        response = runtime.hf.search_hybrid_rrf(
            runtime.adapter, state, runtime.dense, runtime.encoder, query,
            top_k=10, rrf_pool_k=size, rrf_k=60,
        )
        scoped = [
            row for row in response["rrf_top_pool"]
            if (not law or row["law_id"] == law) and (not record_type or row["record_type"] == record_type)
        ]
        candidates, original, added, dense = expanded_pool(scoped)
        facts = query_facts(query, revision)
        projection = list(state["projected"])
        adjustments = {}
        contexts = {}
        for hit in candidates:
            rid, ordinal = hit["record_id"], hit["internal_doc_id"]
            detail, parts = checked_parts(rid, material, verify)
            adjusted, tags, proof = adjustment(facts, detail, parts, revision)
            inputs, appended = context_input(
                projection[ordinal]["text_for_search"], parts, runtime.reranker["tokenizer"], query
            )
            adjustments[rid] = (adjusted, tags, proof)
            contexts[rid] = appended
            if appended:
                projection[ordinal] = {**projection[ordinal], "text_for_search": inputs}
        reranked = (
            runtime.hf.rerank_rrf_candidates(
                {**state, "projected": projection},
                runtime.reranker,
                query,
                candidates,
                top_k=len(candidates),
            )["results"]
            if candidates
            else []
        )
        if {h["record_id"] for h in candidates} != {h["record_id"] for h in reranked} or len(candidates) != len(reranked):
            raise ValueError("Cross-Encoder trả sai pool đã nạp.")
        adjusted_hits = []
        for hit in reranked:
            delta, tags, proof = adjustments[hit["record_id"]]
            adjusted_hits.append({
                **hit,
                "model_rank": hit["rank"],
                "match_adjustment": delta,
                "decision_score": hit["score"] + delta,
                "match_reasons": tags,
                "match_proof": proof,
                "source_context_fields_appended": contexts[hit["record_id"]],
            })
        adjusted_hits.sort(key=lambda h: (-h["decision_score"], h["model_rank"]))
        used = {row["record_id"] for row in adjusted_hits}
        tail = [row for row in scoped if row["record_id"] not in used]
        results = [dict(row, rank=i) for i, row in enumerate((adjusted_hits + tail)[:top_k], 1)]

    def trace(rows):
        return [{key: h[key] for key in ("record_id", "rrf_rank", "dense_rank", "bm25_rank")} for h in rows]

    top60_rrf = trace(scoped[:60])
    top60_dense = trace(dense)
    return results, {
        "profile": PROFILE if revision == 2 else LEGACY_PROFILE,
        "facts": facts,
        "original_top10": trace(original),
        "original_top12": trace(original),
        "dense_top20": top60_dense,
        "rrf_top20": top60_rrf,
        "dense_top60": top60_dense,
        "rrf_top60": top60_rrf,
        "added": trace(added),
        "candidates": trace(candidates),
        "reranked": adjusted_hits,
    }
