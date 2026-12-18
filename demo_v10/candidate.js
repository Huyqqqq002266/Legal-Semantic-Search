"use strict";

const form = document.querySelector("#search-form");
const queryBox = document.querySelector("#query");
const results = document.querySelector("#results");
const notice = document.querySelector("#search-notice");
const topK = document.querySelector("#top-k");
const rankingOption = document.querySelector("#evidence-rerank");
const compareOption = document.querySelector("#compare-evidence-rerank");
const lawFilter = document.querySelector("#law-filter");
const recordTypeFilter = document.querySelector("#record-type-filter");
const comparison = document.querySelector("#comparison");
const compareForm = document.querySelector("#compare-form");
const compareQuery = document.querySelector("#compare-query");
const compareK = document.querySelector("#compare-k");
const labels = {
  bm25: "BM25 v10",
  dense: "Dense v10",
  hybrid: "Hybrid RRF v10",
  hybrid_rerank: "Hybrid + Reranker v10",
  reserve: "Hybrid + Reranker v10 · Đối chiếu căn cứ (pool 12+6)",
};
const phases = {ready: "Sẵn sàng", loading: "Đang nạp…", disabled: "Chưa khả dụng"};
const formatTime = ms => ms < 1000 ? ms.toFixed(1) + " ms" : (ms / 1000).toFixed(2) + " s";
const lawTitles = {};
let modeStatus = {};

const VI_STOPWORDS = new Set([
  "là", "của", "và", "bị", "ra", "sao", "thế", "nào", "như", "khi",
  "có", "được", "với", "trong", "cho", "về", "các", "một", "những",
  "tại", "theo", "nếu", "thì", "bao", "nhiêu", "mấy",
]);
const VI_STOPWORDS_FOLDED = new Set([
  "la", "cua", "va", "bi", "ra", "sao", "the", "nao", "nhu", "khi",
  "co", "duoc", "voi", "trong", "cho", "ve", "cac", "mot", "nhung",
  "tai", "theo", "neu", "thi", "bao", "nhieu",
]);
const GENERIC_SINGLE_WORDS = new Set([
  "xe", "đi", "bị", "lái", "độ", "mức", "loại",
]);
const GENERIC_SINGLE_WORDS_FOLDED = new Set([
  "xe", "di", "bi", "lai", "do", "muc", "loai",
]);

function node(tag, text, className) {
  const elem = document.createElement(tag);
  if (text !== undefined && text !== null && text !== "") elem.textContent = text;
  if (className) elem.className = className;
  return elem;
}

function setNotice(text, error = false) {
  notice.hidden = !text;
  notice.dataset.tone = error ? "error" : "info";
  notice.textContent = text || "";
}

async function call(url, body) {
  const options = body === undefined
    ? {}
    : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)};
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const label = labels[data.detail?.mode] || "Yêu cầu";
    const code = data.detail?.code ? `[${data.detail.code}] ` : "";
    const message = data.detail?.message || (typeof data.detail === "string" ? data.detail : null);
    const prefix = response.status === 504 ? label + " đã hết thời gian chờ. "
      : response.status === 503 ? label + " chưa khả dụng. " : "";
    const error = new Error((code + prefix + (message || "")).trim() || ("HTTP " + response.status));
    error.status = response.status;
    error.code = data.detail?.code || null;
    throw error;
  }
  if (!data || typeof data !== "object") throw new Error("Phản hồi không hợp lệ.");
  return data;
}

function ensureSelectedMode() {
  const checked = form.querySelector("input[name=mode]:checked");
  if (checked && !checked.disabled) return;
  const fallback = ["hybrid_rerank", "hybrid", "dense", "bm25"].find(
    m => modeStatus[m]?.phase === "ready"
  );
  if (fallback) {
    form.querySelector(`input[name="mode"][value="${fallback}"]`).checked = true;
  }
}

