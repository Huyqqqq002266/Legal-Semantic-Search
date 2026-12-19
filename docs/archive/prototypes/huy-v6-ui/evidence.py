"""Render the typed full-read response from the original v6 consumer."""
from collections import defaultdict
from html import escape
import json
from pathlib import PurePosixPath

import streamlit as st


def excerpt(text):
    if text:
        st.text(text)


def draw_table(cells, first_data_row):
    rows = defaultdict(dict)
    for cell in cells:
        rows[cell["row"]][cell["column"]] = cell["text"]
    columns = sorted({column for row in rows.values() for column in row})
    html = ['<table class="legal-table"><caption>Ô nguồn của hàng được tìm thấy</caption>']
    for row_num, row in sorted(rows.items()):
        header = row_num < first_data_row
        tag = 'th scope="col"' if header else "td"
        close = "th" if header else "td"
        html.append("<tr>" + "".join(f"<{tag}>{escape(row.get(col, ''))}</{close}>" for col in columns) + "</tr>")
    st.html("".join(html) + "</table>")


def source_summaries(proofs):
    items = {}
    for proof in proofs:
        origin = proof.get("original_locator", proof)
        ref = origin.get("raw_ref") or origin.get("raw_file_ref")
        if not ref:
            continue
        locator = origin.get("locator", {})
        start = locator.get("page_start") or locator.get("page")
        end = locator.get("page_end") or start
        location = f" · PDF trang {start}" if start else ""
        if end != start:
            location += f"–{end}"
        filename = PurePosixPath(ref).name
        items[filename + location] = None
    for label in items:
        st.text(label)


def show_detail(envelope):
    detail = envelope["dataset_response"]
    record = detail["record"]
    kind = detail["record_type"]
    required = detail["required_read"]
    contexts = detail["contexts"] or record.get("contexts", [])
    tab_text, tab_context, tab_required, tab_source = st.tabs(
        ["Nguyên văn", "Ngữ cảnh", "Đọc kèm", "Nguồn"]
    )
    with tab_text:
        if kind == "table-retrieval.v1":
            rows = record["rows"]
            draw_table(record["cells"], min(row["row"] for row in rows))
            st.markdown("**Điều kiện và đoạn dẫn trong nguồn**")
            excerpt(record["source_original"])
        elif kind in {"chunk.v1", "source-retrieval.v1"}:
            excerpt(record["text_original"])
        else:
            st.error("Kiểu bản ghi chưa được hỗ trợ.")
    with tab_context:
        if not contexts:
            st.caption("Bản ghi này không có đoạn ngữ cảnh riêng.")
        for ctx in contexts:
            field = ctx.get("field_name")
            st.caption("Tiêu đề" if field == "title" else "Đoạn dẫn")
            excerpt(ctx.get("text_original"))
    with tab_required:
        st.caption(f"{len(required['unit_reads'])} mục · {len(required['supporting_records'])} biểu mẫu")
        for entry in required["unit_reads"]:
            unit = entry["unit"]
            st.markdown("**" + (unit.get("citation_path") or unit.get("canonical_path") or entry["unit_id"]) + "**")
            if unit.get("title"):
                excerpt(unit["title"])
            excerpt(unit.get("text_original"))
        for item in required["supporting_records"]:
            st.markdown("**Biểu mẫu đi kèm**")
            excerpt(item["record"].get("text_original"))
        if not required["unit_reads"] and not required["supporting_records"]:
            st.caption("Không có mục bắt buộc đọc kèm riêng.")
    with tab_source:
        source = list(detail["source_proofs"])
        if kind == "table-retrieval.v1":
            raw = record["source_proof"]
            source.extend(json.loads(raw) if isinstance(raw, str) else raw)
        for entry in required["unit_reads"] + required["supporting_records"]:
            source.extend(entry["source_proofs"])
        source_summaries(source)
        st.caption(f"Record ID {detail['record_id']}")
        st.caption("Tình trạng nguồn, bản ban hành và khả năng áp dụng đang chờ xác minh.")
        with st.expander("Vị trí nguồn và hash"):
            st.json(source, expanded=False)
            if kind == "table-retrieval.v1":
                st.json(record["cells"], expanded=False)
        with st.expander("Hồ sơ nguồn đầy đủ"):
            st.json(envelope, expanded=False)
        st.download_button(
            "Tải hồ sơ căn cứ JSON",
            json.dumps(envelope, ensure_ascii=False, indent=2),
            file_name=detail["record_id"] + ".json",
            mime="application/json",
            key="proof_download",
        )
