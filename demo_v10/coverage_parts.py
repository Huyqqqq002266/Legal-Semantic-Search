"""Extractive facet plans. Selection is local to the authorized result and evidence sets."""
import re
from answers import fold, result
from question_parts import vehicle, dat_requirements, learning_format
from compose import Card, passages, text, training

def resolve(query, hits, extra, active, payload, read, calls):
    """Resolve unambiguous same-document references one hop from an applicable passage."""
    q=fold(query)
    # Lexical facet queries are independent of rank and constrained by both filters.
    flags=exam_facts(query)
    if flags or (dat_requirements(query) and not flags):
        views=[]
        if flags and classes(q)&{"a","a1"}:
            views.append("sát hạch lý thuyết hạng A1 câu hỏi trắc nghiệm điểm đạt")
        if flags and classes(q)-{"a","a1"}:
            views+=["thời gian làm bài số câu hỏi trắc nghiệm hạng B hạng C1",
                    "thang điểm điểm đạt tối thiểu lý thuyết điểm liệt"]
            if flags&{"course","sim"}:
                views.append("sát hạch mô phỏng trong hình thang điểm điểm đạt tối thiểu")
        if dat_requirements(query):
            views.append("thời gian quãng đường thực hành lái xe trên đường giao thông của 01 học viên")
        seen={h["record_id"] for h in hits+extra}
        for phrase in views:
            rows=active.adapter.search_loaded(active.state,phrase,top_k=60)["results"]
            count=0
            for row in rows:
                if row["record_id"] in seen or payload.law_id not in (None,row["law_id"]) or payload.record_type not in (None,row["record_type"]):
                    continue
                if row["record_type"] not in ("annex-structured-rule.v1","table-retrieval.v1") or not read(row["record_id"]):
                    continue
                seen.add(row["record_id"])
                extra.append(dict(row,channel="exam_or_practice_facet",rank=None,retrieval_query=phrase))
                count+=1
                if count>=6:
                    break
            calls.append(dict(channel="exam_or_practice_facet",query=phrase,added=count))
    if not flags and "phat" in q and "den do" in q and vehicle(q) in ("moto","car") and not re.search("khong vuot|chua vuot|uu tien|den phu|mui ten|tai nan",q):
        actor="xe ô tô" if vehicle(q)=="car" else "xe mô tô"
        phrase="người điều khiển "+actor+" không chấp hành hiệu lệnh của đèn tín hiệu giao thông phạt tiền"
        rows=active.adapter.search_loaded(active.state,phrase,top_k=60)["results"]
        known={h["record_id"] for h in hits+extra}
        for h in rows:
            if payload.law_id not in (None,h["law_id"]) or payload.record_type not in (None,h["record_type"]):
                continue
            if any("nguoi dieu khien "+fold(actor) in u["lead"] and u["value"][3:].startswith("khong chap hanh hieu lenh cua den tin hieu giao thong") for u in passages([h],read)):
                if h["record_id"] not in known:
                    extra.append(dict(h,rank=None,channel="action_lookup",retrieval_query=phrase))
                    calls.append(dict(channel="action_lookup",query=phrase,added=1))
                break
    if not re.search("ho so|giay to|thu tuc|don de nghi",q):
        return
    seen={h["record_id"] for h in hits+extra}
    lookup={}
    for rid,m in active.mapping.items():
        lookup.setdefault((m["law_id"],m["citation_path"].split(" > Điều ")[-1]),[]).append(rid)
    count=0
    for u in passages(hits+extra,read):
        if "ho so" not in u["lead"] or "giay to" not in u["value"]:
            continue
        if "qua thoi han" in u["lead"] and not re.search("het han|qua (thoi )?han",q):
            continue
        src=u["hit"]
        for a,k,d in re.findall(r"điểm\s+([a-zđ])\s+khoản\s+(\d+)\s+điều\s+(\d+)\s+(?:của\s+)?(?:thông tư|luật|nghị định) này",text(u["body"]).lower()):
            rows=lookup.get((src["law_id"],f"{d} > Khoản {k} > Điểm {a}"),[])
            if len(rows)!=1 or rows[0] in seen:
                continue
            rid=rows[0];m=active.mapping[rid]
            if payload.law_id not in (None,m["law_id"]) or payload.record_type not in (None,m["record_type"]):
                continue
            if not read(rid):
                continue
            extra.append(dict(m,rank=None,channel="source_reference",parent_record_id=src["record_id"]))
            calls.append(dict(channel="source_reference",origin=u["path"],target=m["citation_path"],depth=1))
            seen.add(rid);count+=1
            if count>=4:
                return

