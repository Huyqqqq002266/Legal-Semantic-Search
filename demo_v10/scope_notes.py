"""Extractive secondary evidence and general applicability guards.

Never modifies ranked Top-K hits. All supplemental records carry rank=None if outside Top-10.
"""
import re
from answers import fold
from compose import Card, passages


def guard_actions(query, answer):
    """Only downgrade. A sanction for one act cannot establish other acts."""
    if answer["status"] != "full":
        return
    from intent import understand

    facts = understand(query)
    if facts["intent"] != "sanction":
        return
    checks = {
        "hiệu lệnh của đèn tín hiệu giao thông": r"khong chap hanh hieu lenh cua den tin hieu",
        "đi ngược chiều": r"nguoc chieu",
        "lùi xe": r"lui xe",
        "tốc độ quy định": r"qua toc do",
        "nồng độ cồn trong máu hoặc hơi thở": r"nong do con",
        "giấy phép lái xe quá thời hạn sử dụng": r"(?:het|qua) (?:thoi )?han",
    }
    actions = [x for x in facts["actions"] if x in checks]
    if len(actions) < 2:
        return
    operative = [
        re.split(r"\btru (?:truong hop|xe)\b", fold(s["text"]))[0]
        for e in answer["excerpts"]
        for s in e.get("sources", [])
        if s.get("use") == "target" or s.get("use", "").endswith(":text_original")
    ]
    missing = [x for x in actions if not any(re.search(checks[x], t) for t in operative)]
    if missing:
        answer["status"] = "partial"
        answer["missing"].extend("Chưa đối chiếu được chế tài về " + x for x in missing)
        answer["message"] = "Mới có căn cứ cho một phần. Không áp dụng cùng một chế tài cho mọi hành vi."


def _pull_facet_unit(label, phrase, pattern, answer, hits, extra, active, payload, read, calls, seen, *, lead_filter=None, context=True):
    pool = hits + extra
    rows = active.adapter.search_loaded(active.state, phrase, top_k=60)["results"]
    rows = [
        x for x in rows
        if (not payload.law_id or x["law_id"] == payload.law_id)
        and (not payload.record_type or x["record_type"] == payload.record_type)
    ][:10]
    pool = pool + [dict(x, rank=None, channel="facet_bm25", retrieval_query=phrase) for x in rows if x["record_id"] not in seen]
    calls.append(dict(channel="facet_bm25", query=phrase, top_k=10))
    for u in passages(pool, read):
        val = " ".join(u["value"].split())
        if not re.search(pattern, val):
            continue
        if lead_filter and not re.search(lead_filter, " ".join(u["lead"].split())):
            continue
        if any(a["citation_path"] == u["path"] for a in answer["excerpts"]):
            return True
        h = u["hit"]
        card = Card([u])
        card.put(label, u, context=context)
        answer["excerpts"].extend(card.parts)
        if h["record_id"] not in seen:
            extra.append(h)
            seen.add(h["record_id"])
        return True
    return False