async function refreshStatus() {
  const data = await call("/api/status");
  modeStatus = data.modes;
  for (const [mode, entry] of Object.entries(data.modes)) {
    const elem = document.querySelector("#" + mode + "-status");
    const radio = form.querySelector(`input[name="mode"][value="${mode}"]`);
    radio.disabled = entry.phase !== "ready";
    elem.dataset.phase = entry.phase;
    elem.textContent = (phases[entry.phase] || entry.phase) + (entry.load_ms == null ? "" : " · Nạp " + formatTime(entry.load_ms));
    elem.title = entry.message || "";
  }
  ensureSelectedMode();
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

function renderTemporalWarning(parent, detail) {
  const split = detail.temporal_split_note;
  const flag = detail.snapshot_warning_flag;
  const note = detail.snapshot_warning_note;
  if (!split && !flag && !note) return;

  const box = node("aside", null, "temporal-warning");
  box.setAttribute("role", "note");
  box.append(node("h4", "Cảnh báo phân tách thời kỳ hiệu lực · Snapshot 2025-01-01"));
  if (note) textBlock(box, note);

  if (split) {
    const windows = split.form_windows || [];
    if (windows.length) {
      const list = node("ul");
      for (const w of windows) {
        const status = w.applies_at_snapshot
          ? `Đang áp dụng tại snapshot 2025-01-01 (đến hết ${w.effective_through || "31/12/2025"})`
          : `Chưa áp dụng tại snapshot 2025-01-01 (Mẫu 02 áp dụng từ ${w.effective_from || "2026-01-01"})`;
        list.append(node("li", `Mẫu ${w.form}: ${status}`));
      }
      box.append(list);
    } else if (split.forms || split.excluded_forms) {
      const list = node("ul");
      if (split.forms?.length) {
        list.append(node("li", `Phần đang áp dụng tại 2025-01-01: Mẫu ${split.forms.join(", ")} (đến hết ${split.effective_through || "2025-12-31"})`));
      }
      if (split.excluded_forms?.length) {
        list.append(node("li", `Phần tách ngoài snapshot: Mẫu ${split.excluded_forms.join(", ")} (áp dụng từ ${split.excluded_form_effective_from || "2026-01-01"})`));
      }
      box.append(list);
    }
    if (split.basis?.length) {
      box.append(node("p", "Căn cứ đối chiếu: " + split.basis.join(" · "), "muted"));
    }
    const textOriginal = detail.text_original || detail.record?.text_original || "";
    if (Array.isArray(split.segments) && split.segments.length && textOriginal) {
      for (const seg of split.segments) {
        const sliceText = textOriginal.slice(seg.char_start, seg.char_end);
        const segBox = node("div", null, "temporal-segment");
        segBox.dataset.applies = String(Boolean(seg.applies_at_snapshot));
        const label = seg.applies_at_snapshot
          ? `Áp dụng tại snapshot 2025-01-01 (Mẫu ${(seg.forms || []).join("/")})`
          : `Ngoài snapshot · Áp dụng từ ${seg.effective_from || "2026-01-01"} (Mẫu ${(seg.forms || []).join("/")})`;
        segBox.append(node("strong", label));
        textBlock(segBox, sliceText);
        box.append(segBox);
      }
    }
  }
  parent.append(box);
}

function tableForNormalized(tableView, rawRecord) {
  const wrap = node("div", null, "table-wrap");
  const table = node("table");
  const gridRows = tableView?.grid_rows || [];

  if (gridRows.length) {
    const coveredSlots = new Set();
    const headerRowCount = tableView.header_row_count || 0;
    const thead = headerRowCount > 0 ? node("thead") : null;
    const tbody = node("tbody");

    gridRows.forEach((rowCells, rIdx) => {
      const tr = node("tr");
      rowCells.forEach(cellData => {
        const slotKey = `${cellData.row}:${cellData.column}`;
        if (coveredSlots.has(slotKey)) return;
        const isHeader = rIdx < headerRowCount || cellData.is_header;
        const td = node(isHeader ? "th" : "td", cellData.text ?? "");
        const rSpan = cellData.row_span || 1;
        const cSpan = cellData.col_span || 1;
        if (rSpan > 1) td.rowSpan = rSpan;
        if (cSpan > 1) td.colSpan = cSpan;
        for (let dr = 0; dr < rSpan; dr++) {
          for (let dc = 0; dc < cSpan; dc++) {
            if (dr || dc) coveredSlots.add(`${cellData.row + dr}:${cellData.column + dc}`);
          }
        }
        if (isHeader) td.scope = "col";
        if (cellData.cell_id) td.dataset.cellId = cellData.cell_id;
        tr.append(td);
      });
      if (rIdx < headerRowCount && thead) thead.append(tr);
      else tbody.append(tr);
    });
    if (thead) table.append(thead);
    table.append(tbody);
    wrap.append(table);
    return wrap;
  }

  const cells = rawRecord?.cells || [];
  if (!cells.length) return wrap;
  const groups = new Map();
  const columns = [...new Set(cells.map(c => c.column))].sort((a, b) => a - b);
  const rawRows = Array.isArray(rawRecord.rows) ? rawRecord.rows : [];
  const firstDataRow = rawRows.length ? Math.min(...rawRows.map(r => r.row)) : 1;
  const coveredSlots = new Set();
  for (const cell of cells) {
    if (!groups.has(cell.row)) groups.set(cell.row, new Map());
    groups.get(cell.row).set(cell.column, cell);
  }
  for (const [row, rowMap] of [...groups].sort(([a], [b]) => a - b)) {
    const tr = node("tr");
    for (const column of columns) {
      const value = rowMap.get(column);
      if (!value) {
        if (!coveredSlots.has(row + ":" + column)) tr.append(node(row < firstDataRow ? "th" : "td", ""));
        continue;
      }
      const cell = node(row < firstDataRow ? "th" : "td", value.text);
      cell.colSpan = value.col_span || 1;
      cell.rowSpan = value.row_span || 1;
      for (let dr = 0; dr < cell.rowSpan; dr++) {
        for (let dc = 0; dc < cell.colSpan; dc++) {
          if (dr || dc) coveredSlots.add((row + dr) + ":" + (column + dc));
        }
      }
      if (cell.tagName === "TH") cell.scope = "col";
      tr.append(cell);
    }
    table.append(tr);
  }
  wrap.append(table);
  return wrap;
}

function renderSignImages(parent, images) {
  for (const img of images || []) {
    const fig = node("figure", null, "sign-figure");
    const imageEl = document.createElement("img");
    imageEl.src = img.image_url;
    imageEl.alt = img.caption || ("Hình biển báo " + (img.figure_code || ""));
    imageEl.loading = "lazy";
    fig.append(imageEl);
    const locatorParts = [];
    if (img.caption) locatorParts.push(img.caption);
    if (img.gazette_part != null || img.pdf_page != null) {
      locatorParts.push(`Công báo Phần ${img.gazette_part ?? "?"} · Trang PDF ${img.pdf_page ?? "?"}`);
    }
    if (img.image_sha256) locatorParts.push("SHA-256: " + img.image_sha256);
    fig.append(node("figcaption", locatorParts.join(" · ")));
    parent.append(fig);
  }
}

function renderSignCard(parent, detail) {
  const signView = detail.sign_view || {};
  const record = detail.record || {};
  const box = node("div", null, "sign-card");
  const codes = signView.sign_codes?.length ? signView.sign_codes : (record.sign_codes || []);
  const names = signView.sign_names?.length ? signView.sign_names : (record.sign_names || []);
  if (codes.length) {
    const row = node("div", null, "sign-codes");
    for (const code of codes) row.append(node("span", code, "sign-code-badge"));
    box.append(row);
  }
  for (const name of names) textBlock(box, name);
  const heading = [signView.annex || record.annex, signView.group_heading || record.group_heading, signView.heading_text || record.heading_text].filter(Boolean).join(" · ");
  if (heading) box.append(node("p", heading, "muted"));

  renderSignImages(box, detail.linked_images || []);
  textBlock(box, detail.text_original || record.text_original);
  parent.append(box);
}

function renderTableDetail(parent, detail) {
  const tableView = detail.table_view || {};
  const record = detail.record || {};
  if (tableView.units_detected?.length) {
    parent.append(node("p", "Đơn vị / thuộc tính: " + tableView.units_detected.join(" · "), "muted"));
  }
  parent.append(tableForNormalized(tableView, record));
  if (tableView.conditions_and_notes?.length) {
    parent.append(node("h4", "Ghi chú & điều kiện trích xuất"));
    for (const line of tableView.conditions_and_notes) textBlock(parent, line);
  }
  if (record.source_original || tableView.source_original) {
    parent.append(node("h4", "Điều kiện trong nguồn"));
    textBlock(parent, record.source_original || tableView.source_original);
  }
}

function renderAnnexDetail(parent, detail) {
  const annexView = detail.annex_view || {};
  const record = detail.record || {};
  const meta = node("div", null, "annex-meta");
  const parts = [
    annexView.annex_marker && ("Phụ lục: " + annexView.annex_marker),
    annexView.rule_category && ("Nhóm quy tắc: " + annexView.rule_category),
    annexView.pages?.length && ("Trang PDF: " + annexView.pages.join(", ")),
  ].filter(Boolean);
  if (parts.length) meta.append(node("strong", parts.join(" · ")));
  if (annexView.title || record.title) textBlock(meta, annexView.title || record.title);
  parent.append(meta);
  textBlock(parent, detail.text_original || record.text_original);
}

function sourcesFor(detail) {
  const record = detail.record || {};
  const sources = [...(detail.source_proofs || [])];
  const required = detail.required_read || {unit_reads: [], supporting_records: []};
  for (const read of required.unit_reads || []) {
    if (Array.isArray(read.source_proofs)) sources.push(...read.source_proofs);
  }
  for (const sup of required.supporting_records || []) {
    if (Array.isArray(sup.source_proofs)) sources.push(...sup.source_proofs);
  }
  if (detail.record_type === "table-retrieval.v1") {
    const rawProof = record.source_proof;
    if (rawProof) {
      sources.push(...(typeof rawProof === "string" ? JSON.parse(rawProof) : rawProof));
    }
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
  const record = detail.record || {};
  const law = detail.membership?.law_id || detail.law_id || record.law_id || hit?.law_id;
  const citation = hit?.citation_path || detail.membership?.citation_path || detail.citation_path ||
    record.citation_path || record.source_record?.citation_path;

  renderTemporalWarning(target, detail);

  target.append(node("h4", "Nguyên văn"));
  if (detail.record_type === "qcvn-sign-entry.v1") {
    renderSignCard(target, detail);
  } else if (detail.record_type === "table-retrieval.v1") {
    renderTableDetail(target, detail);
  } else if (detail.record_type === "annex-structured-rule.v1") {
    renderAnnexDetail(target, detail);
  } else {
    textBlock(
      target,
      detail.text_original || record.text_original || record.source_original || record.source_record?.text_original
    );
  }

  section(target, "Ngữ cảnh từ nguồn", place => {
    const contexts = detail.contexts?.length ? detail.contexts : (record.contexts || []);
    if (!contexts.length) {
      textBlock(
        place,
        record.context_text || record.source_record?.context_text || "Không có mục ngữ cảnh riêng."
      );
    }
    for (const ctx of contexts) {
      textBlock(place, ctx.text_original || ctx.title || "");
    }
  });

  const required = detail.required_read || {unit_reads: [], supporting_records: []};
  const unitReads = required.unit_reads || [];
  if (unitReads.length) {
    section(target, "Bắt buộc đọc kèm · " + unitReads.length + " đơn vị phụ thuộc", place => {
      for (const entry of unitReads) {
        const unit = entry.unit || {};
        place.append(node("h4", unit.citation_path || unit.canonical_path || entry.unit_id));
        textBlock(place, unit.title);
        textBlock(place, unit.text_original);
      }
    });
  }

  const sources = sourcesFor(detail);
  section(target, "Nguồn và vị trí", place => {
    textBlock(place, [lawTitles[law], citation || law].filter(Boolean).join(" · "));
    const actionBar = node("div", null, "action-row");
    copyCitation(actionBar, citation || law);
    place.append(actionBar);
    const links = envelope.source_links || [];
    if (!links.length) textBlock(place, "Chưa có liên kết vị trí nguồn cho mục này.");
    appendProofLinks(place, links.filter(link => !link.use.startsWith("dependency:")));
    const dependencies = links.filter(link => link.use.startsWith("dependency:"));
    if (dependencies.length) section(place, "Vị trí nguồn của mục đọc kèm", box => appendProofLinks(box, dependencies));
  }, true);

  section(target, "Chi tiết kỹ thuật", place => {
    const badges = node("div", null, "tech-badges");
    const techItems = [
      "record_id: " + detail.record_id,
      detail.record_type,
      detail.source_id,
      "experimental=" + detail.experimental,
      "release_eligible=" + detail.release_eligible,
      "applicability=" + detail.applicability,
    ];
    if (hit && Number.isFinite(hit.score)) {
      techItems.push(`score=${hit.score.toFixed(4)} (${hit.score_type})`);
    }
    for (const label of techItems) badges.append(node("span", label, "tech-badge"));
    place.append(badges);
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
  const open = node("button", label, "btn-reader");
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

const statusBadgeLabels = {
  answer: "Đối chiếu đầy đủ",
  partial: "Một phần căn cứ",
  related: "Đối chiếu trực tiếp",
  empty: "Không khớp",
  outside: "Ngoài phạm vi",
  clarify: "Cần làm rõ điều kiện",
  loading: "Đang xử lý",
  timeout: "Hết thời gian",
  unavailable: "Chưa sẵn sàng",
  error: "Lỗi tra cứu",
};

function panel(kind, message) {
  const box = node("article", null, "card top-answer");
  box.dataset.kind = kind;
  const bar = node("div", null, "answer-status-bar");
  const heading = node("h3", answerTitles[kind], "answer-status-heading");
  const badge = node("span", statusBadgeLabels[kind] || kind, "status-badge");
  bar.append(heading, badge);
  box.append(bar);
  if (message) box.append(node("p", message, "answer-lead"));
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

const GENERAL_RELATED_MESSAGE =
  "Tra cứu ngữ nghĩa tổng quát — đối chiếu trực tiếp các điều khoản khớp nhất bên dưới và bấm Đọc căn cứ để xem nguyên văn.";

function foldVi(value) {
  return String(value || "")
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d");
}

function hasViDiacritics(value) {
  const s = String(value || "");
  return /[\u0300-\u036f]/.test(s.normalize("NFD")) || /[đĐ]/.test(s);
}

function buildExactIndex(text) {
  let normalized = "";
  const origStart = [];
  const origEnd = [];
  const combiningRe = /^[\u0300-\u036f]$/;
  for (let i = 0; i < text.length; ) {
    const cp = text.codePointAt(i);
    const charLen = cp > 0xffff ? 2 : 1;
    const ch = text.slice(i, i + charLen);
    if (combiningRe.test(ch) && origEnd.length > 0) {
      const prevStart = origStart[origStart.length - 1];
      const cluster = text.slice(prevStart, i + charLen).normalize("NFC").toLowerCase();
      while (origStart.length > 0 && origStart[origStart.length - 1] === prevStart) {
        origStart.pop();
        origEnd.pop();
        normalized = normalized.slice(0, -1);
      }
      for (let k = 0; k < cluster.length; k++) {
        normalized += cluster[k];
        origStart.push(prevStart);
        origEnd.push(i + charLen);
      }
    } else {
      const norm = ch.normalize("NFC").toLowerCase();
      for (let k = 0; k < norm.length; k++) {
        normalized += norm[k];
        origStart.push(i);
        origEnd.push(i + charLen);
      }
    }
    i += charLen;
  }
  return {text: normalized, origStart, origEnd};
}

function buildFoldedIndex(text) {
  let folded = "";
  const origStart = [];
  const origEnd = [];
  for (let i = 0; i < text.length; ) {
    const cp = text.codePointAt(i);
    const charLen = cp > 0xffff ? 2 : 1;
    const rawChar = text.slice(i, i + charLen);
    const norm = rawChar
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[đĐ]/g, "d")
      .toLowerCase();
    if (norm.length === 0) {
      if (origEnd.length > 0) origEnd[origEnd.length - 1] = i + charLen;
    } else {
      for (let k = 0; k < norm.length; k++) {
        folded += norm[k];
        origStart.push(i);
        origEnd.push(i + charLen);
      }
    }
    i += charLen;
  }
  return {text: folded, origStart, origEnd};
}

function extractHighlightTerms(query) {
  const normalized = String(query || "").normalize("NFC").trim();
  if (!normalized) return {exactMode: true, terms: []};
  const exactMode = hasViDiacritics(normalized);
  const edgePunctRe = /^[.,;:!?()[\]{}"'“”‘’/\\\-–—…]+|[.,;:!?()[\]{}"'“”‘’/\\\-–—…]+$/g;
  const endBreakRe = /[.,;:!?()[\]{}"'“”‘’…]+$/;
  const rawParts = normalized.split(/\s+/);
  const runs = [];
  let currentRun = [];

  for (const part of rawParts) {
    const endsBreak = endBreakRe.test(part);
    const clean = part.replace(edgePunctRe, "");
    const cleanLower = clean.toLowerCase();
    const isStop = !clean || (exactMode ? VI_STOPWORDS.has(cleanLower) : VI_STOPWORDS_FOLDED.has(foldVi(clean)));
    if (isStop) {
      if (currentRun.length) {
        runs.push(currentRun);
        currentRun = [];
      }
      continue;
    }
    currentRun.push(clean);
    if (endsBreak) {
      runs.push(currentRun);
      currentRun = [];
    }
  }
  if (currentRun.length) runs.push(currentRun);

  const termMap = new Map();
  const isCodeOrNumber = token => /^[a-z]\.\d+[a-z0-9]*$/i.test(token) || /^\d{2,}$/.test(token);
  const normalizeTerm = value => exactMode ? value.normalize("NFC").toLowerCase() : foldVi(value);

  for (const run of runs) {
    for (let n = Math.min(3, run.length); n >= 2; n--) {
      for (let i = 0; i <= run.length - n; i++) {
        const phrase = normalizeTerm(run.slice(i, i + n).join(" ").replace(/\s+/g, " "));
        if (phrase.length >= 3) termMap.set(phrase, true);
      }
    }
    for (const token of run) {
      const term = normalizeTerm(token);
      const isCode = isCodeOrNumber(token);
      const isGeneric = exactMode
        ? GENERIC_SINGLE_WORDS.has(term)
        : GENERIC_SINGLE_WORDS_FOLDED.has(term);
      if (isCode || (!isGeneric && term.length >= 2)) {
        if (!termMap.has(term)) termMap.set(term, false);
      }
    }
  }

  const terms = [...termMap.entries()]
    .map(([term, isPhrase]) => ({term, isPhrase}))
    .sort((a, b) => (b.isPhrase ? 1 : 0) - (a.isPhrase ? 1 : 0) || b.term.length - a.term.length || a.term.localeCompare(b.term))
    .slice(0, 64);

  return {exactMode, terms};
}

function renderHighlightedSnippet(text, query) {
  const frag = document.createDocumentFragment();
  const raw = String(text || "");
  if (!raw) return frag;
  const {exactMode, terms} = extractHighlightTerms(query);
  if (!terms.length) {
    frag.append(document.createTextNode(raw));
    return frag;
  }

  const {text: haystack, origStart, origEnd} = exactMode ? buildExactIndex(raw) : buildFoldedIndex(raw);
  const isWordChar = ch => /[a-z0-9]/.test(foldVi(ch));
  const candidates = [];

  for (const {term, isPhrase} of terms) {
    let from = 0;
    while (from <= haystack.length - term.length) {
      const idx = haystack.indexOf(term, from);
      if (idx === -1) break;
      const endIdx = idx + term.length;
      const leftOk = idx === 0 || !isWordChar(haystack[idx - 1]);
      const rightOk = endIdx === haystack.length || !isWordChar(haystack[endIdx]);
      if (leftOk && rightOk) {
        candidates.push({
          start: origStart[idx],
          end: origEnd[endIdx - 1],
          isPhrase,
          weight: term.length,
        });
      }
      from = idx + 1;
    }
  }

  if (!candidates.length) {
    frag.append(document.createTextNode(raw));
    return frag;
  }

  candidates.sort((a, b) =>
    (b.isPhrase ? 1 : 0) - (a.isPhrase ? 1 : 0) ||
    b.weight - a.weight ||
    (b.end - b.start) - (a.end - a.start) ||
    a.start - b.start
  );
  const accepted = [];
  for (const cand of candidates) {
    const overlaps = accepted.some(sel => !(cand.end <= sel.start || cand.start >= sel.end));
    if (!overlaps) accepted.push(cand);
  }
  accepted.sort((a, b) => a.start - b.start);

  let cursor = 0;
  for (const span of accepted) {
    if (span.start > cursor) {
      frag.append(document.createTextNode(raw.slice(cursor, span.start)));
    }
    const mark = document.createElement("mark");
    mark.className = "hl-match";
    mark.append(document.createTextNode(raw.slice(span.start, span.end)));
    frag.append(mark);
    cursor = span.end;
  }
  if (cursor < raw.length) {
    frag.append(document.createTextNode(raw.slice(cursor)));
  }
  return frag;
}

function snippetText(rawText, maxLen = 280) {
  const clean = String(rawText || "").replace(/\s+/g, " ").trim();
  if (!clean || clean.length <= maxLen) return clean;
  const cut = clean.slice(0, maxLen);
  const spaceIdx = cut.lastIndexOf(" ");
  return (spaceIdx > maxLen * 0.6 ? cut.slice(0, spaceIdx) : cut).trim() + "…";
}

function signCodesMatchQuery(codes, query) {
  const foldedQuery = foldVi(query);
  return (codes || []).filter(code => {
    const escaped = foldVi(code).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp(`(?<![a-z0-9])${escaped}(?![a-z0-9])`).test(foldedQuery);
  });
}

function answerFor(data) {
  const answer = data.answer;
  const kinds = {full: "answer", partial: "partial", related: "related", clarify: "clarify", no_matches: "empty"};
  const status = answer?.status || "related";
  const hasMissing = Boolean(answer?.missing?.length);
  const hasExcerpts = Boolean(answer?.excerpts?.length);
  let message = answer?.message;
  if (
    status === "related" &&
    !hasMissing &&
    !hasExcerpts &&
    (!message || message.startsWith("Chưa ghép đủ căn cứ trực tiếp"))
  ) {
    message = GENERAL_RELATED_MESSAGE;
  }
  const box = panel(kinds[status] || "related", message);
  if (data.answer_enrichment) {
    box.append(node(
      "p",
      "Thẻ trả lời có thể lấy thêm căn cứ bằng truy hồi từng vế hoặc dẫn chiếu trong nguồn. Danh sách xếp hạng bên dưới vẫn là kết quả gốc của chế độ; căn cứ ngoài Top-K được ghi riêng.",
      "muted"
    ));
  }
  if (hasExcerpts) box.append(node("p", "Trích đoạn đề xuất · Chờ rà soát", "answer-section-label"));
  for (const item of answer?.excerpts || []) {
    const place = node("section", null, "answer-body");
    const origin = item.rank ? "Hạng " + item.rank : "Bổ sung ngoài Top-" + data.top_k;
    const reading = item.role?.startsWith("dependency:") ? " · Mục đọc kèm" : "";
    place.append(
      node("h4", item.facet),
      node("p", item.citation_path + " · " + origin + reading, "citation"),
      node("blockquote", item.excerpt)
    );
    const matchedHit = data.results.concat(data.evidence_pool || []).find(h => h.record_id === item.record_id) || {record_id: item.record_id, citation_path: item.citation_path};
    if (matchedHit.record_type === "qcvn-sign-entry.v1" && matchedHit.linked_images?.length) {
      renderSignImages(place, matchedHit.linked_images);
    }
    appendProofLinks(place, item.sources || [item.source]);
    const actionBar = node("div", null, "action-row");
    copyCitation(actionBar, item.citation_path);
    appendReader(actionBar, matchedHit);
    place.append(actionBar);
    const readerDetail = actionBar.querySelector(".detail");
    if (readerDetail) place.append(readerDetail);
    box.append(place);
  }
  const topHit = data.results?.[0];
  if (!hasExcerpts && topHit?.record_type === "qcvn-sign-entry.v1" && data.query) {
    const signSlot = node("div", null, "qcvn-direct-slot");
    box.append(signSlot);
    void readRecord(topHit.record_id).then(envelope => {
      const detail = envelope.dataset_response || {};
      const signView = detail.sign_view || {};
      const record = detail.record || {};
      const codes = signView.sign_codes?.length ? signView.sign_codes : (record.sign_codes || []);
      const matched = signCodesMatchQuery(codes, data.query);
      if (!matched.length) return;
      box.dataset.kind = "answer";
      const h3 = box.querySelector("h3");
      if (h3) h3.textContent = answerTitles.answer;
      const badge = box.querySelector(".status-badge");
      if (badge) badge.textContent = statusBadgeLabels.answer;
      const msgElem = box.querySelector(".answer-lead");
      if (msgElem) msgElem.textContent = "Đã đối chiếu trực tiếp quy chuẩn biển báo theo mã được hỏi.";
      const place = node("section", null, "answer-body");
      place.append(
        node("h4", "Biển báo / báo hiệu " + matched[0]),
        node("p", topHit.citation_path + " · Hạng 1", "citation"),
        node("blockquote", detail.text_original || record.text_original || "")
      );
      renderSignImages(place, detail.linked_images?.length ? detail.linked_images : (topHit.linked_images || []));
      if (envelope.source_links?.length) appendProofLinks(place, envelope.source_links);
      const actionBar = node("div", null, "action-row");
      copyCitation(actionBar, topHit.citation_path);
      appendReader(actionBar, topHit);
      place.append(actionBar);
      const readerDetail = actionBar.querySelector(".detail");
      if (readerDetail) place.append(readerDetail);
      signSlot.replaceChildren(place);
    }).catch(() => {});
  }
  if (answer?.missing.length) textBlock(box, "Còn thiếu · " + answer.missing.join(", "));
  return box;
}

function renderResults(data, request, rendered, elapsed) {
  const title = node("div", null, "results-heading");
  title.append(node("h2", "Kết quả tra cứu"), node("p", "“" + request.query + "”"));
  const scope = [request.law || "Tất cả văn bản", request.recordType || "Tất cả loại bản ghi"].join(" · ");
  const metaBar = node("div", null, "results-meta-bar");
  metaBar.append(
    node("span", labels[data.evidence_rerank ? "reserve" : data.executed_mode], "meta-pill"),
    node("span", scope, "meta-pill"),
    node("span", `${data.results.length}/${request.count} kết quả`, "meta-pill"),
    node("span", `Phản hồi ${formatTime(elapsed)} · Truy vấn ${formatTime(data.search_ms)}`, "meta-pill")
  );
  title.append(metaBar);
  rendered.replaceChildren(title, answerFor(data));
  if (!data.results.length) return;
  const listHeading = node("div", null, "results-heading");
  listHeading.append(node("h2", "Danh sách theo thứ hạng"));
  rendered.append(listHeading);
  for (const hit of data.results) rendered.append(rankedCard(hit, request.query));
}

function rankedCard(hit, query = "") {
  const card = node("article", null, "card result");
  card.dataset.recordId = hit.record_id;
  const heading = node("div", null, "result-heading");
  const rankBadge = node("span", "Hạng " + hit.rank, "rank");
  if (hit.rank <= 3) rankBadge.dataset.top = "true";
  heading.append(rankBadge);
  heading.append(node("p", hit.citation_path, "citation-title"));

  const badges = node("div", null, "result-badges");
  if (hit.record_type) badges.append(node("span", hit.record_type, "type-pill"));
  if (hit.has_temporal_split || hit.snapshot_warning_flag) {
    badges.append(node("span", "Cảnh báo thời kỳ · Mẫu 02 (2026-01-01)", "warn-pill"));
  }
  if (badges.childNodes.length) heading.append(badges);
  card.append(heading);

  if (hit.linked_images?.length) {
    const thumbRow = node("div", null, "sign-thumb");
    const firstImg = hit.linked_images[0];
    const imgEl = document.createElement("img");
    imgEl.src = firstImg.image_url;
    imgEl.alt = firstImg.caption || "Ảnh biển báo";
    imgEl.loading = "lazy";
    thumbRow.append(imgEl, node("small", [firstImg.caption, firstImg.pdf_page ? `Trang Công báo PDF ${firstImg.pdf_page}` : null].filter(Boolean).join(" · "), "muted"));
    card.append(thumbRow);
  }

  const previewBox = node("div", null, "evidence-preview");
  previewBox.append(node("p", "Đang tải trích đoạn nguyên văn…", "muted"));
  card.append(previewBox);
  void readRecord(hit.record_id).then(envelope => {
    const detail = envelope.dataset_response || {};
    const rawText = detail.text_original || detail.record?.text_original || detail.record?.source_original || "";
    const snippet = snippetText(rawText, 280);
    if (snippet) {
      const p = node("p");
      p.append(renderHighlightedSnippet(snippet, query));
      previewBox.replaceChildren(p);
    } else {
      previewBox.replaceChildren();
    }
  }).catch(() => {
    previewBox.replaceChildren();
  });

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
      for (const reason of hit.match_reasons || []) textBlock(place, reasons[reason] || reason);
      for (const link of hit.match_proof || []) publicLink(place, "Mở đoạn dùng để đối chiếu", link.href);
    });
  }
  appendReader(card, hit);
  return card;
}

function loadingPhaseText(mode, reserve, elapsedSec) {
  const secStr = elapsedSec.toFixed(1) + "s";
  if (mode === "hybrid_rerank" || mode === "reserve") {
    if (elapsedSec < 0.7) {
      return `Đang truy hồi song song BM25 & Dense BGE-M3... ${secStr}`;
    }
    return (reserve || mode === "reserve")
      ? `Đang chấm lại & mở rộng đối chiếu căn cứ bằng Cross-Encoder... ${secStr}`
      : `Đang chấm lại bằng Cross-Encoder... ${secStr}`;
  }
  if (mode === "dense") return `Đang mã hóa ngữ nghĩa BGE-M3 & tìm kiếm vector... ${secStr}`;
  if (mode === "hybrid") return `Đang kết hợp BM25 & Dense bằng RRF... ${secStr}`;
  return `Đang tra cứu chỉ mục từ khóa BM25... ${secStr}`;
}

function renderLoadingPanel(container, query, mode, reserve) {
  const box = node("article", null, "card top-answer loading-panel");
  box.dataset.kind = "loading";

  const header = node("div", null, "loading-header");
  const titleWrap = node("div", null, "loading-title-wrap");
  titleWrap.append(
    node("span", null, "spinner-ring"),
    node("h3", "Đang tra cứu · " + (labels[reserve ? "reserve" : mode] || mode), "answer-status-heading")
  );
  titleWrap.firstChild.setAttribute("aria-hidden", "true");
  const timerPill = node("span", "0.0s", "live-timer-pill");
  header.append(titleWrap, timerPill);

  const qLine = node("p", "“" + query + "”", "loading-query");
  const track = node("div", null, "loading-progress-track");
  const bar = node("div", null, "loading-progress-bar");
  track.append(bar);
  const phaseLine = node("p", loadingPhaseText(mode, reserve, 0), "loading-phase");
  phaseLine.setAttribute("role", "status");

  box.append(header, qLine, track, phaseLine);

  const skel1 = node("div", null, "skeleton-card");
  skel1.setAttribute("aria-hidden", "true");
  skel1.append(node("div", null, "skeleton-line short"), node("div", null, "skeleton-line medium"), node("div", null, "skeleton-line"));

  const skel2 = node("div", null, "skeleton-card");
  skel2.setAttribute("aria-hidden", "true");
  skel2.append(node("div", null, "skeleton-line short"), node("div", null, "skeleton-line medium"));

  container.replaceChildren(box, skel1, skel2);

  const startedAt = performance.now();
  const timerId = setInterval(() => {
    const elapsedSec = (performance.now() - startedAt) / 1000;
    timerPill.textContent = elapsedSec.toFixed(1) + "s";
    phaseLine.textContent = loadingPhaseText(mode, reserve, elapsedSec);
  }, 100);

  return () => clearInterval(timerId);
}

const getMode = () => form.querySelector("input[name=mode]:checked").value;
form.addEventListener("change", () => {
  rankingOption.disabled = getMode() !== "hybrid_rerank" || modeStatus.hybrid_rerank?.phase !== "ready";
  if (rankingOption.disabled) rankingOption.checked = false;
});
const activeScope = () => document.querySelector("#source-filter").hidden ? null : lawFilter.value || null;
const activeType = () => document.querySelector("#type-filter").hidden ? null : recordTypeFilter.value || null;
const errorKind = error => error.status === 504 ? "timeout" : error.status === 503 ? "unavailable" : "error";
const sendSearch = (request, mode, reserve = request.reserve) => call("/api/search", {
  query: request.query,
  mode,
  top_k: request.count,
  law_id: request.law,
  record_type: request.recordType,
  evidence_rerank: reserve,
});

let searchGeneration = 0;
let pendingSearch;
let runningSearch = false;
let stopActiveLoading = null;

function clearActiveLoading() {
  if (stopActiveLoading) {
    stopActiveLoading();
    stopActiveLoading = null;
  }
}

async function searchLoop() {
  runningSearch = true;
  while (pendingSearch) {
    const request = pendingSearch;
    pendingSearch = null;
    const start = performance.now();
    try {
      if (modeStatus[request.mode]?.phase !== "ready") {
        clearActiveLoading();
        if (request.id === searchGeneration) {
          results.replaceChildren(panel("unavailable", modeStatus[request.mode]?.message || "Backend đang nạp."));
        }
        continue;
      }
      const data = await sendSearch(request, request.mode);
      clearActiveLoading();
      if (request.id === searchGeneration) renderResults(data, request, results, performance.now() - start);
    } catch (error) {
      clearActiveLoading();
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
  const mode = getMode();
  const reserve = mode === "hybrid_rerank" && rankingOption.checked;
  pendingSearch = {
    id: ++searchGeneration,
    query,
    mode,
    count: Number(topK.value),
    reserve,
    law: activeScope(),
    recordType: activeType(),
  };
  clearActiveLoading();
  stopActiveLoading = renderLoadingPanel(results, query, mode, reserve);
  results.setAttribute("aria-busy", "true");
  if (!runningSearch) void searchLoop();
});

queryBox.addEventListener("keydown", event => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    form.requestSubmit();
  }
});

compareQuery.addEventListener("keydown", event => {
  if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
    event.preventDefault();
    compareForm.requestSubmit();
  }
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
  const request = {query, count: Number(compareK.value), law: activeScope(), recordType: activeType()};
  const modes = ["bm25", "dense", "hybrid", "hybrid_rerank"];
  if (compareOption.checked) modes.push("reserve");
  const grid = node("div", null, "compare-grid");
  const intro = node("div", null, "results-heading");
  const metaBar = node("div", null, "results-meta-bar");
  metaBar.append(
    node("span", request.law || "Tất cả văn bản", "meta-pill"),
    node("span", request.recordType || "Tất cả loại", "meta-pill"),
    node("span", "Top-" + request.count, "meta-pill")
  );
  intro.append(
    node("h2", "Kết quả so sánh"),
    node("p", "“" + query + "”"),
    metaBar
  );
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
      state.textContent = (phases[modeStatus[backend]?.phase] || "Chưa khả dụng") + " · MODE_UNAVAILABLE (không fallback)";
      textBlock(card, modeStatus[backend]?.message);
      continue;
    }
    const start = performance.now();
    state.dataset.phase = "loading";
    state.textContent = loadingPhaseText(mode, mode === "reserve", 0);
    const compareTimer = setInterval(() => {
      if (id !== comparisonGeneration) {
        clearInterval(compareTimer);
        return;
      }
      state.textContent = loadingPhaseText(mode, mode === "reserve", (performance.now() - start) / 1000);
    }, 100);
    try {
      const data = await sendSearch(request, backend, mode === "reserve");
      clearInterval(compareTimer);
      if (id !== comparisonGeneration) return;
      const elapsed = performance.now() - start;
      state.dataset.phase = "done";
      state.textContent = "Đã chạy " + labels[data.evidence_rerank ? "reserve" : data.executed_mode] +
        " · " + data.results.length + "/" + request.count + " kết quả";
      textBlock(card, "Phản hồi " + formatTime(elapsed) +
        (Number.isFinite(data.search_ms) ? " · Truy vấn " + formatTime(data.search_ms) : ""));
      card.append(answerFor(data));
      if (data.results.length) {
        section(card, "Xem thứ hạng từ API", place => {
          for (const hit of data.results) place.append(rankedCard(hit, query));
        });
      }
    } catch (error) {
      clearInterval(compareTimer);
      if (id !== comparisonGeneration) return;
      state.dataset.phase = errorKind(error) === "timeout" ? "timeout" : errorKind(error) === "unavailable" ? "unavailable" : "error";
      state.textContent = answerTitles[errorKind(error)] + " · " + error.message;
    }
  }
});