def classes(q):
    return set(re.findall(r"\b(?:a1?|b1?|c1?|d[12]?)(?:e)?\b",q))

def exam_facts(query):
    q=fold(query)
    if re.search(r"qua (?:thoi )?han|het han|bao luu|thi lai|tru (?:may |bao nhieu )?diem|do tuoi",q):
        return set()
    if not re.search(r"\b(?:thi (?:bang|lai xe|mon|phan)|sat hach|ly thuyet|diem liet|mo phong|sa hinh|diem dat|dat bao nhieu diem)\b",q):
        return set()
    return {key for key,rx in [
        ("time",r"lam bai|bao nhieu phut|thoi gian thi"),
        ("count",r"so (?:luong )?cau|bao nhieu cau|may cau"),
        ("pass",r"diem|dau|do ly thuyet|dieu kien dat|qua bai|dat yeu cau"),
        ("critical",r"diem liet|cau liet"),
        ("sim",r"mo phong"),
        ("course",r"sa hinh|trong hinh"),
        ("road",r"duong truong|sat hach.*tren duong"),
    ] if re.search(rx,q)}

class Plan:
    def __init__(self,units):
        self.card=Card(units)
        self.needs={}
    def add(self,label,unit):
        self.needs[label]=bool(unit)
        self.card.put(label,unit,context=True)
    def finish(self):
        a=self.card.finish() or result("related","Chưa có đoạn trực tiếp phù hợp.")
        a["requirements"]=self.needs
        return a

def exam(query,units,flags):
    q=fold(query); wanted=classes(q);plan=Plan(units)
    if not wanted:
        plan.card.ask.append("Bạn thi hạng giấy phép nào và phần thi nào?")
    theory=bool(re.search("ly thuyet|cau hoi|diem liet|lam bai|bao nhieu cau",q) or not flags&{"sim","course","road"})
    grid={}
    for u in units:
        if not u.get("rows") or "sat hach" not in u["value"] and "so luong cau hoi" not in u["value"]:
            continue
        rows=[' | '.join(fold(text(cell)) for cell in row) for row in u["rows"]]
        if not rows or "hang" not in rows[0] or not all(re.search(r"\d",x) for x in rows[1:]):
            continue
        header=classes(rows[0])
        if not header.intersection(wanted):
            continue
        if "thoi gian lam bai" in rows[-1] and "phut" in rows[-1] and "so cau hoi" in rows[1]:
            grid["time"]=u
        elif "diem dat" in rows[-1] and "thang diem" in rows[1]:
            for key,pattern in [("sim","mo phong"),("course","trong hinh"),("pass","ly thuyet")]:
                if pattern in u["value"]:
                    grid[key]=u
    if theory and wanted&{"a1","a"}:
        # Keep the whole theory block through recognition, not following practical exercises.
        src=next((u for u in units if "sat hach ly thuyet" in u["value"] and u["hit"]["record_type"]=="annex-structured-rule.v1" and any("diem dat yeu cau doi voi hang a1" in v["value"] for v in units if u["hit"]==v["hit"])),None)
        theory_unit=None
        if src:
            links=[l for u in units if u["hit"]==src["hit"] for l in u["body"]]
            end=[i for i,l in enumerate(links) if "diem dat yeu cau doi voi hang" in fold(l["text"])]
            if end:
                subset=links[:max(end)+1]
                if wanted&{"a1","a"} <= classes(fold(text(subset))):
                    theory_unit=dict(src,body=subset)
        plan.add("Lý thuyết mô tô · đề thi, thời gian và điểm theo hạng",theory_unit)
        plan.card.missing.append("Cần đối chiếu nguyên trang về câu điểm liệt vì đoạn trích mô tô bị ngắt dòng.")
    if flags&{"time","count"} and not theory:
        plan.card.missing.append("Chưa xác định thời gian hoặc số câu cho phần thi được hỏi.")
    if theory and wanted-{"a","a1"}:
        if flags&{"time","count"}:
            plan.add("Lý thuyết · số câu và số phút theo từng cột hạng",grid.get("time"))
        if flags&{"pass","critical","count"}:
            plan.add("Lý thuyết · điểm tối thiểu và điều kiện điểm liệt",grid.get("pass"))
    if "sim" in flags:
        plan.add("Mô phỏng · thang điểm và điểm đạt",grid.get("sim"))
    if "course" in flags:
        plan.add("Thực hành trong hình · thang điểm và điểm đạt",grid.get("course"))
    if "road" in flags:
        road=plan.card.find("cong nhan ket qua.*diem dat",lead="thuc hanh lai xe tren duong")
        plan.add("Thực hành trên đường · đúng nhóm hạng trong tiêu đề",road if road and classes(road["lead"])&wanted else None)
    if flags&{"sim","course","road"} and (flags&{"time","count"} or re.search(r"\d+/\d+",q)):
        plan.card.missing.append("Cần kiểm tra riêng điều kiện công nhận từng phần, kể cả trường hợp bị loại.")
    if wanted-{"a","a1","b","c1","c","d1","d2","d"}:
        plan.card.missing.append("Chưa đủ bảng tương ứng với mọi hạng được hỏi.")
    if dat_requirements(query):
        training(query,plan.card)
        plan.card.missing.append("Chưa đối chiếu đủ điều kiện dự thi và việc ghi nhận thực hành.")
    return plan.finish()