def _handle_road_sidewalk(query, f, answer, hits, extra, active, payload, read, calls, seen):
    from intent import understand

    facts = understand(query)
    if facts["road_sidewalk_prohibited"]:
        # Remove permit-procedure excerpts if any slipped in for a prohibited road/purpose pair.
        answer["excerpts"] = [
            e for e in answer["excerpts"]
            if not re.search(r"tham quyen cap phep|thoi han khong qua|tiep nhan, kiem tra ho so", fold(e.get("excerpt", "")))
        ]
        found_prohibition = _pull_facet_unit(
            "Quy định cấm trên cao tốc và quốc lộ",
            "không sử dụng lòng đường vỉa hè đường cao tốc và quốc lộ",
            r"khong su dung long duong, via he duong cao toc va quoc lo",
            answer, hits, extra, active, payload, read, calls, seen, context=True,
        )
        if re.search(r"dam tang|tang le", f):
            _pull_facet_unit(
                "Mục đích được dẫn chiếu · tang lễ",
                "tổ chức sự kiện tang lễ lòng đường vỉa hè",
                r"to chuc su kien tang le",
                answer, hits, extra, active, payload, read, calls, seen, context=True,
            )
        if re.search(r"dam cuoi", f):
            _pull_facet_unit(
                "Mục đích được dẫn chiếu · đám cưới",
                "tổ chức đám cưới lòng đường vỉa hè",
                r"to chuc dam cuoi",
                answer, hits, extra, active, payload, read, calls, seen, context=True,
            )
        if found_prohibition:
            answer["status"] = "partial"
            answer["message"] = (
                "Không được sử dụng lòng đường, vỉa hè đường cao tốc và quốc lộ cho đám cưới/tang lễ (và các mục đích tại điểm c, d, đ, e khoản 1 Điều 21 NĐ 165/2024/NĐ-CP). "
                "Không áp dụng thủ tục/thời hạn cấp phép đối với tuyến bị cấm này."
            )
            missing_note = "Nếu bạn muốn hỏi thủ tục xin phép cho tuyến đường khác được phép (đường huyện, xã, thôn, chuyên dùng, đô thị trừ phố chính đô thị), hãy nêu rõ loại đường và khu vực."
            if missing_note not in answer["missing"]:
                answer["missing"].append(missing_note)
            return True
    elif facts["road_sidewalk_local_sidewalk"]:
        if re.search(r"dam tang|tang le", f):
            _pull_facet_unit(
                "Mục đích · tổ chức sự kiện tang lễ",
                "tổ chức sự kiện tang lễ lòng đường vỉa hè",
                r"to chuc su kien tang le",
                answer, hits, extra, active, payload, read, calls, seen, context=True,
            )
        if re.search(r"dam cuoi", f):
            _pull_facet_unit(
                "Mục đích · tổ chức đám cưới",
                "tổ chức đám cưới lòng đường vỉa hè",
                r"to chuc dam cuoi",
                answer, hits, extra, active, payload, read, calls, seen, context=True,
            )
        _pull_facet_unit(
            "Loại đường được phép · lưu ý điểm g chỉ nêu lòng đường, chưa nêu riêng vỉa hè",
            "sử dụng lòng đường vào mục đích khác đường huyện đường xã đường thôn",
            r"su dung long duong vao muc dich khac.*duong huyen",
            answer, hits, extra, active, payload, read, calls, seen, context=True,
        )
        if re.search(r"co quan|nop ho so|xin phep|tham quyen|o dau", f):
            _pull_facet_unit(
                "Thẩm quyền cấp phép · UBND cấp huyện/xã (trừ điểm d)",
                "ủy ban nhân dân cấp huyện ủy ban nhân dân cấp xã sử dụng tạm thời lòng đường vỉa hè",
                r"uy ban nhan dan cap huyen.*tru quy dinh tai diem d",
                answer, hits, extra, active, payload, read, calls, seen, context=True,
            )
            _pull_facet_unit(
                "Thẩm quyền cấp phép · Sở Xây dựng (vỉa hè trong đô thị)",
                "sở xây dựng vỉa hè trong đô thị sử dụng tạm thời lòng đường",
                r"so xay dung doi voi via he trong do thi",
                answer, hits, extra, active, payload, read, calls, seen, context=True,
            )
        if re.search(r"thoi han|bao lau|may ngay", f):
            _pull_facet_unit(
                "Thời hạn giải quyết cấp phép (01 ngày với đám tang; 05 ngày làm việc với trường hợp khác)",
                "thời hạn không quá 01 ngày đối với đám tang 05 ngày làm việc",
                r"khong qua 01 ngay doi voi dam tang",
                answer, hits, extra, active, payload, read, calls, seen, context=True,
            )
        answer["status"] = "clarify"
        answer["message"] = (
            "Đoạn vỉa hè/đường được hỏi có nằm trong khu vực đô thị hay ngoài đô thị, và cơ quan nào đang được giao quản lý tuyến "
            "(để xác định thẩm quyền giữa UBND cấp huyện/xã và Sở Xây dựng theo khoản 5 Điều 21 NĐ 165/2024/NĐ-CP)? "
            "Lưu ý: điểm g khoản 1 Điều 21 chỉ nêu rõ lòng đường, chưa nêu riêng vỉa hè."
        )
        note = "Cần làm rõ khu vực đô thị/ngoài đô thị, cơ quan quản lý tuyến và điều kiện riêng đối với vỉa hè."
        if note not in answer["missing"]:
            answer["missing"].append(note)
        return True
    return False


def supplement(query, answer, hits, extra, active, payload, read, calls):
    if not payload.answer_enrichment or answer["status"] == "clarify":
        return
    f = fold(query)
    seen = {h["record_id"] for h in hits + extra}
    if _handle_road_sidewalk(query, f, answer, hits, extra, active, payload, read, calls, seen):
        return
    rules = []
    if re.search(r"\betc\b|tai khoan giao thong|thanh toan dien tu|thu phi khong dung", f):
        rules.extend([
            ("Tài khoản giao thông", "tài khoản giao thông chủ phương tiện", r"tai khoan giao thong la tai khoan mo"),
            ("Thanh toán điện tử", "thanh toán điện tử giao thông đường bộ", r"thanh toan dien tu giao thong duong bo la viec"),
        ])
        if "cao toc" in f:
            rules.append(("Hình thức thanh toán trên cao tốc", "thanh toán tiền sử dụng đường bộ trên đường cao tốc điện tử không dừng", r"thanh toan tien su dung duong bo tren duong cao toc phai"))
        if re.search("hieu luc|tu ngay|ap dung tu", f):
            rules.append(("Mốc áp dụng", "hiệu lực thi hành thanh toán Điều 43", r"dieu 43, dieu 50.*co hieu luc thi hanh"))
    if re.search("via he|long duong", f) and re.search("dung tam|muon tam|su dung tam|dam tang|dam cuoi|dung rap|xin phep", f):
        rules.append(("Điều kiện chung, chưa kết luận từng tuyến", "sử dụng tạm thời lòng đường vỉa hè phương án cơ quan cho phép", r"long duong duoc su dung cho muc dich giao thong"))
    if re.search(r"sat hach|thi |diem dat", f) and re.search("duong truong|tren duong", f) and re.search(r"\b(b|c1|c|d1|d2|d)\b", f):
        rules.append(("Kết quả thực hành trên đường theo các hạng ghi tại phụ lục", "sát hạch thực hành lái xe trên đường công nhận kết quả điểm đạt", r"cong nhan ket qua.*diem dat"))
    if not rules:
        return
    for label, phrase, pattern in rules:
        lead_filter = "thuc hanh lai xe tren duong" if "cong nhan ket qua" in pattern else None
        _pull_facet_unit(label, phrase, pattern, answer, hits, extra, active, payload, read, calls, seen, lead_filter=lead_filter, context=True)
    if answer["excerpts"] and answer["status"] != "clarify":
        answer.update(status="partial", message="Trích các phần có nguồn. Chưa xác định đầy đủ mọi điều kiện của tình huống.")
        answer["missing"].append("Cần đối chiếu riêng các điều kiện, ngoại lệ và thủ tục khác của tình huống.")
