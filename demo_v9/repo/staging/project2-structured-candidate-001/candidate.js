"use strict";

const form = document.querySelector("#search-form");
const queryBox = document.querySelector("#query");
const results = document.querySelector("#results");
const notice = document.querySelector("#search-notice");
const topK = document.querySelector("#top-k");
const rankingOption = document.querySelector("#evidence-rerank");
const compareOption = document.querySelector("#compare-evidence-rerank");
const lawFilter = document.querySelector("#law-filter");
const comparison = document.querySelector("#comparison");
const compareForm = document.querySelector("#compare-form");
const compareQuery = document.querySelector("#compare-query");
const compareK = document.querySelector("#compare-k");
const labels = {bm25: "BM25 v9", dense: "Dense v9", hybrid: "Hybrid RRF v9",
  hybrid_rerank: "Hybrid + Reranker v9", reserve: "Hybrid + Reranker v9 · Đối chiếu căn cứ (thử nghiệm)"};
const phases = {ready: "Sẵn sàng", loading: "Đang nạp…", disabled: "Chưa khả dụng"};
const formatTime = ms => ms < 1000 ? ms.toFixed(1) + " ms" : (ms / 1000).toFixed(2) + " s";
const lawTitles = {};
let modeStatus = {};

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
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const label = labels[data.detail?.mode] || "Yêu cầu";
    const message = data.detail?.message || (typeof data.detail === "string" ? data.detail : null);
    const prefix = response.status === 504 ? label + " đã hết thời gian chờ. "
      : response.status === 503 ? label + " chưa khả dụng. " : "";
    const error = new Error((prefix + (message || "")).trim() || ("HTTP " + response.status));
    error.status = response.status;
    throw error;
  }
  if (!data || typeof data !== "object") throw new Error("Phản hồi không hợp lệ.");
  return data;
}

async function refreshStatus() {
  const data = await call("/api/status");
  modeStatus = data.modes;
  for (const [mode, entry] of Object.entries(data.modes)) {
    const elem = document.querySelector("#" + mode + "-status");
    form.querySelector(`input[name="mode"][value="${mode}"]`).disabled = entry.phase !== "ready";
    elem.dataset.phase = entry.phase;
    elem.textContent = phases[entry.phase] + (entry.load_ms == null ? "" : " · Nạp " + formatTime(entry.load_ms));
    elem.title = entry.message || "";
  }
  rankingOption.disabled = getMode() !== "hybrid_rerank" || modeStatus.hybrid_rerank.phase !== "ready";
  compareOption.disabled = modeStatus.hybrid_rerank.phase !== "ready";
  return data;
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
  parent.append(link);
}

