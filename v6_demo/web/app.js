"use strict";

const form = document.querySelector("#search-form");
const queryBox = document.querySelector("#query");
const results = document.querySelector("#results");
const notice = document.querySelector("#notice");
const preload = document.querySelector("#preload");
const topK = document.querySelector("#top-k");
const selectionStatus = document.querySelector("#selection-status");
const rankingOption = document.querySelector("#prefer-conditions");
const conditionLabel = document.querySelector("#condition-label");
const guidedOption = document.querySelector("#guided");
const vehiclePicker = document.querySelector("#vehicle");
const lawFilter = document.querySelector("#law-filter");
const compareButton = document.querySelector("#compare-button");
const comparison = document.querySelector("#comparison");
const labels = {bm25: "BM25", dense: "Dense", hybrid: "Hybrid RRF", hybrid_rerank: "Hybrid + Reranker"};
const phases = {idle: "Chưa nạp", loading: "Đang nạp…", ready: "Sẵn sàng", error: "Lỗi backend", disabled: "Chưa bật"};
const formatTime = ms => ms < 1000 ? ms.toFixed(1) + " ms" : (ms / 1000).toFixed(2) + " s";
let modeStatus = {};
let postRerankerConditions = false;
let latestRequest = 0;
let activeRequest = null;
let pendingRequest = null;
const lawTitles = {
  "36/2024/QH15": "Luật Trật tự, an toàn giao thông đường bộ",
  "35/2024/QH15": "Luật Đường bộ",
  "168/2024/NĐ-CP": "Nghị định về xử phạt vi phạm giao thông đường bộ",
  "35/2024/TT-BGTVT": "Thông tư về đào tạo, sát hạch và cấp giấy phép lái xe",
  "38/2024/TT-BGTVT": "Thông tư về tốc độ và khoảng cách an toàn",
  "51/2024/TT-BGTVT": "Thông tư ban hành quy chuẩn về báo hiệu đường bộ",
};
const governmentDocIds = {
  "36/2024/QH15": 211194, "35/2024/QH15": 211193, "168/2024/NĐ-CP": 212167,
  "38/2024/TT-BGTVT": 211873, "35/2024/TT-BGTVT": 211984, "51/2024/TT-BGTVT": 211908,
};
const tt38Gazette = {
  hash: "e27582e2bce4aee27ebc85ffc43731790f887782375ab76e52e2f61981603689",
  document: "https://congbao.chinhphu.vn/van-ban/thong-tu-so-38-2024-tt-bgtvt-43378/53130.htm",
  localPdf: "/sources/tt38-cong-bao.pdf",
};
const distanceLabels = {
  speed_outside: "Khoảng tốc độ của hàng này không chứa tốc độ đã hỏi.",
  table_conditions_conflict: "Câu hỏi nêu điều kiện bất lợi. Cần xem quy định điều chỉnh khoảng cách.",
  speed_matches_conditions_unconfirmed: "Khớp tốc độ. Cần đối chiếu điều kiện áp dụng của bảng.",
  adverse_rule: "Căn cứ về điều kiện bất lợi đã nêu trong câu hỏi.",
};
const conditionStates = {
  match: "Khớp điều kiện được kiểm", conflict: "Mâu thuẫn điều kiện", unknown: "Chưa đủ thông tin",
};
const conditionReasons = {
  source_adverse_exception: "Nguồn quy định điều chỉnh khoảng cách trong điều kiện bất lợi đã nêu.",
  other_vehicle_class: "Căn cứ xử phạt cùng hành vi áp dụng cho loại xe khác.",
  same_vehicle_and_conduct: "Căn cứ xử phạt nêu đúng loại xe và hành vi.",
  source_vehicle_exception: "Căn cứ có ngoại lệ cho xe ưu tiên đang làm nhiệm vụ.",
  speed_outside_sourced_interval: "Tốc độ nằm ngoài khoảng của hàng bảng.",
  table_conditions_conflict: "Điều kiện được nêu khác điều kiện áp dụng của bảng.",
  no_unique_speed_in_kmh: "Chưa xác định được một tốc độ duy nhất theo km/h.",
  speed_and_table_conditions_match: "Khớp khoảng tốc độ và các điều kiện được nêu trong bảng.",
  speed_matches_conditions_unconfirmed: "Khớp khoảng tốc độ. Chưa đủ tình tiết để xác nhận các điều kiện của bảng.",
};

