"""Expose page-bound table notes as additional links after all immutable proofs."""
from hashlib import sha256
from answers import fold


def exact_notes(record, items, root):
    import demo
    if record.get("policy_version") != "tt35-p2-domain-table-cell-proof.v1":
        return []
    origin, binding = items[0]
    page = record.get("page")
    if not page or any(p["locator"].get("page_start") != page or
                       p["text_sha256"] != origin["text_sha256"] for p,_ in items):
        return []
    text = demo.source_text(demo.source_files(root,binding.get("text_ref") or binding["package_text_ref"],origin["text_sha256"]))
    lo, hi = min(p["char_start"] for p,_ in items), max(p["char_end"] for p,_ in items)
    notes = record.get("conditions_and_notes", [])
    # Only adjacent lines of this page's own notes in the pinned extraction.
    positions = []
    for line in notes:
        line = line.strip()
        if not line or len(line)<8:
            continue
        pos = text.find(line,max(0,lo-3500),hi+1400)
        if pos<0 or text.find(line,pos+1,hi+1400)>=0:
            continue
        if pos<hi and pos+len(line)>lo:
            continue
        positions.append((pos,pos+len(line)))
    import re
    # Identify the heading immediately before a grid, or certification row
    # immediately below. Never infer a subject from the numeric scale alone.
    head = text[max(0,lo-280):lo]
    tail = text[hi:hi+380]
    for segment,offset in ((head,lo-len(head)),(tail,hi)):
        for match in re.finditer(r"[^\n]+",segment):
            if re.search("so luong cau hoi va thoi gian lam bai|ky xac nhan vao bai thi sat hach mo phong",fold(match[0])):
                positions.append((offset+match.start(),offset+match.end()))
    out=[]
    for start,end in sorted(set(positions)):
        val=fold(text[start:end])
        if not any(w in val for w in ("sat hach ly thuyet","diem liet","moi cau hoi","lua chon",
                                      "sat hach mo phong","sat hach thuc hanh lai xe trong hinh",
                                      "so luong cau hoi","diem dat yeu cau","bai thi thi")):
            continue
        # A note uses a page locator, not the neighbouring cell's rectangle.
        loc={"format":"pdf","page_start":page,"page_end":page}
        quote=text[start:end]
        part=dict(use="table_note",locator=loc,char_start=start,char_end=end,quote=quote,
                  quote_sha256=sha256(quote.encode()).hexdigest())
        out.append(({**origin,**part},{**binding,**part}))
    return out