lawFilter.onchange = () => {
  for (const source of document.querySelectorAll("#source-list li")) {
    source.dataset.active = String(source.dataset.law === lawFilter.value);
  }
};

async function init() {
  try {
    let status = await refreshStatus();
    while (!status.dataset_version && status.modes.bm25.phase === "loading") {
      await new Promise(resolve => setTimeout(resolve, 1500));
      status = await refreshStatus();
    }
    if (!status.dataset_version) throw Error(status.modes.bm25.message);
    const dataset = await call("/api/corpus");
    const allowed = new Set(dataset.filter_law_ids);
    document.querySelector("#snapshot").textContent =
      `v10-candidate.3 | ${dataset.targets.toLocaleString("vi-VN")} bản ghi | Snapshot ${dataset.snapshot} | experimental / ${dataset.applicability || "pending_review"}`;
    document.querySelector("#source-totals").textContent =
      `${dataset.sources.length} nguồn (SRC-001..SRC-007) · ${allowed.size} văn bản được lập chỉ mục`;
    document.querySelector("#dataset-versions").textContent =
      `${dataset.dataset_version} · ${dataset.index_version}`;

    const list = document.querySelector("#source-list");
    list.replaceChildren();
    for (const source of dataset.sources) {
      lawTitles[source.law_id] = source.title;
      const entry = node("li");
      entry.dataset.law = source.law_id;
      entry.append(
        node("strong", source.title),
        node("small", `${source.source_id} · ${source.law_id} · ${source.indexed} bản ghi`)
      );
      list.append(entry);
      if (allowed.has(source.law_id)) lawFilter.add(new Option(`${source.law_id} (${source.indexed})`, source.law_id));
    }
    document.querySelector("#source-filter").hidden = lawFilter.options.length <= 1;

    const recordCounts = dataset.record_counts || {};
    const typeLabels = dataset.record_type_labels || {};
    for (const rt of dataset.filter_record_types || []) {
      const cnt = recordCounts[rt] ?? 0;
      const label = `${typeLabels[rt] || rt} (${cnt})`;
      recordTypeFilter.add(new Option(label, rt));
    }
    document.querySelector("#type-filter").hidden = recordTypeFilter.options.length <= 1;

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
    document.querySelector("#snapshot").textContent = "Chưa xác nhận được mốc dữ liệu của demo v10.";
    document.querySelector("#source-totals").textContent = error.message;
  }
}
void init();
