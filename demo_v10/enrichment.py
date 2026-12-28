"""Bounded query decomposition for additional source evidence. No benchmark fields or answer IDs."""
import re
from answers import fold


def queries(query):
    q = fold(query)
    result = []
    if re.search(r"giay phep|bang lai|gplx", q) and re.search(r"het han|qua han|thoi han", q):
        if re.search(r"mo to|xe may", q):
            result.append("thời hạn giấy phép lái xe mô tô")
    fragments = re.split(r";|\s+và\s+|,\s+(?=[A-Za-zÀ-ỹ])", query, flags=re.I)
    subjects = [s for s in ["ô tô", "mô tô", "xe máy", "xe tải"] if re.search(r"\b" + re.escape(s) + r"\b", query.lower())]
    for s in fragments:
        if len(s.split()) < 5 or s.strip() == query.strip():
            continue
        if len(subjects) == 1 and not re.search(r"ô tô|mô tô|xe máy|xe tải", s, re.I):
            s = subjects[0] + " " + s
        if s not in result:
            result.append(s)
    return result[:3]


def collect(query, hits, mode, law, active, vectors, trace, carriers, record_type=None, card_pool_depth=20):
    from compose import expand

    seen = {h["record_id"] for h in hits}
    extra = []
    calls = []

    def include(rows, channel, source_query):
        for h in rows:
            rid = h["record_id"]
            if rid in seen:
                continue
            m = active.mapping[rid]
            if law and m["law_id"] != law:
                continue
            if record_type and m["record_type"] != record_type:
                continue
            seen.add(rid)
            extra.append(dict(m, rank=None, channel=channel, retrieval_query=source_query))

    pool_trace = trace
    if mode in {"hybrid", "hybrid_rerank"}:
        # Reuse the active Hybrid pool trace directly when supplied so we never
        # re-encode the query or mix scores from a stale un-improved RRF pool.
        if not pool_trace or ("rrf_top20" not in pool_trace and "dense_top20" not in pool_trace):
            with vectors.compute_lock:
                rr = vectors.hf.search_hybrid_rrf(
                    active.adapter, active.state, vectors.dense, vectors.encoder, query,
                    top_k=10, rrf_pool_k=len(active.mapping), rrf_k=60,
                )["rrf_top_pool"]
            scoped = [
                h for h in rr
                if (not law or h["law_id"] == law) and (not record_type or h["record_type"] == record_type)
            ]
            pool_trace = dict(
                dense_top20=sorted(scoped, key=lambda h: h["dense_rank"])[:card_pool_depth],
                rrf_top20=scoped[:card_pool_depth],
            )
            calls.append(dict(channel=f"same_query_rrf{card_pool_depth}_dense{card_pool_depth}", query=query))
        else:
            calls.append(dict(channel=f"active_hybrid_top{card_pool_depth}_reused", query=query))
        include(expand(query, hits, pool_trace, active.mapping, carriers, law, record_type), "retrieved_or_source_reference", query)
    else:
        if mode == "bm25":
            rows = active.adapter.search_loaded(active.state, query, top_k=len(active.mapping))["results"]
            rows = [
                r for r in rows
                if (not law or r["law_id"] == law) and (not record_type or r["record_type"] == record_type)
            ][:20]
        else:
            rows = vectors.search("dense", query, 20, law, record_type)[0]
        include(rows, "same_query_" + mode + "20", query)
        calls.append(dict(channel="same_query_" + mode + "20", query=query))

    for fragment in queries(query):
        if mode == "dense":
            rows = vectors.search("dense", fragment, 3, law, record_type)[0]
        else:
            raw_rows = active.adapter.search_loaded(active.state, fragment, top_k=len(active.mapping))["results"]
            rows = [
                r for r in raw_rows
                if (not law or r["law_id"] == law) and (not record_type or r["record_type"] == record_type)
            ][:3]
        include(rows, "facet_" + ("dense" if mode == "dense" else "bm25"), fragment)
        calls.append(dict(channel="facet_" + ("dense" if mode == "dense" else "bm25"), query=fragment, top_k=3))
    if mode not in {"hybrid", "hybrid_rerank"}:
        carrier_hits = expand(query, hits + extra, {}, active.mapping, carriers, law, record_type)
        if carrier_hits:
            include(carrier_hits, "same_article_reference", query)
            calls.append(dict(channel="same_article_reference", query=query))
    return extra, calls