function node(tag, text, className) {
  const elem = document.createElement(tag);
  if (text) elem.textContent = text;
  if (className) elem.className = className;
  return elem;
}

function setNotice(text, error = false) {
  notice.hidden = !text;
  notice.dataset.tone = error ? "error" : "info";
  notice.textContent = text || "";
}

async function call(url, body) {
  const options = body === undefined ? {} : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)};
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) {
    const label = labels[data.detail?.mode] || "Yêu cầu";
    const message = data.detail?.message;
    const prefix = response.status === 504 ? label + " đã hết thời gian chờ. "
      : response.status === 503 ? label + " chưa khả dụng. " : "";
    const error = new Error((prefix + (message || "")).trim() || ("HTTP " + response.status));
    error.status = response.status;
    throw error;
  }
  return data;
}

async function refreshStatus() {
  const data = await call("/api/status");
  modeStatus = data.modes;
  postRerankerConditions = Boolean(data.post_cross_encoder_condition_policy);
  document.querySelector("#vector-backend").textContent =
    "BGE-M3 · " + (data.vector_backend === "qdrant" ? "Qdrant" : "cosine cục bộ");
  for (const [mode, entry] of Object.entries(data.modes)) {
    const elem = document.querySelector("#" + mode + "-status");
    form.querySelector(`input[name="mode"][value="${mode}"]`).disabled = entry.phase === "disabled";
    elem.dataset.phase = entry.phase;
    elem.textContent = phases[entry.phase] + (entry.load_ms == null ? "" : " · " + formatTime(entry.load_ms));
    elem.title = entry.message || "";
  }
  updateSelection();
  return Object.values(data.modes).some(entry => entry.phase === "loading" || entry.phase === "idle");
}

function section(parent, title, render, expanded = false) {
  const details = node("details");
  details.open = expanded;
  details.append(node("summary", title));
  render(details);
  parent.append(details);
}

function textBlock(parent, text) {
  if (text) parent.append(node("p", text));
}

function publicLink(parent, title, url) {
  const link = node("a", title);
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  const paragraph = node("p");
  paragraph.append(link);
  parent.append(paragraph);
}

function tableFor(record) {
  const wrap = node("div", null, "table-wrap");
  const table = node("table");
  const groups = new Map();
  const columns = [...new Set(record.cells.map(cell => cell.column))].sort((a, b) => a - b);
  const firstDataRow = Math.min(...record.rows.map(row => row.row));
  for (const cell of record.cells) {
    if (!groups.has(cell.row)) groups.set(cell.row, new Map());
    groups.get(cell.row).set(cell.column, cell.text);
  }
  for (const [row, cells] of [...groups].sort(([a], [b]) => a - b)) {
    const tr = node("tr");
    for (const column of columns) {
      const cell = node(row < firstDataRow ? "th" : "td", cells.get(column));
      if (cell.tagName === "TH") cell.scope = "col";
      tr.append(cell);
    }
    table.append(tr);
  }
  wrap.append(table);
  return wrap;
}

function sourcesFor(detail) {
  const record = detail.record;
  const sources = [...detail.source_proofs];
  const required = detail.required_read;
  for (const read of [...required.unit_reads, ...required.supporting_records]) sources.push(...read.source_proofs);
  if (detail.record_type === "table-retrieval.v1") {
    sources.push(...(typeof record.source_proof === "string" ? JSON.parse(record.source_proof) : record.source_proof));
    for (const cell of record.cells || []) {
      if (!cell.source_pdf_sha256) continue;
      for (const slice of cell.source_slices || []) {
        sources.push({...slice, raw_sha256: cell.source_pdf_sha256, cell_id: cell.cell_id});
      }
    }
  }
  return sources;
}