function tableFor(record) {
  const wrap = node("div", null, "table-wrap");
  const table = node("table");
  const groups = new Map();
  const columns = [...new Set(record.cells.map(cell => cell.column))].sort((a, b) => a - b);
  const firstDataRow = Math.min(...record.rows.map(row => row.row));
  const coveredSlots = new Set();
  for (const cell of record.cells) {
    if (!groups.has(cell.row)) groups.set(cell.row, new Map());
      groups.get(cell.row).set(cell.column, cell);
  }
  for (const [row, cells] of [...groups].sort(([a], [b]) => a - b)) {
    const tr = node("tr");
    for (const column of columns) {
      const value=cells.get(column);
      if (!value) {
        if (!coveredSlots.has(row+":"+column)) tr.append(node(row < firstDataRow ? "th" : "td", ""));
        continue;
      }
      const cell = node(row < firstDataRow ? "th" : "td", value.text);
      cell.colSpan=value.col_span || 1;
      cell.rowSpan=value.row_span || 1;
      for(let dr=0;dr<cell.rowSpan;dr++) for(let dc=0;dc<cell.colSpan;dc++) {
        if(dr || dc) coveredSlots.add((row+dr)+":"+(column+dc));
      }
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
    sources.push(...(typeof record.source_proof === "string" ? JSON.parse(record.source_proof) : (record.source_proof || [])));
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
  const law = detail.membership?.law_id || record.law_id || hit.law_id;
  const citation = hit.citation_path || detail.membership?.citation_path ||
    record.citation_path || record.source_record?.citation_path;
  target.append(node("h4", "Nguyên văn"));
  if (detail.record_type === "table-retrieval.v1") {
    target.append(tableFor(record));
    target.append(node("h4", "Điều kiện trong nguồn"));
    textBlock(target, record.source_original);
  } else {
    textBlock(target, record.text_original || record.source_original || record.source_record?.text_original);
  }
  section(target, "Ngữ cảnh từ nguồn", place => {
    const contexts = detail.contexts.length ? detail.contexts : (record.contexts || []);
    if (!contexts.length) textBlock(place, record.context_text || record.source_record?.context_text || "Không có mục ngữ cảnh riêng.");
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
      if (entry.read_profile === "tt35-training-table-read.v1") {
        textBlock(place, "Bảng đầy đủ liên kết qua PDF trang 7–8 · Hạng B số tự động/B số sàn/C1");
        place.append(tableFor(entry.record));
      } else textBlock(place, entry.record.text_original);
    }
  });
  const sources = sourcesFor(detail);
  section(target, "Nguồn và vị trí", place => {
    textBlock(place, [lawTitles[law], citation || law].filter(Boolean).join(" · "));
    copyCitation(place, citation || law);
    const links = envelope.source_links || [];
    if (!links.length) textBlock(place, "Chưa có liên kết vị trí nguồn cho mục này.");
    appendProofLinks(place, links.filter(link => !link.use.startsWith("dependency:")));
    const dependencies = links.filter(link => link.use.startsWith("dependency:"));
    if (dependencies.length) section(place, "Vị trí nguồn của mục đọc kèm", box => appendProofLinks(box, dependencies));
  }, true);
  section(target, "Chi tiết kỹ thuật", place => {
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

const readCache = new Map();
function readRecord(recordId) {
  if (!readCache.has(recordId)) {
    readCache.set(recordId, call("/api/records/" + encodeURIComponent(recordId)).then(envelope => {
      if (envelope.dataset_response?.record_id !== recordId) throw new Error("Hồ sơ không khớp bản ghi.");
      return envelope;
    }).catch(error => {
      readCache.delete(recordId);
      throw error;
    }));
  }
  return readCache.get(recordId);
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
      const received = await readRecord(hit.record_id);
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

const answerTitles = {
  answer: "Trích đoạn cho các phần được hỏi",
  partial: "Tìm được một phần căn cứ",
  related: "Kết quả tra cứu để đối chiếu",
  empty: "Không tìm thấy căn cứ trong bộ dữ liệu hiện tại",
  outside: "Câu hỏi ngoài phạm vi",
  clarify: "Cần bổ sung thông tin",
  loading: "Đang tra cứu",
  timeout: "Tra cứu hết thời gian",
  unavailable: "Chế độ chưa sẵn sàng",
  error: "Không thể hoàn tất tra cứu",
};

function panel(kind, message) {
  const box = node("article", null, "card top-answer");
  box.dataset.kind = kind;
  box.append(node("h3", answerTitles[kind]));
  textBlock(box, message);
  return box;
}

function copyCitation(parent, citation) {
  if (!citation) return;
  const button = node("button", "Sao chép trích dẫn");
  button.type = "button";
  const feedback = node("span", null, "muted");
  feedback.setAttribute("role", "status");
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(citation);
      feedback.textContent = "Đã sao chép.";
    } catch {
      const field = node("input");
      field.value = citation;
      field.readOnly = true;
      field.setAttribute("aria-label", "Trích dẫn để sao chép");
      feedback.replaceChildren(field);
      field.focus();
      field.select();
    }
  };
  parent.append(button, feedback);
}

function appendProofLinks(parent, links) {
  const role = {target: "Đoạn trích", "context:0": "Tiêu đề điều", "context:1": "Đầu khoản"};
  for (const link of links) {
    const line = node("p");
    publicLink(line, [role[link.use] || "Mở vị trí nguồn", link.file, link.position].filter(Boolean).join(" · "), link.href);
    line.firstChild.dataset.use = link.use;
    parent.append(line);
  }
}

function answerFor(data) {
  const answer = data.answer;
  const kinds = {full: "answer", partial: "partial", related: "related", clarify: "clarify", no_matches: "empty"};
  const box = panel(kinds[answer?.status] || "related", answer?.message);
  if (data.answer_enrichment) textBlock(box, "Thẻ trả lời có thể lấy thêm căn cứ bằng truy hồi từng vế hoặc dẫn chiếu trong nguồn. Danh sách xếp hạng bên dưới vẫn là kết quả gốc của chế độ; căn cứ ngoài Top-K được ghi riêng.");
  if (answer?.excerpts.length) textBlock(box, "Trích đoạn đề xuất · Chờ rà soát");
  for (const item of answer?.excerpts || []) {
    const place = node("section", null, "answer-body");
    const origin = item.rank ? "Hạng " + item.rank : "Bổ sung ngoài Top-" + data.top_k;
    const reading = item.role?.startsWith("dependency:") ? " · Mục đọc kèm" : "";
    place.append(node("h4", item.facet), node("p", item.citation_path + " · " + origin + reading, "citation"),
      node("blockquote", item.excerpt));
    appendProofLinks(place, item.sources || [item.source]);
    copyCitation(place, item.citation_path);
    appendReader(place, data.results.concat(data.evidence_pool || []).find(hit => hit.record_id === item.record_id));
    box.append(place);
  }
  if (answer?.missing.length) textBlock(box, "Còn thiếu · " + answer.missing.join(", "));
  return box;
}

function renderResults(data, request, rendered, elapsed) {
  const title = node("div", null, "results-heading");
  title.append(node("h2", "Kết quả tra cứu"), node("p", "“" + request.query + "”"));
  const scope = request.law || "Tất cả văn bản có chỉ mục";
  title.append(node("small", labels[data.evidence_rerank ? "reserve" : data.executed_mode] +
    " · " + scope + " · " + data.results.length + "/" + request.count +
    " kết quả · Phản hồi " + formatTime(elapsed) + " · Truy vấn " + formatTime(data.search_ms)));
  rendered.replaceChildren(title, answerFor(data));
  if (!data.results.length) return;
  rendered.append(node("h2", "Danh sách theo thứ hạng", "results-heading"));
  for (const hit of data.results) rendered.append(rankedCard(hit));
}

function rankedCard(hit) {
  const card = node("article", null, "card result");
  card.dataset.recordId = hit.record_id;
  const heading = node("div", null, "result-heading");
  heading.append(node("span", "Hạng " + hit.rank, "rank"), node("p", hit.citation_path));
  card.append(heading);
  const reasons = {
    same_action_and_vehicle: "Khớp hành vi và loại xe",
    same_action_wrong_vehicle: "Cùng hành vi, khác loại xe",
    speed_interval_excludes_value: "Khoảng tốc độ không chứa giá trị được hỏi",
    dry_table_under_adverse_weather: "Hàng bảng áp dụng điều kiện khô ráo",
    speed_interval_and_dry_condition: "Khớp biên tốc độ và điều kiện đường khô",
    adverse_rule_for_explicit_dry_conditions: "Căn cứ áp dụng khi thời tiết hoặc mặt đường bất lợi",
    lost_license_rule_when_license_retained: "Căn cứ áp dụng khi đã mất giấy phép",
  };
  if (hit.match_reasons?.length || (hit.model_rank && hit.model_rank !== hit.rank)) {
    section(card, "Thông tin điều chỉnh thứ hạng", place => {
      textBlock(place, "Hạng mô hình " + hit.model_rank + " · Hạng hiển thị " + hit.rank);
      for (const reason of hit.match_reasons || []) textBlock(place, reasons[reason]);
      for (const link of hit.match_proof || []) publicLink(place, "Mở đoạn dùng để đối chiếu", link.href);
    });
  }
  appendReader(card, hit);
  return card;
}

const getMode = () => form.querySelector("input[name=mode]:checked").value;
form.addEventListener("change", () => {
  rankingOption.disabled = getMode() !== "hybrid_rerank";
  if (rankingOption.disabled) rankingOption.checked = false;
});
const activeScope = () => document.querySelector("#source-filter").hidden ? null : lawFilter.value || null;
const errorKind = error => error.status === 504 ? "timeout" : error.status === 503 ? "unavailable" : "error";
const sendSearch = (request, mode, reserve = request.reserve) => call("/api/search", {
  query: request.query, mode, top_k: request.count, law_id: request.law, evidence_rerank: reserve,
});

let searchGeneration = 0;
let pendingSearch;
let runningSearch = false;
async function searchLoop() {
  runningSearch = true;
  while (pendingSearch) {
    const request = pendingSearch;
    pendingSearch = null;
    const start = performance.now();
    try {
      if (modeStatus[request.mode]?.phase !== "ready") {
        if (request.id === searchGeneration) {
          results.replaceChildren(panel("unavailable", modeStatus[request.mode]?.message || "Backend đang nạp."));
        }
        continue;
      }
      const data = await sendSearch(request, request.mode);
      if (request.id === searchGeneration) renderResults(data, request, results, performance.now() - start);
    } catch (error) {
      if (request.id === searchGeneration) results.replaceChildren(panel(errorKind(error), error.message));
    }
  }
  runningSearch = false;
  results.setAttribute("aria-busy", "false");
  void refreshStatus().catch(() => {});
}

form.addEventListener("submit", event => {
  event.preventDefault();
  const query = queryBox.value.trim();
  if (!query) { setNotice("Hãy nhập câu hỏi."); return; }
  setNotice("");
  pendingSearch = {id: ++searchGeneration, query, mode: getMode(), count: Number(topK.value),
    reserve: getMode() === "hybrid_rerank" && rankingOption.checked, law: activeScope()};
  results.replaceChildren(panel("loading", "“" + query + "”"));
  results.setAttribute("aria-busy", "true");
  if (!runningSearch) void searchLoop();
});
for (const button of document.querySelectorAll("[data-query]")) {
  button.onclick = () => {
    queryBox.value = button.dataset.query;
    queryBox.focus();
  };
}

const tabButtons = [...document.querySelectorAll("[role=tab]")];
function selectTab(button) {
  for (const tab of tabButtons) {
    const selected = tab === button;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
    document.getElementById(tab.getAttribute("aria-controls")).hidden = !selected;
  }
  if (button.id === "tab-compare" && !compareQuery.value.trim()) {
    compareQuery.value = queryBox.value;
  }
}
tabButtons.forEach((button, i) => {
  button.onclick = () => selectTab(button);
  button.onkeydown = event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const target = tabButtons[event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - i];
    selectTab(target);
    target.focus();
  };
});
const smallScreen = matchMedia("(max-width: 680px)");
const scopePanel = document.querySelector("#scope-panel");
scopePanel.open = !smallScreen.matches;
smallScreen.addEventListener("change", event => { scopePanel.open = !event.matches; });
for (const selector of [topK, compareK]) {
  for (let k = 3; k <= 10; k++) selector.add(new Option(k, k, k === 10, k === 10));
}
if (new URLSearchParams(location.search).get("mode") === "bm25") {
  form.querySelector("input[name=mode][value=bm25]").checked = true;
}

let comparisonGeneration = 0;
compareForm.addEventListener("submit", async event => {
  event.preventDefault();
  const query = compareQuery.value.trim();
  if (!query) return;
  const id = ++comparisonGeneration;
  const request = {query, count: Number(compareK.value), law: activeScope()};
  const modes = ["bm25", "dense", "hybrid", "hybrid_rerank"];
  if (compareOption.checked) modes.push("reserve");
  const grid = node("div", null, "compare-grid");
  const intro = node("div", null, "results-heading");
  intro.append(node("h2", "Kết quả so sánh"), node("p", "“" + query + "”"),
    node("small", (request.law || "Tất cả văn bản có chỉ mục") + " · Top-" + request.count));
  comparison.replaceChildren(intro, grid);
  const cards = modes.map(mode => {
    const card = node("article", null, "card comparison-mode");
    const state = node("p", "Đang chờ lượt", "comparison-status");
    state.setAttribute("role", "status");
    card.append(node("h3", labels[mode]), state);
    grid.append(card);
    return {mode, card, state};
  });
  for (const {mode, card, state} of cards) {
    if (id !== comparisonGeneration) return;
    const backend = mode === "reserve" ? "hybrid_rerank" : mode;
    if (modeStatus[backend]?.phase !== "ready") {
      state.dataset.phase = "unavailable";
      state.textContent = phases[modeStatus[backend]?.phase] || "Chưa khả dụng";
      textBlock(card, modeStatus[backend]?.message);
      continue;
    }
    state.textContent = "Đang tra cứu…";
    const start = performance.now();
    try {
      const data = await sendSearch(request, backend, mode === "reserve");
      if (id !== comparisonGeneration) return;
      const elapsed = performance.now() - start;
      state.dataset.phase = "done";
      state.textContent = "Đã chạy " + labels[data.evidence_rerank ? "reserve" : data.executed_mode] +
        " · " + data.results.length + "/" + request.count + " kết quả";
      textBlock(card, "Phản hồi " + formatTime(elapsed) +
        (Number.isFinite(data.search_ms) ? " · Truy vấn " + formatTime(data.search_ms) : ""));
      card.append(answerFor(data));
      if (data.results.length) section(card, "Xem thứ hạng từ API", place => {
        for (const hit of data.results) place.append(rankedCard(hit));
      });
    } catch (error) {
      if (id !== comparisonGeneration) return;
      state.dataset.phase = errorKind(error) === "timeout" ? "timeout" : "error";
      state.textContent = answerTitles[errorKind(error)] + " · " + error.message;
    }
  }
});

lawFilter.onchange = () => {
  for (const source of document.querySelectorAll("#source-list li")) {
    source.dataset.active = String(source.dataset.law === lawFilter.value);
  }
};

function showDevMetrics(evaluation) {
  if (!evaluation) return;
  const box = document.querySelector("#metrics");
  box.replaceChildren(node("p", "Dev54 · Số câu nhiều vế khớp đủ căn cứ đề xuất, chờ rà soát", "muted"));
  const wrap = node("div", null, "table-wrap");
  const table = node("table");
  const head = node("tr");
  for (const caption of ["Chế độ", "Trong Top-10", "Trên thẻ", "p95 HTTP gốc"]) {
    const th = node("th", caption);
    th.scope = "col";
    head.append(th);
  }
  table.append(head);
  const choices = {"A-bm25": "bm25", "A-dense": "dense", "A-hybrid": "hybrid",
    "A-reranker": "hybrid_rerank", "B-reranker": "reserve"};
  for (const [key, mode] of Object.entries(choices)) {
    const row = evaluation.profiles[key];
    if (!row) continue;
    const tr = node("tr");
    tr.append(node("td", labels[mode]), node("td", row.top10 + "/51"),
      node("td", row.cards + "/51"),
      node("td", Number.isFinite(row.p95_ms) ? formatTime(row.p95_ms) : "Chưa đo được"));
    table.append(tr);
  }
  wrap.append(table);
  box.append(wrap);
  textBlock(box, "Độ trễ của API gốc trên Dev54. Thẻ đo lại từ kết quả đã lưu. Cấu hình thử có thể dẫn thêm nguồn ngoài Top-10.");
}

async function init() {
  try {
    let status = await refreshStatus();
    while (!status.dataset_version && status.modes.bm25.phase === "loading") {
      await new Promise(resolve => setTimeout(resolve, 1500));
      status = await refreshStatus();
    }
    if (!status.dataset_version) throw Error(status.modes.bm25.message);
    const display = await call("/assets/display-data.json");
    const dataset = display.dataset;
    if (!["dataset_version", "index_version", "targets", "snapshot"].every(key => dataset[key] === status[key])) {
      throw Error("Danh mục chưa khớp cấu hình đang chạy.");
    }
    const allowed = new Set(dataset.filter_law_ids);
    document.querySelector("#snapshot").textContent = "Mốc dữ liệu " + dataset.snapshot.split("-").reverse().join("/") +
      " · " + dataset.targets + " bản ghi tra cứu";
    document.querySelector("#source-totals").textContent = dataset.sources.length + " nguồn trong danh mục · " +
      allowed.size + " nguồn có nội dung được lập chỉ mục";
    document.querySelector("#dataset-versions").textContent = dataset.dataset_version + " · " + dataset.index_version;
    const list = document.querySelector("#source-list");
    for (const source of dataset.sources) {
      lawTitles[source.law_id] = source.title;
      const entry = node("li");
      entry.dataset.law = source.law_id;
      entry.append(node("strong", source.title),
        node("small", source.law_id + " · " + (source.indexed ? source.indexed + " bản ghi" : "Chỉ có trong danh mục")));
      list.append(entry);
      if (allowed.has(source.law_id)) lawFilter.add(new Option(source.law_id, source.law_id));
    }
    document.querySelector("#source-filter").hidden = lawFilter.options.length <= 1;
    let evaluation = display.evaluation;
    if (evaluation && ["dataset_version", "index_version", "targets"].every(key => evaluation.binding[key] === dataset[key])) {
      showDevMetrics(evaluation);
    }
    if (Object.values(status.modes).some(entry => entry.phase === "loading")) {
      const timer = setInterval(async () => {
        try {
          const current = await refreshStatus();
          if (!Object.values(current.modes).some(entry => entry.phase === "loading")) clearInterval(timer);
        } catch (error) {
          clearInterval(timer);
          setNotice(error.message, true);
        }
      }, 1500);
    }
  } catch (error) {
    document.querySelector("#snapshot").textContent = "Chưa xác nhận được mốc dữ liệu của demo.";
    document.querySelector("#source-totals").textContent = error.message;
  }
}
void init();
