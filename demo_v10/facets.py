"""Additional source-bound facets. This module never imports evaluation inputs."""
import re
from compose import Card, passages, text, refers, number
from answers import fold
from question_parts import vehicle, learning_format, dat_requirements


def additional(query, hits, read):
    q = fold(query)
    card = Card(passages(hits, read))
    if ("csgt" in q or "nguoi dieu khien giao thong" in q) and "den" in q:
        person = card.find(r"^\w\) hieu lenh cua nguoi dieu khien giao thong")
        light = card.find(r"^\w\) tin hieu den giao thong")
        if (
            person
            and light
            and person["path"].rsplit(" > Điểm", 1)[0] == light["path"].rsplit(" > Điểm", 1)[0]
            and "thu tu uu tien" in person["lead"]
        ):
            card.put("Thứ tự ưu tiên báo hiệu · giữ nguyên thứ tự trong nguồn", person, context=True)
            card.put("Đèn giao thông trong cùng thứ tự ưu tiên", light, context=True)
            if "vang" in q:
                card.put("Đèn vàng · vị trí so với vạch dừng và ngoại lệ", card.find("tin hieu den mau vang phai dung lai truoc vach"))
            return card.finish()
    if re.search(r"hoc|dao tao", q) and learning_format(q):
        wanted = set(re.findall(r"\b[a-d]\d?e?\b", q))
        units = []
        for u in card.entries:
            group = re.search(r"nguoi co nhu cau cap giay phep lai xe (?:mo to )?(?:cac )?hang ([^:]+):?", u["lead"])
            if (
                group
                and wanted.intersection(re.findall(r"\b[a-d]\d?e?\b", group[1]))
                and re.search("doi voi noi dung (?:hoc )?(?:ly thuyet|thuc hanh)", u["value"])
            ):
                if all(v["path"] != u["path"] for v in units):
                    units.append(u)
        for u in units:
            card.put("Hình thức học · đúng nhóm hạng trong đoạn dẫn", u, context=True)
        if re.search("thoi gian|bao lau|bao nhieu ngay|khong qua", q):
            card.missing.append("Thời lượng toàn khóa và phụ lục chương trình tương ứng chưa đủ closure nguồn")
        card.missing.extend(dat_requirements(q))
        if units:
            return card.finish()
    if re.search(r"nong do con|ruou bia", q) and vehicle(q) in {"car", "moto"}:
        if re.search(r"\d+[,.]\d+", q):
            return
        units = {
            u["path"]: u
            for u in card.entries
            if ("nguoi dieu khien xe o to" if vehicle(q) == "car" else "nguoi dieu khien xe mo to") in u["lead"]
            and "phat tien tu" in u["lead"]
            and re.search(r"trong mau hoac hoi tho co nong do con", u["value"])
        }
        ranges = []
        for unit in units.values():
            value = unit["value"]
            m = re.search(r"(chua vuot qua|vuot qua) (\d+) miligam(?: den (\d+) miligam)?/100 mililit mau", value)
            if not m:
                return
            low = 0 if m[1].startswith("chua") else int(m[2])
            high = int(m[2]) if m[1].startswith("chua") else int(m[3]) if m[3] else float("inf")
            ranges.append((low, high, unit))
        ranges.sort(key=lambda x: x[0])
        if not ranges or ranges[0][0] != 0 or ranges[-1][1] != float("inf") or any(a[1] != b[0] for a, b in zip(ranges, ranges[1:])):
            return
        for low, high, unit in ranges:
            card.put("Nồng độ cồn · hành vi, cả đơn vị máu/hơi thở và mức phạt", unit, context=True)
            consequence = next(
                (u for u in card.entries if re.search("bi tru diem giay phep|bi tuoc quyen", u["value"]) and refers(unit, u)),
                None,
            )
            card.put("Xử lý giấy phép ứng với ngưỡng này", consequence)
        return card.finish()
    if "giay phep" in q or "bang lai" in q:
        if re.search("hang|danh muc", q) and re.search("thoi han|hieu luc|loai xe", q):
            full_list = bool(re.search("danh muc|tung hang|cac hang giay phep", q))
            wanted = set(re.findall(r"\b[a-d]\d?e?\b", q))
            units = {}
            for unit in card.entries:
                m = re.search(r"^\w\) hang ([a-d]\d?e?) cap cho", unit["value"])
                if m:
                    units.setdefault(m[1], unit)
            if full_list:
                count = re.search(r"(\d+) hang", q)
                if not count or len(units) != int(count[1]):
                    return
                wanted = set(units)
            if not wanted:
                return
            for name in sorted(wanted):
                card.put("Phương tiện của hạng " + name.upper(), units.get(name))
            duration_classes = (
                wanted
                if full_list or "tung hang" in q
                else set(re.findall(r"hang ([a-d]\d?e?)(?= co thoi han)", q))
            )
            for name in sorted(duration_classes):
                match = None
                for unit in card.entries:
                    group = re.search(
                        r"giay phep lai xe (?:cac )?hang (.*?) (?:khong thoi han|co thoi han)",
                        unit["value"],
                    )
                    if group and name in re.findall(r"\b[a-d]\d?e?\b", group[1]):
                        match = unit
                        break
                existing = next((p for p in card.parts if match and p["citation_path"] == match["path"]), None)
                if existing:
                    existing["facet"] += " / " + name.upper()
                else:
                    card.put("Thời hạn của hạng " + name.upper(), match)
            return card.finish()
    if "mui ten" in q and "chu thap" in q:
        for label, pattern in [
            ("Mũi tên xanh và ngoại lệ quay đầu", "mui ten cho phep re trai.*quay dau"),
            ("Mũi tên xanh cùng tín hiệu đỏ/vàng", "mui ten mau xanh.*do hoac vang.*nhuong duong"),
            ("Mũi tên đỏ", "mui ten mau do.*phuong tien khong duoc di"),
            ("Chữ thập đỏ", "den tin hieu co hinh chu thap mau do"),
            ("Đèn tắt hoặc vàng nhấp nháy", "den tin hieu tat hoac co den tin hieu vang nhap nhay.*thu tu hieu luc"),
        ]:
            card.put(label, card.find(pattern))
        return card.finish()
    if re.search("toc do|chay toi da|chay.*toi da", q) and "khong" in q and "bien" in q and "o to con" in q:
        table = next((u for u in card.entries if "rows" in u and "trong khu vuc dong dan cu" in u["value"]), None)
        card.put("Tốc độ theo nhóm xe và đường · giữ ngoại lệ", table)
        card.put("Đoạn đường không bố trí biển tốc độ", card.find("khong bo tri bien bao toc do"))
        if "dai phan cach" in q:
            card.put("Nhận diện đường đôi", card.find("duong doi la duong.*dai phan cach giua"))
        if "dong dan cu" not in q:
            card.ask.append(
                "Đoạn đường có nằm trong khu đông dân cư được báo bằng biển theo quy chuẩn không? Các mức trong bảng chỉ áp dụng sau khi xác nhận phạm vi này."
            )
        return card.finish()