def specific(query,hits,read):
    q=fold(query)
    flags=exam_facts(query)
    signs="cam re" in q and "quay dau" in q and not re.search(r"\b[pwr]\.\d+|m[uũ]i ten|phat",q)
    light="thu tu" in q and "bao hieu" in q
    parking="dung xe" in q and "do xe" in q and re.search("vi tri|nhung noi|cac noi",q)
    school=re.search("dao tao|hoc|khoa",q) and re.search("to[i] da|toan khoa|bao nhieu ngay|khong qua|keo dai",q) and not flags
    road=re.search("long duong|via he",q) and "muc dich" in q and "tam" in q and "cap phep" in q
    infra="nghiem cam" in q and "ha tang" in q
    if not any([signs,flags,light,parking,school,road,infra]) or not hits:
        return
    units=passages(hits,read)
    if flags:
        return exam(query,units,flags)
    plan=Plan(units)
    find=plan.card.find
    add=plan.add
    def series(label,pattern,anchor=None):
        matched={}
        for u in units:
            if re.search(pattern,u["lead"]) and (not anchor or u["path"].startswith(anchor)):
                matched.setdefault(u["path"],u)
        if not matched:
            add(label,None)
            return
        def order(u):
            return re.sub(r"\d+",lambda m:m[0].zfill(4),u["path"].replace("đ","d~"))
        for u in sorted(matched.values(),key=order):
            if road and " > Khoản " in u["path"] and not re.search("bao gom|tham quyen cap phep|ho so|thoi han khong qua|quy dinh tai diem a|de nghi cap phep|khong su dung",u["lead"]+" "+u["value"]):
                continue
            add(label+" · "+u["path"].split(" > ")[-1],u)
    if signs:
        if re.search("cam re (?:trai|phai)|bien cam re",q):
            add("Cấm rẽ · phạm vi của từng biển",find(r'^b\.\d+ bien so [^ ]+ .cam re .*'))
        if re.search("cam quay dau|quay dau",q):
            add("Cấm quay đầu · phân biệt biển kết hợp",find(r'^b\.\d+ bien so .{1,24} .cam quay dau'))
        if "khong cam quay dau" in q or "khong co bien cam" in q:
            plan.card.missing.append("Đối chiếu thêm báo hiệu khác và điều kiện tại nơi quay đầu.")
    elif light:
        series("Thứ tự chấp hành",r"chap hanh bao hieu.*thu tu uu tien")
        if re.search("den|xanh|vang|do ",q):
            series("Tín hiệu đèn và ngoại lệ",r"tin hieu den giao thong co \d+ mau")
        plan.card.missing.append("Kiểm tra các trường hợp báo hiệu tạm thời hoặc điều khiển riêng tại hiện trường.")
    elif parking:
        add("Dừng xe",find("dung xe la trang thai"))
        add("Đỗ xe",find("do xe la trang thai"))
        if "le duong" in q or "banh xe" in q:
            add("Khoảng cách tới lề",find("banh xe.*le duong|le duong.*banh xe"))
        series("Vị trí cấm và ngoại lệ",r"khong duoc dung xe, do xe tai cac vi tri")
        plan.card.missing.append("Đối chiếu thêm toàn bộ danh sách vị trí trong khoản cấm theo tuyến thực tế.")
    elif school:
        import demo
        wanted=classes(q)
        upgrade="nang hang" in q
        if not wanted and not upgrade:
            plan.card.ask.append("Bạn học hạng giấy phép nào?")
        if learning_format(q):
            for u in units:
                if "nguoi co nhu cau cap giay phep" in u["lead"] and classes(u["lead"])&wanted and re.search("doi voi noi dung (hoc )?(ly thuyet|thuc hanh)",u["value"]):
                    if "thuc hanh" not in q and "thuc hanh" in u["value"]:
                        continue
                    add("Hình thức học · "+u["path"].split(" > Điều ")[-1],u)
            if not plan.card.parts:
                add("Hình thức học của hạng yêu cầu",None)
        selected=set()
        for u in units:
            if not re.search(r"thoi gian khoa dao tao.*khong qua \d+ ngay",u["value"]):
                continue
            title=demo.material(u["hit"]["record_id"])[0]["record"].get("context_text","").splitlines()
            if not title:
                continue
            kinds=classes(fold(title[0]))&wanted
            if "nang hang" in fold(title[0]) and upgrade:
                kinds.add("nang hang")
            if kinds and not (re.search("khoa hoc o to",q) and "mo to" in fold(title[0])):
                add("Thời hạn · "+title[0],u)
                selected.update(kinds)
        if not selected or (upgrade and "nang hang" not in selected):
            add("Thời hạn tối đa theo nhóm hạng",None)
        plan.card.missing.append("Đối chiếu riêng chương trình và phụ lục theo hạng. Thời hạn không phải số giờ học tối thiểu.")
    elif road:
        series("Mục đích, phạm vi và cấp phép",r"su dung tam thoi long duong, via he vao muc dich khac", "165/")
        add("Điều kiện sử dụng tạm thời",find("long duong duoc su dung cho muc dich giao thong"))
        plan.card.missing.append("Cần xác định loại tuyến, mục đích và cơ quan quản lý trước khi áp dụng.")
    elif infra:
        series("Các hành vi bị cấm theo Luật Đường bộ",r"^cac hanh vi bi nghiem cam","35/2024/QH15")
        if "tai khoan" in q or "thu phi" in q:
            add("Tài khoản giao thông",find("tai khoan giao thong la tai khoan"))
            add("Thanh toán trên cao tốc",find("thanh toan tien su dung duong bo tren duong cao toc phai"))
        if "tam dung" in q:
            series("Tạm dừng khai thác",r"tam dung khai thac duong cao toc.*cac truong hop")
        plan.card.missing.append("Cần đối chiếu phạm vi từng hành vi và điều kiện của tuyến đường.")
    return plan.finish()