function drawDetail(target, envelope, hit) {
  target.replaceChildren();
  const detail = envelope.dataset_response;
  const record = detail.record;
  const evidence = hit.evidence_match;
  const unit = detail.required_read.unit_reads.find(entry => entry.unit_id === evidence?.unit_id);
  const lead = detail.required_read.unit_reads.find(entry => entry.unit_id === unit?.unit.parent_unit_id);
  if (evidence?.unit_id && (!unit || unit.unit.text_original !== evidence.quote ||
      !unit.source_proofs.length ||
      (evidence.lead_excerpt && lead?.unit.text_original !== evidence.lead_excerpt))) {
    throw new Error("Trích đoạn không khớp hồ sơ nguồn đã mở.");
  }
  const sourceLaw = detail.membership?.law_id || record.law_id || hit.law_id;
  const unitLaw = unit && evidence.citation.split(" > ")[0];
  const law = lawTitles[unitLaw] ? unitLaw : sourceLaw;
  const citation = evidence?.citation || hit.citation_path || detail.membership?.citation_path ||
    record.citation_path || record.source_record?.citation_path;
  target.append(node("h4", unit ? "Nguyên văn trích đoạn đã chọn" : "Nguyên văn"));
  if (unit) {
    if (evidence.lead_excerpt) textBlock(target, evidence.lead_excerpt);
    textBlock(target, unit.unit.text_original);
  } else if (detail.record_type === "table-retrieval.v1") {
    target.append(tableFor(record));
    target.append(node("h4", "Điều kiện trong nguồn"));
    textBlock(target, record.source_original);
  } else {
    textBlock(target, record.text_original);
  }
  if (!unit) section(target, "Ngữ cảnh từ nguồn", place => {
    const contexts = detail.contexts.length ? detail.contexts : (record.contexts || []);
    if (!contexts.length) textBlock(place, "Không có mục ngữ cảnh riêng.");
    for (const ctx of contexts) textBlock(place, ctx.text_original);
  });
  const {unit_reads, supporting_records} = detail.required_read;
  if (unit_reads.length || supporting_records.length) section(target, "Bắt buộc đọc kèm · " + unit_reads.length + " mục, " + supporting_records.length + " biểu mẫu", place => {
    for (const entry of unit_reads) {
      const unit = entry.unit;
      place.append(node("h4", unit.citation_path || unit.canonical_path || entry.unit_id));
      textBlock(place, unit.title);
      textBlock(place, unit.text_original);
    }
    for (const entry of supporting_records) {
      place.append(node("h4", entry.record.citation_path || "Biểu mẫu " + entry.record_id));
      textBlock(place, entry.record.text_original);
    }
  });
  if (envelope.related_distance_rules?.length) {
    section(target, "Đọc thêm khi điều kiện thay đổi", place => {
      textBlock(place, "Điều kiện của hàng bảng nằm ngay ở phần trên. Nếu đường trơn, trời mưa hoặc có điều kiện bất lợi khác, xem quy định điều chỉnh khoảng cách.");
      for (const id of envelope.related_distance_rules) {
        appendReader(place, {record_id: id, law_id: law}, "Đọc quy định về điều kiện bất lợi");
      }
    }, true);
  }
  const sources = unit ? [...unit.source_proofs, ...(lead?.source_proofs || [])] : sourcesFor(detail);
  section(target, "Nguồn và vị trí", place => {
    textBlock(place, [lawTitles[law], citation || law].filter(Boolean).join(" · "));
    const positions = new Set();
    const gazettePages = new Set();
    for (const proof of sources) {
      const source = proof.original_locator || proof;
      const loc = source.locator || {};
      const page = loc.page_start || loc.page;
      if (loc.format === "docx" && Number.isInteger(loc.paragraph_index)) {
        positions.add("Đoạn " + (loc.paragraph_index + 1) + " trong bản DOCX nguồn");
      }
      if (!page) continue;
      if (law === "38/2024/TT-BGTVT" && source.raw_sha256 === tt38Gazette.hash
          && Number.isInteger(page) && page >= 1 && page <= 8) gazettePages.add(page);
      else positions.add("Trang " + page + " trong bản PDF dùng để lập chỉ mục");
    }
    if (gazettePages.size) {
      if (envelope.related_distance_rules?.length) textBlock(place, "Bảng 3 · Điều 11 khoản 2 điểm a");
      textBlock(place, "Công báo số 1355 + 1356, ngày 18/12/2024");
      for (const page of [...gazettePages].sort((a, b) => a - b)) {
        publicLink(place, "Mở trang in " + (20 + page) + " (PDF trang " + page + ")",
          tt38Gazette.localPdf + "#page=" + page);
      }
      publicLink(place, "Trang văn bản trên Công báo Chính phủ", tt38Gazette.document);
    } else if (governmentDocIds[law]) {
      publicLink(place, "Mở văn bản trên Cổng thông tin Chính phủ",
        "https://vanban.chinhphu.vn/?pageid=27160&docid=" + governmentDocIds[law]);
    }
    for (const position of positions) textBlock(place, position);
  }, true);
  section(target, "Hồ sơ kỹ thuật", place => {
    textBlock(place, "Mã bản ghi " + detail.record_id);
    if (Number.isFinite(hit.score)) {
      textBlock(place, "Điểm xếp hạng " + hit.score.toFixed(4) + " (" + hit.score_type + ")");
    }
    place.append(node("pre", JSON.stringify(sources, null, 2)));
    const link = node("a", "Tải hồ sơ căn cứ JSON");
    link.download = detail.record_id + ".json";
    link.href = "/api/records/" + encodeURIComponent(detail.record_id);
    place.append(link);
  });
}

