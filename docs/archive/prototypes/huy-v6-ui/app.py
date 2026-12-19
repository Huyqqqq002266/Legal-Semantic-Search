"""An isolated Streamlit demonstration of the sealed lexical v6 pipeline."""
import logging
import os
from pathlib import Path
import sys
from time import perf_counter

import streamlit as st


HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from backend import BundleError, load_backend
from evidence import show_detail
from query_gate import classify


SAMPLES = {
    "Vượt đèn đỏ": "Lái xe ô tô vượt đèn đỏ bị xử lý ra sao?",
    "Tuổi lái mô tô": "Bao nhiêu tuổi mới được điều khiển xe mô tô?",
    "Khoảng cách 60 km/h": "Ở tốc độ đúng 60 km/h cần cách xe trước ít nhất bao nhiêu mét?",
}
NOTICES = {
    "empty": "Hãy nhập một câu hỏi trước khi tra cứu.",
    "invalid": "Câu hỏi cần có ít nhất một chữ hoặc số và tối đa 1.000 ký tự.",
    "out_of_scope": "Câu hỏi ngoài phạm vi tra cứu pháp luật giao thông đường bộ.",
    "clarify_vehicle": "Bạn đang hỏi xe tự chế/lắp ráp hay xe đã đăng ký bị thay đổi kết cấu? Hãy cho biết loại xe và tình huống để tra cứu đúng căn cứ.",
    "clarify_behavior": "Cần nói rõ phương tiện và hành vi bạn muốn tra cứu.",
    "no_hits": "Không tìm thấy căn cứ phù hợp trong bộ dữ liệu thử nghiệm. Hãy thử tên hành vi, loại xe hoặc từ khóa cụ thể hơn.",
}


@st.cache_resource(show_spinner=False)
def cached_backend(zip_ref, cache_ref):
    started = perf_counter()
    engine = load_backend(zip_ref, cache_ref)
    return engine, (perf_counter() - started) * 1000


def fill(query):
    st.session_state["question"] = query


def load_once(status, zip_ref, cache_ref):
    if "engine" in st.session_state:
        return st.session_state["engine"]
    status.info("Đang nạp BM25 v6 và kiểm tra gói dữ liệu…")
    try:
        with st.spinner("Đang xác thực gói và nạp chỉ mục…"):
            engine, load_ms = cached_backend(zip_ref, cache_ref)
    except BundleError as exc:
        st.session_state["load_error"] = str(exc)
        status.error(st.session_state["load_error"])
        return None
    st.session_state["engine"] = engine
    st.session_state.pop("load_error", None)
    status.success(f"Sẵn sàng · {engine.target_count} bản ghi · Nạp {load_ms / 1000:.2f} s")
    return engine


def run_search(engine, query, depth):
    started = perf_counter()
    try:
        result = engine.search(query, depth)
    except Exception:
        logging.getLogger(__name__).exception("BM25 v6 search failed")
        st.session_state["notice"] = "search_error"
        return
    st.session_state["search_ms"] = (perf_counter() - started) * 1000
    if result["results"]:
        st.session_state["result"] = result
    else:
        st.session_state["notice"] = "no_hits"


def render_results():
    result = st.session_state.get("result")
    if result is None:
        return
    hits = result["results"]
    st.subheader("Kết quả tra cứu")
    st.caption(f"{len(hits)} kết quả · {st.session_state['search_ms']:.1f} ms · {result['query']}")
    for hit in hits:
        rid = hit["record_id"]
        with st.container(border=True):
            labels = {
                "chunk.v1": "Điều khoản",
                "table-retrieval.v1": "Hàng bảng",
                "source-retrieval.v1": "Vùng nguồn",
            }
            st.caption(f"Hạng {hit['rank']} · {labels[hit['record_type']]} · {hit['law_id']}")
            st.markdown("**" + hit["citation_path"] + "**")
            if st.button("Đọc căn cứ", key="open_" + rid):
                st.session_state.pop("detail", None)
                st.session_state.pop("detail_error", None)
                try:
                    st.session_state["detail"] = st.session_state["engine"].read(rid)
                except Exception:
                    logging.getLogger(__name__).exception("BM25 v6 full-read failed")
                    st.session_state["detail_error"] = rid
            if st.session_state.get("detail_error") == rid:
                st.error("Không mở được hồ sơ căn cứ cho bản ghi này.")
            detail = st.session_state.get("detail")
            if detail and detail["dataset_response"]["record_id"] == rid:
                show_detail(detail)
    st.caption("Thứ hạng phản ánh độ khớp với câu hỏi. Tình trạng pháp lý vẫn đang chờ rà soát.")


def main():
    st.set_page_config(page_title="Tra cứu pháp luật giao thông · BM25 v6", page_icon="⚖️", layout="wide")
    st.html("<style>" + (HERE / "ui.css").read_text(encoding="utf-8") + "</style>")
    st.html(
        '<header class="hero"><span class="product">Legal Semantic Search · BM25 v6</span>'
        '<h1>Tra cứu pháp luật giao thông</h1>'
        '<p>Bản thử nghiệm theo snapshot 01/01/2025</p></header>'
    )
    st.markdown("#### Câu hỏi tra cứu")
    for (label, question), column in zip(SAMPLES.items(), st.columns(len(SAMPLES))):
        column.button(label, on_click=fill, args=(question,), width="stretch")
    with st.form("search"):
        question = st.text_input("Câu hỏi tra cứu", label_visibility="collapsed", key="question",
                                 placeholder="Nhập câu hỏi hoặc từ khóa về giao thông…", max_chars=1000)
        left, right = st.columns([3, 2], vertical_alignment="bottom")
        depth = left.selectbox("Số kết quả tối đa", (5, 10, 20), index=1)
        submitted = right.form_submit_button("Tra cứu", type="primary", width="stretch")
    status_column, action_column = st.columns([3, 2], vertical_alignment="center")
    status = status_column.empty()
    if "engine" in st.session_state:
        status.success(f"Sẵn sàng · {st.session_state['engine'].target_count} bản ghi")
    else:
        error = st.session_state.get("load_error")
        if error:
            status.error(error)
        else:
            status.info("Chưa nạp · sẵn sàng nhận câu hỏi")
    manual = (
        action_column.button("Nạp BM25 v6" if "load_error" not in st.session_state else "Thử nạp lại",
                             width="stretch")
        if "engine" not in st.session_state else False
    )

    decision = None
    if submitted:
        for key in ("result", "notice", "detail", "detail_error"):
            st.session_state.pop(key, None)
        decision, query = classify(question)
        if decision != "search":
            st.session_state["notice"] = decision
    if manual or decision == "search":
        zip_ref = os.environ.get("VTLS_BM25_ZIP", "")
        cache_ref = os.environ.get("VTLS_BM25_CACHE_DIR") or str(HERE.parent / "staging/demo-bm25-cache")
        engine = load_once(status, zip_ref, cache_ref)
        if engine is not None and decision == "search":
            run_search(engine, query, depth)

    notice = st.session_state.get("notice")
    if notice == "search_error":
        st.error("Không thể hoàn tất truy vấn. Xem log của demo.")
    elif notice:
        st.warning(NOTICES[notice])
    render_results()


if __name__ == "__main__":
    main()