def supported(query,a):
    q=fold(query);e=fold(" ".join(p["excerpt"] for p in a["excerpts"]))
    return bool(e) and not a["missing"] and all(a.get("requirements",{}).values()) and not (
        ("phat" in q and "phat tien" not in e) or
        (re.search("tru (may |bao nhieu )?diem",q) and "bi tru diem" not in e))

def choose(query,a,b):
    if "requirements" in b:
        def score(x):
            return (sum(x.get("requirements",{}).values()),-len(x["missing"]))
        return max((a,b),key=score)
    if supported(query,b) and not supported(query,a):
        return b

def finalize(query,a,hits,extra,read):
    from answer_checks import check
    q=fold(query)
    if a["status"]=="clarify" and "via he" in q:
        item=Card(passages(hits+extra,read))
        u=item.find("long duong duoc su dung cho muc dich giao thong")
        if u:
            item.put("Điều kiện chung · không thay thế quy định về từng loại tuyến",u,context=True)
            a["excerpts"]+=item.parts
    seen=set();keep=[]
    for e in a["excerpts"]:
        sig=e["citation_path"],e["excerpt"]
        if sig not in seen:
            seen.add(sig);keep.append(e)
    a["excerpts"]=keep
    a=check(query,a)
    if a["status"]=="full" and not supported(query,a):
        a["missing"].append("Cần đối chiếu thêm chế tài, chủ thể và điều kiện áp dụng.")
        a.update(status="partial" if keep else "related",message="Chưa đủ căn cứ cho mọi vế.")
    if re.search(r"phat|tru diem",q) and re.search(r"den (?:tin hieu )?(?:mau )?do|vuot den",q):
        if re.search(r"khong (?:he |co )?vuot|chua vuot|xe uu tien|cap cuu|den phu|mui ten|khong vuot|chua qua vach|chua den vach|khong di qua|xe cuu hoa",q):
            a=result("clarify","Cần xác định tín hiệu áp dụng cho hướng đi, thời điểm qua vạch và điều kiện ưu tiên.")
        elif not vehicle(q):
            a=result("clarify","Bạn đang hỏi chế tài cho người điều khiển phương tiện nào?")
        elif vehicle(q)=="mixed":
            a=result("clarify","Bạn hỏi hành vi của người lái ô tô hay xe máy? Cần đối chiếu từng chủ thể riêng.")
    return a