function appendReader(parent, hit, label = "Đọc căn cứ") {
  const open = node("button", label);
  open.type = "button";
  open.setAttribute("aria-expanded", "false");
  const detail = node("div", null, "detail");
  detail.hidden = true;
  let loaded = false;
  open.onclick = async () => {
    detail.hidden = !detail.hidden;
    open.textContent = detail.hidden ? label : "Thu gọn";
    open.setAttribute("aria-expanded", String(!detail.hidden));
    if (detail.hidden || loaded) return;
    open.disabled = true;
    detail.textContent = "Đang đọc căn cứ…";
    try {
      const received = await call("/api/records/" + encodeURIComponent(hit.record_id));
      drawDetail(detail, received, hit);
      loaded = true;
    } catch (err) {
      detail.textContent = err.message;
    } finally {
      open.disabled = false;
    }
  };
  parent.append(open, detail);
}

function referenceLabel(check) {
  const ref = check.reference;
  return check.adverse ? "Quy định điều chỉnh khoảng cách trong điều kiện bất lợi" : ref.interval + " → " + ref.metres + " m";
}

function referenceHit(data) {
  const ref = data.distance_check.reference;
  return data.results.find(hit => hit.record_id === ref.record_id) || ref;
}

function referenceRank(reference) {
  return reference.rank ? " · Hạng " + reference.rank : " · Ngoài Top-K, không tính vào kết quả.";
}

function drawDistanceCheck(data) {
  const check = data.distance_check;
  if (!check?.reference) return;
  const { reference } = check;
  const panel = node("aside", null, "card condition-check");
  panel.append(node("h3", "Đối chiếu điều kiện cho " + check.speed_kmh + " km/h"));
  textBlock(panel, referenceLabel(check) + referenceRank(reference));
  if (!check.adverse) textBlock(panel, "Hàng này khớp tốc độ. Hãy xem điều kiện mặt đường, thời tiết và tầm nhìn trước khi áp dụng.");
  const originalRank = data.ranking?.original_rank;
  if (originalRank > 1 && reference.rank === 1) textBlock(panel, "Đã ưu tiên theo điều kiện thử nghiệm. Hạng trước đối chiếu là " + originalRank + ".");
  appendReader(panel, referenceHit(data), "Mở căn cứ được đối chiếu");
  results.append(panel);
}

function showEvidence(parent, hit) {
  const evidence = hit.evidence_match;
  if (!evidence) return;
  const panel = node("div", null, "evidence-preview");
  const type = evidence.evidence_kind === "attached" ? "Căn cứ đọc kèm được đưa lên đầu" : evidence.basis;
  if (type) panel.append(node("strong", type));
  if (hit.base_rank == null) textBlock(panel, "Căn cứ bổ sung ngoài Top-K gốc của chế độ.");
  else if (hit.base_rank !== hit.rank) textBlock(panel, "Hạng gốc " + hit.base_rank);
  if (evidence.lead_excerpt) textBlock(panel, evidence.lead_excerpt);
  else if (evidence.fine_excerpt && !evidence.quote.includes(evidence.fine_excerpt)) {
    textBlock(panel, evidence.fine_excerpt);
  }
  panel.append(node("blockquote", evidence.quote));
  if (evidence.conditions) textBlock(panel, evidence.conditions);
  parent.append(panel);
}

function showCondition(parent, hit) {
  const check = hit.condition_check;
  if (!check || (!check.evidence.length && hit.rank !== 1)) return;
  const reason = conditionReasons[check.reason] || "Chưa có phép đối chiếu phù hợp cho căn cứ này.";
  const previous = hit.rank_before_conditions;
  const rankChange = previous !== hit.rank ? " Hạng trước kiểm: " + previous + "." : "";
  textBlock(parent, conditionStates[check.status] + ". " + reason + rankChange);
}

function answerFirst(parent, hit, subheading = "Câu trả lời từ kết quả hạng 1") {
  const answer = node("article", null, "card top-answer");
  const citation = hit.evidence_match?.citation || hit.citation_path;
  answer.append(node("h3", subheading), node("p", citation, "citation"));
  showCondition(answer, hit);
  if (hit.evidence_match) {
    showEvidence(answer, hit);
  } else {
    const preview = node("div", "Đang mở nội dung nguồn…", "answer-source");
    preview.setAttribute("role", "status");
    answer.append(preview);
    call("/api/records/" + encodeURIComponent(hit.record_id)).then(envelope => {
      if (!answer.isConnected) return;
      const detail = envelope.dataset_response;
      if (detail.record_id !== hit.record_id) throw new Error("Hồ sơ không khớp kết quả hạng 1.");
      preview.replaceChildren();
      if (detail.record_type === "table-retrieval.v1") {
        preview.append(tableFor(detail.record));
        textBlock(preview, detail.record.source_original);
      } else if (detail.record.text_original) {
        preview.append(node("blockquote", detail.record.text_original));
      } else {
        preview.textContent = "Xem hồ sơ nguồn để đọc nội dung của kết quả hạng 1.";
      }
    }).catch(err => {
      if (answer.isConnected) preview.textContent = "Chưa mở được nội dung nguồn. " + err.message;
    });
  }
  appendReader(answer, hit, "Đọc căn cứ");
  parent.append(answer);
}

function displayAnswer(parent, data, legacyHeading) {
  if (!data.answer_status) {
    if (data.results.length) answerFirst(parent, data.results[0], legacyHeading);
    return;
  }
  const answer = data.answer;
  if (answer) {
    const heading = data.answer_status === "direct" ? "Câu trả lời có căn cứ" : "Trích đoạn liên quan";
    if (!answer.outside_top_k) textBlock(parent, "Hạng truy hồi " + answer.original_rank);
    answerFirst(parent, {
      record_id: answer.record_id, law_id: answer.law_id, citation_path: answer.citation,
      rank: answer.original_rank, base_rank: answer.original_rank, evidence_match: answer,
    }, heading);
    textBlock(parent, data.answer_message);
  } else if (data.answer_status === "related" && data.results.length) {
    answerFirst(parent, data.results[0], "Trích đoạn liên quan");
    textBlock(parent, data.answer_message);
  } else if (data.answer_message && data.results.length) {
    textBlock(parent, data.answer_message);
  }
}

function showVehicleChoices(parent, request) {
  const choices = node("div", null, "vehicle-choices");
  for (const [value, label] of [["car", "Ô tô"], ["motorcycle", "Xe máy / mô tô"]]) {
    const button = node("button", label);
    button.type = "button";
    button.onclick = () => {
      queryBox.value = request.query;
      vehiclePicker.value = value;
      requestAction(request.action);
    };
    choices.append(button);
  }
  parent.append(choices);
}

function drawResults(data, request) {
  results.replaceChildren();
  const summary = node("div", null, "results-head");
  const timing = Number.isFinite(data.search_ms) ? " · " + formatTime(data.search_ms) : "";
  summary.append(node("h2", "Kết quả tra cứu"),
    node("p", "“" + (data.query || request.query) + "”", "submitted-query"),
    node("p", "Đã chọn " + labels[request.mode] + " · " + (labels[data.mode] ? "Đã chạy " + labels[data.mode] : "Chưa chạy truy hồi") +
      " · " + data.results.length + " kết quả" + timing, "result-meta"),
    node("p", rankingLabel(request), "result-meta"));
  results.append(summary);
  if (!data.results.length) setNotice(data.message || "Không tìm thấy căn cứ phù hợp trong bộ dữ liệu thử nghiệm.");
  if (data.clarification === "vehicle") showVehicleChoices(results, request);
  displayAnswer(results, data);
  drawDistanceCheck(data);
  if (data.results.length) results.append(node("h3", "Danh sách theo thứ hạng", "ranked-title"));
  for (const hit of data.results) {
    const card = node("article", null, "card result");
    const id = hit.record_id;
    const heading = node("div", null, "result-heading");
    heading.append(node("p", "Hạng " + hit.rank, "rank"));
    const citation = node("div");
    const evidenceCitation = hit.evidence_match?.citation;
    const lawId = evidenceCitation?.split(" > ")[0] || hit.law_id;
    citation.append(node("h3", lawTitles[lawId] || lawId || "Căn cứ pháp luật"));
    citation.append(node("p", evidenceCitation || hit.citation_path, "citation"));
    heading.append(citation);
    card.append(heading);
    const check = distanceLabels[data.distance_check?.statuses[id]];
    if (check) textBlock(card, check);
    if (hit.rank !== 1) {
      showCondition(card, hit);
      showEvidence(card, hit);
    }
    appendReader(card, hit);
    results.append(card);
  }
}

function mode() {
  return form.querySelector("input[name=mode]:checked").value;
}

function updateSelection() {
  const selected = mode();
  rankingOption.disabled = selected !== "hybrid" && (selected !== "hybrid_rerank" || !postRerankerConditions);
  conditionLabel.textContent = selected === "hybrid_rerank"
    ? "Kiểm điều kiện có căn cứ sau Reranker (thử nghiệm)" : "Ưu tiên điều kiện khoảng cách sau RRF";
  vehiclePicker.disabled = !guidedOption.checked;
  const entry = modeStatus[selected];
  const text = "Đang chọn " + labels[selected] + (entry ? " · " + phases[entry.phase] : "");
  if (selectionStatus.textContent !== text) selectionStatus.textContent = text;
}

function setComparisonPhase(status, phase, text) {
  status.dataset.phase = phase;
  status.textContent = text;
}

function rankingLabel(request) {
  const ordering = request.guided ? "Ưu tiên căn cứ khớp câu hỏi" : "Thứ hạng gốc";
  if (!request.prefer) return ordering;
  const conditions = request.mode === "hybrid_rerank" ? "Kiểm điều kiện sau Reranker" : "Ưu tiên điều kiện khoảng cách";
  return ordering + " · " + conditions;
}

function prepareComparison(request) {
  comparison.append(node("h2", "So sánh cùng câu hỏi"),
    node("p", "“" + request.query + "” · Tối đa " + request.count + " kết quả mỗi chế độ · " + rankingLabel(request)));
  return Object.entries(labels).map(([mode, label]) => {
    const card = node("article", null, "card comparison-mode");
    const status = node("p", null, "comparison-status");
    status.setAttribute("role", "status");
    setComparisonPhase(status, "queued", "Đang chờ lượt");
    card.append(node("h3", label), status);
    comparison.append(card);
    return {mode, card, status};
  });
}

function renderComparisonResult(card, data, request) {
  if (!data.results.length) textBlock(card, data.message || "Không tìm thấy căn cứ.");
  if (data.clarification === "vehicle") showVehicleChoices(card, request);
  displayAnswer(card, data, "Câu trả lời hạng 1");
  const check = data.distance_check;
  if (check?.reference) {
    textBlock(card, "Đối chiếu: " + referenceLabel(check) + referenceRank(check.reference));
    appendReader(card, referenceHit(data), "Mở căn cứ được đối chiếu");
  }
  const addHit = (parent, hit) => {
    section(parent, "Hạng " + hit.rank + " · " + (hit.evidence_match?.citation || hit.citation_path), place => {
      textBlock(place, distanceLabels[check?.statuses[hit.record_id]]);
      showEvidence(place, hit);
      appendReader(place, hit);
    }, Boolean(hit.evidence_match));
  };
  data.results.slice(0, 3).forEach(hit => addHit(card, hit));
  if (data.results.length > 3) {
    section(card, "Xem hạng 4–" + data.results.length,
      place => data.results.slice(3).forEach(hit => addHit(place, hit)));
  }
}

const isCurrent = request => request.id === latestRequest;
const search = (request, mode, prefer) => call("/api/search", {
  mode, query: request.query, top_k: request.count, explain_conditions: true, prefer_conditions: prefer,
  guided: request.guided, law_id: request.law, vehicle: request.vehicle,
});

async function compareModes(request) {
  for (const {mode, card, status} of request.cards) {
    if (!isCurrent(request)) return;
    setComparisonPhase(status, "running", "Đang tra cứu…");
    const start = performance.now();
    try {
      const data = await search(request, mode, false);
      if (!isCurrent(request)) return;
      setComparisonPhase(status, "done",
        (data.mode ? "Trả " + data.results.length + " kết quả" : "Chưa chạy truy hồi") +
        " · " + formatTime(performance.now() - start));
      renderComparisonResult(card, data, request);
    } catch (error) {
      if (!isCurrent(request)) return;
      setComparisonPhase(status, error.status === 504 ? "timeout" : "error", error.message);
    }
  }
}

async function execute(request) {
  const {action, mode} = request;
  activeRequest = request;
  preload.disabled = true;
  setNotice(action === "load" ? "Đang xác thực gói và nạp chế độ…"
    : action === "search" ? "Đang xử lý câu hỏi…" : "");
  try {
    if (action === "load") {
      await call("/api/load/" + mode, {});
      if (isCurrent(request)) setNotice(labels[mode] + " đã sẵn sàng.");
    } else if (action === "compare") {
      await compareModes(request);
    } else {
      const data = await search(request, mode, request.prefer);
      if (isCurrent(request)) {
        setNotice("");
        drawResults(data, request);
      }
    }
  } catch (error) {
    if (isCurrent(request)) setNotice(error.message, true);
  } finally {
    activeRequest = null;
    const next = pendingRequest;
    pendingRequest = null;
    if (next) {
      void execute(next);
    } else {
      preload.disabled = false;
      form.dataset.requestPending = "false";
      results.setAttribute("aria-busy", "false");
      void refreshStatus().catch(() => {});
    }
  }
}

function requestAction(action) {
  const query = queryBox.value.trim();
  if (action !== "load" && !query) {
    setNotice("Hãy nhập câu hỏi.");
    queryBox.focus();
    return;
  }
  const selected = mode();
  const count = Number(topK.value);
  const prefer = action === "search" && !rankingOption.disabled && rankingOption.checked;
  const guided = guidedOption.checked;
  const vehicle = guided ? vehiclePicker.value || null : null;
  const law = lawFilter.value || null;
  const options = [query, count, guided, vehicle, law];
  const key = JSON.stringify(action === "compare" ? [action, ...options]
    : action === "search" ? [action, selected, prefer, ...options] : [action, selected]);
  if ((pendingRequest || activeRequest)?.key === key) return;
  const request = {id: ++latestRequest, key, action, mode: selected, query, count, prefer, guided, vehicle, law};
  form.dataset.requestPending = "true";
  if (action !== "load") {
    results.replaceChildren();
    comparison.replaceChildren();
    results.setAttribute("aria-busy", String(action === "search"));
  }
  if (action === "compare") request.cards = prepareComparison(request);
  if (activeRequest) {
    pendingRequest = request;
    setNotice("Đã nhận câu mới. Đang chờ yêu cầu hiện tại kết thúc.");
  } else {
    void execute(request);
  }
}

for (const button of document.querySelectorAll("[data-query]")) {
  button.addEventListener("click", () => {
    queryBox.value = button.dataset.query;
    vehiclePicker.value = "";
    queryBox.focus();
  });
}
form.addEventListener("submit", event => { event.preventDefault(); requestAction("search"); });
form.addEventListener("change", event => {
  if (event.target.name !== "mode" && event.target !== guidedOption) return;
  if (event.target.name === "mode") rankingOption.checked = false;
  updateSelection();
});
if (new URLSearchParams(location.search).get("mode") === "bm25") {
  form.querySelector('input[name=mode][value=bm25]').checked = true;
}
updateSelection();
preload.addEventListener("click", () => requestAction("load"));
compareButton.addEventListener("click", () => requestAction("compare"));
performance.mark("demo-form-script-ready");
async function pollStartup() {
  try {
    if (await refreshStatus()) setTimeout(pollStartup, 1500);
  } catch (err) {
    if (!latestRequest) setNotice(err.message, true);
  }
}
pollStartup();
