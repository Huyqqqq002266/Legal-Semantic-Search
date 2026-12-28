"use strict";

const form = document.querySelector("#search-form");
const queryBox = document.querySelector("#query");
const results = document.querySelector("#results");
const notice = document.querySelector("#search-notice");
const topK = document.querySelector("#top-k");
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
let proofClusterSeq = 0;

function normalizeCompareText(value) {
  return String(value || "").normalize("NFC").replace(/\s+/g, " ").trim().toLowerCase();
}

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

function renderAnnexDetail(parent, detail, skipBody = false) {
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
  if (!skipBody) textBlock(parent, detail.text_original || record.text_original);
}

function sameLocator(a, b) {
  if (!a || !b) return false;
  const keys = ["format", "page_start", "page_end", "page", "xpath", "paragraph_index", "cell_id", "part"];
  return keys.every(key => (a[key] ?? null) === (b[key] ?? null));
}

function proofOrigin(entry) {
  return entry?.original_locator || entry || {};
}

function enrichSourceLinks(envelope) {
  const links = envelope?.source_links || [];
  const detail = envelope?.dataset_response || {};
  const proofs = detail.source_proofs || [];
  const record = detail.record || {};
  const cellProofs = [];
  if (detail.record_type === "table-retrieval.v1") {
    for (const cell of record.cells || []) {
      for (const sl of cell.source_slices || []) {
        cellProofs.push({
          cell_id: cell.cell_id,
          page: sl.locator?.page_start ?? sl.locator?.page ?? cell.page ?? null,
          quote: sl.quote || "",
        });
      }
    }
  }
  return links.map((link, idx) => {
    const direct = proofOrigin(proofs[idx]);
    let quote = link.quote || link.text || "";
    if (!quote) {
      if (
        direct &&
        (direct.use || "target") === (link.use || "target") &&
        (!link.locator || !direct.locator || sameLocator(direct.locator, link.locator))
      ) {
        quote = direct.quote || "";
      } else {
        const matched = proofs.find(p => {
          const orig = proofOrigin(p);
          return (orig.use || "target") === (link.use || "target") && sameLocator(orig.locator, link.locator);
        });
        if (matched) {
          quote = proofOrigin(matched).quote || "";
        } else if (link.use === "table_cell" && link.locator?.cell_id) {
          const page = link.locator.page_start ?? link.locator.page ?? null;
          const cellMatches = cellProofs.filter(
            cp => cp.cell_id === link.locator.cell_id && (page === null || cp.page === null || cp.page === page)
          );
          if (cellMatches.length) quote = cellMatches.map(cp => cp.quote).filter(Boolean).join(" ");
        }
      }
    }
    return {...link, quote};
  });
}

function isFullTextShownOutside(target, primaryText) {
  const norm = normalizeCompareText(primaryText);
  if (!norm) return false;
  const resultCard = target.closest(".result");
  const preview = resultCard?.querySelector(".evidence-preview");
  if (preview && preview.dataset.fullTextShown === "true" && normalizeCompareText(preview.textContent) === norm) {
    return true;
  }
  const answerBody = target.closest(".answer-body");
  const quoteEl = answerBody?.querySelector("blockquote");
  if (quoteEl && normalizeCompareText(quoteEl.textContent) === norm) {
    return true;
  }
  return false;
}

function contextRoleMeta(ctx, idx) {
  const role = String(ctx?.context_role || "").toLowerCase();
  const field = String(ctx?.field_name || "").toLowerCase();
  const text = String(ctx?.text_original || ctx?.title || "").trim();
  if (role === "heading" || field === "title") return "Tiêu đề Điều";
  if (role === "lead_in") return "Đầu Khoản";
  if (role === "supplementary_reference") return "Ngữ cảnh bổ sung";
  if (!role && !field && /^(?:Phụ\s+lục|Chương|Phần|Mục)\b/i.test(text)) return "Phụ lục / Mục";
  if (!role && (ctx?.context_order === 0 || idx === 0)) return "Tiêu đề Điều";
  if (!role && (ctx?.context_order === 1 || idx === 1)) return "Đầu Khoản";
  return "Ngữ cảnh";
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

  const primaryText = detail.text_original || record.text_original || record.source_original ||
    record.source_record?.text_original || "";
  const skipVerbatim = !["qcvn-sign-entry.v1", "table-retrieval.v1"].includes(detail.record_type) &&
    isFullTextShownOutside(target, primaryText);

  if (detail.record_type === "qcvn-sign-entry.v1") {
    target.append(node("h4", "Nguyên văn"));
    renderSignCard(target, detail);
  } else if (detail.record_type === "table-retrieval.v1") {
    target.append(node("h4", "Nguyên văn"));
    renderTableDetail(target, detail);
  } else if (detail.record_type === "annex-structured-rule.v1") {
    target.append(node("h4", skipVerbatim ? "Thông tin phụ lục" : "Nguyên văn"));
    renderAnnexDetail(target, detail, skipVerbatim);
  } else if (!skipVerbatim && primaryText) {
    target.append(node("h4", "Nguyên văn"));
    textBlock(target, primaryText);
  }

  const contexts = detail.contexts?.length ? detail.contexts : (record.contexts || []);
  const fallbackContext = record.context_text || record.source_record?.context_text || "";
  const seenShownTexts = new Set();
  const renderedContexts = [];
  if (contexts.length) {
    contexts.forEach((ctx, idx) => {
      const text = String(ctx.text_original || ctx.title || "").trim();
      const norm = normalizeCompareText(text);
      if (!norm || seenShownTexts.has(norm)) return;
      seenShownTexts.add(norm);
      renderedContexts.push({label: contextRoleMeta(ctx, idx), text});
    });
  } else if (fallbackContext.trim()) {
    const norm = normalizeCompareText(fallbackContext);
    if (norm) {
      seenShownTexts.add(norm);
      renderedContexts.push({label: "Ngữ cảnh", text: fallbackContext.trim()});
    }
  }
  if (renderedContexts.length) {
    section(target, "Ngữ cảnh Điều / Khoản áp dụng", place => {
      for (const ctx of renderedContexts) {
        const line = node("p", null, "context-item");
        line.append(node("strong", ctx.label + ": ", "context-role-label"), document.createTextNode(ctx.text));
        place.append(line);
      }
    }, true);
  }

  const primaryNorm = normalizeCompareText(primaryText);
  const required = detail.required_read || {unit_reads: [], supporting_records: []};
  const uniqueReads = [];
  for (const entry of required.unit_reads || []) {
    const unit = entry.unit || {};
    const uTitle = String(unit.title || "").trim();
    const uText = String(unit.text_original || "").trim();
    const uTitleNorm = normalizeCompareText(uTitle);
    const uTextNorm = normalizeCompareText(uText);
    const keepTitle = Boolean(uTitleNorm) && !seenShownTexts.has(uTitleNorm) && uTitleNorm !== primaryNorm;
    const keepText = Boolean(uTextNorm) && !seenShownTexts.has(uTextNorm) && uTextNorm !== primaryNorm &&
      !(uTextNorm.length >= 25 && primaryNorm && primaryNorm.includes(uTextNorm));
    if (!keepTitle && !keepText) continue;
    if (keepTitle) seenShownTexts.add(uTitleNorm);
    if (keepText) seenShownTexts.add(uTextNorm);
    uniqueReads.push({
      heading: unit.citation_path || unit.canonical_path || entry.unit_id,
      title: keepTitle ? uTitle : "",
      text: keepText ? uText : "",
    });
  }
  if (uniqueReads.length) {
    section(target, "Bắt buộc đọc kèm · " + uniqueReads.length + " đơn vị phụ thuộc", place => {
      for (const entry of uniqueReads) {
        place.append(node("h4", entry.heading));
        textBlock(place, entry.title);
        textBlock(place, entry.text);
      }
    });
  }

  const sources = sourcesFor(detail);
  const enrichedLinks = enrichSourceLinks(envelope);
  section(target, "Nguồn và vị trí", place => {
    textBlock(place, [lawTitles[law], citation || law].filter(Boolean).join(" · "));
    const actionBar = node("div", null, "action-row");
    copyCitation(actionBar, citation || law);
    place.append(actionBar);
    if (!enrichedLinks.length) textBlock(place, "Chưa có liên kết vị trí nguồn cho mục này.");
    appendProofLinks(place, enrichedLinks.filter(link => !String(link.use || "").startsWith("dependency:")));
    const dependencies = enrichedLinks.filter(link => String(link.use || "").startsWith("dependency:"));
    if (dependencies.length) {
      section(place, "Vị trí nguồn của mục đọc kèm", box => appendProofLinks(box, dependencies));
    }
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

function parseDocxParagraph(link) {
  const rawXpath = String(link?.locator?.xpath || "");
  const rawPos = String(link?.position || "");
  const xpathMatch = rawXpath.match(/w:p\[(\d+)\]/i) || rawPos.match(/w:p\[(\d+)\]/i);
  if (xpathMatch) {
    return {num: Number(xpathMatch[1]), xpath: rawXpath || rawPos};
  }
  const idx = link?.locator?.paragraph_index;
  if (Number.isInteger(idx) && idx >= 0) {
    return {num: idx + 1, xpath: rawXpath || rawPos};
  }
  return null;
}

function extractPdfPages(link) {
  const loc = link?.locator || {};
  const start = Number(loc.page_start ?? loc.page);
  const end = Number(loc.page_end ?? start);
  if (Number.isInteger(start) && start > 0) {
    const pages = [];
    if (Number.isInteger(end) && end >= start && end - start <= 200) {
      for (let p = start; p <= end; p++) pages.push(p);
    } else {
      pages.push(start);
    }
    return pages;
  }
  const posMatch = String(link?.position || "").match(/trang(?:\s+tệp)?\s+(\d+)/i);
  return posMatch ? [Number(posMatch[1])] : [];
}

function detectProofFormat(link) {
  const fmt = String(link?.locator?.format || "").trim().toLowerCase();
  if (fmt === "pdf" || extractPdfPages(link).length > 0 || /^PDF\b/i.test(String(link?.position || ""))) {
    return "PDF";
  }
  if (fmt === "docx" || parseDocxParagraph(link) !== null) {
    return "DOCX";
  }
  return fmt ? fmt.toUpperCase() : "NGUỒN";
}

function formatPdfPageRanges(pages) {
  if (!pages.length) return "";
  const ranges = [];
  let start = pages[0];
  let prev = pages[0];
  for (let i = 1; i < pages.length; i++) {
    const cur = pages[i];
    if (cur === prev + 1) {
      prev = cur;
      continue;
    }
    ranges.push(start === prev ? String(start) : `${start}–${prev}`);
    start = cur;
    prev = cur;
  }
  ranges.push(start === prev ? String(start) : `${start}–${prev}`);
  return "trang " + ranges.join(", ");
}

function formatDocxParagraphRanges(nums) {
  if (!nums.length) return "";
  if (nums.length <= 4) return "đoạn " + nums.join(", ");
  return `đoạn ${nums[0]}–${nums[nums.length - 1]}`;
}

function proofClusterLabel(group) {
  const count = group.links.length;
  const suffix = count > 1 ? ` (gộp ${count} mục)` : "";
  if (group.format === "PDF") {
    const pageText = formatPdfPageRanges(group.pages);
    return `Nguồn PDF · ${group.docCode}${pageText ? " · " + pageText : ""}${suffix}`;
  }
  if (group.format === "DOCX") {
    const paraText = formatDocxParagraphRanges(group.paragraphs);
    return `Nguồn DOCX · ${group.docCode}${paraText ? " · " + paraText : ""}${suffix}`;
  }
  return `Nguồn ${group.format} · ${group.docCode}${suffix}`;
}

function isSafeLocalHref(href) {
  return typeof href === "string" && /^\/(?!\/)/.test(href);
}

function proofRoleBucket(use) {
  const u = String(use || "target");
  if (u === "context:0" || u === "context" || (u.startsWith("dependency:") && u.endsWith(":title"))) {
    return {bucket: 0, subRank: 0, label: "Tiêu đề điều"};
  }
  if (u === "context:1") {
    return {bucket: 1, subRank: 0, label: "Đầu khoản"};
  }
  if (u === "target") {
    return {bucket: 2, subRank: 0, label: "Đoạn trích"};
  }
  if (u === "table_owner") {
    return {bucket: 2, subRank: 0, label: "Bảng gốc"};
  }
  if (u === "table_note") {
    return {bucket: 2, subRank: 1, label: "Ghi chú bảng"};
  }
  if (u === "table_cell") {
    return {bucket: 2, subRank: 2, label: "Ô bảng"};
  }
  if (u.startsWith("dependency:")) {
    return {bucket: 2, subRank: 0, label: "Đoạn trích"};
  }
  if (u.startsWith("context:")) {
    return {bucket: 2, subRank: 1, label: "Đoạn trích bổ sung"};
  }
  if (u === "supporting_source") {
    return {bucket: 2, subRank: 3, label: "Đoạn trích"};
  }
  return {bucket: 2, subRank: 4, label: "Đoạn trích"};
}

function joinPdfLines(lines) {
  const paragraphs = [];
  const startMarkerRe = /^(?:Điều\s+\d+|Chương\s+[IVXLC\d]+|Mục\s+\d+|Phụ\s+lục\b|\d+(?:\.\d+)*[.)]\s|[a-zđ]\)\s|[-–—•]\s|Hình\s+[A-Z0-9.]|Bảng\s+[A-Z0-9.]|[A-Z]\.\d+\s)/i;
  const endSentenceRe = /[.!?:;…]["”’)]*$/;
  let prevLine = "";
  for (const line of lines) {
    if (!paragraphs.length || startMarkerRe.test(line) || endSentenceRe.test(prevLine)) {
      paragraphs.push(line);
    } else {
      paragraphs[paragraphs.length - 1] += " " + line;
    }
    prevLine = line;
  }
  return paragraphs;
}

function buildClusterSections(links) {
  const bucketLabels = ["Tiêu đề điều", "Đầu khoản", "Đoạn trích"];
  const buckets = [[], [], []];
  links.forEach((link, idx) => {
    const info = proofRoleBucket(link.use);
    buckets[info.bucket].push({link, idx, subRank: info.subRank});
  });
  const seenLines = new Set();
  const sections = [];
  buckets.forEach((entries, bIdx) => {
    if (!entries.length) return;
    entries.sort((a, b) => a.subRank - b.subRank || a.idx - b.idx);
    const proseLines = [];
    const cellLines = [];
    let currentCellId = null;
    let currentCellParts = [];
    const flushCell = () => {
      if (!currentCellParts.length) return;
      const merged = currentCellParts.join(" ").replace(/\s+/g, " ").trim();
      const norm = normalizeCompareText(merged);
      if (norm && !seenLines.has(norm)) {
        seenLines.add(norm);
        cellLines.push(merged);
      }
      currentCellParts = [];
      currentCellId = null;
    };
    for (const {link} of entries) {
      const rawQuote = String(link.quote || link.text || "");
      if (!rawQuote.trim()) continue;
      if (link.use === "table_cell" && link.locator?.cell_id) {
        const cid = link.locator.cell_id;
        if (currentCellId !== cid) {
          flushCell();
          currentCellId = cid;
        }
        currentCellParts.push(rawQuote.replace(/\s+/g, " ").trim());
        continue;
      }
      flushCell();
      for (const part of rawQuote.split(/\r?\n/)) {
        const clean = part.replace(/\s+/g, " ").trim();
        const norm = normalizeCompareText(clean);
        if (!norm || seenLines.has(norm)) continue;
        seenLines.add(norm);
        proseLines.push(clean);
      }
    }
    flushCell();
    const paragraphs = joinPdfLines(proseLines).concat(cellLines);
    if (paragraphs.length) {
      sections.push({label: bucketLabels[bIdx], paragraphs});
    }
  });
  return sections;
}

function clusterPrimaryAction(group) {
  const withHref = group.links.filter(l => isSafeLocalHref(l.href));
  if (!withHref.length) return null;
  const preferred =
    withHref.find(l => l.use === "target" && extractPdfPages(l).length > 0) ||
    withHref.find(l => l.use === "target") ||
    withHref.find(l => extractPdfPages(l).length > 0) ||
    withHref[0];
  const baseHref = preferred.href.split("#")[0];
  if (group.format === "PDF" && group.pages.length > 0) {
    const targetPage = extractPdfPages(preferred)[0] ?? group.pages[0];
    if (/^\/sources\/[^/]+\/\d+$/.test(baseHref)) {
      return {
        href: `${baseHref}/original#page=${targetPage}`,
        label: `Mở tệp PDF (trang ${targetPage})`,
        use: preferred.use || "target",
      };
    }
    if (baseHref.endsWith("/original")) {
      return {
        href: `${baseHref}#page=${targetPage}`,
        label: `Mở tệp PDF (trang ${targetPage})`,
        use: preferred.use || "target",
      };
    }
  }
  return {
    href: preferred.href,
    label: "Mở trang chứng cứ gốc",
    use: preferred.use || "target",
  };
}

function appendProofLinks(parent, links) {
  const validLinks = (links || []).filter(Boolean);
  if (!validLinks.length) return;
  const groups = new Map();
  for (const link of validLinks) {
    const format = detectProofFormat(link);
    const docCode = String(link.file || "Nguồn chưa rõ").trim();
    const key = `${format}::${docCode}`;
    if (!groups.has(key)) {
      groups.set(key, {
        format,
        docCode,
        links: [],
        pageSet: new Set(),
        paraSet: new Set(),
        xpathSet: new Set(),
      });
    }
    const group = groups.get(key);
    group.links.push(link);
    if (format === "PDF") {
      for (const p of extractPdfPages(link)) group.pageSet.add(p);
    } else if (format === "DOCX") {
      const parsed = parseDocxParagraph(link);
      if (parsed) {
        group.paraSet.add(parsed.num);
        if (parsed.xpath) group.xpathSet.add(parsed.xpath);
      }
    }
  }

  for (const group of groups.values()) {
    group.pages = [...group.pageSet].sort((a, b) => a - b);
    group.paragraphs = [...group.paraSet].sort((a, b) => a - b);
    const xpaths = [...group.xpathSet];

    const wrap = node("div", null, "proof-cluster");
    const panelId = "proof-cluster-panel-" + (++proofClusterSeq);
    const toggle = node("button", proofClusterLabel(group), "proof-cluster-toggle");
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", "false");
    toggle.setAttribute("aria-controls", panelId);
    if (group.format === "DOCX" && xpaths.length) {
      toggle.title = xpaths.join(" · ");
    }

    const panelEl = node("div", null, "proof-cluster-panel");
    panelEl.id = panelId;
    panelEl.hidden = true;

    const mergedSections = buildClusterSections(group.links);
    if (mergedSections.length) {
      const quotesWrap = node("div", null, "proof-cluster-quotes");
      for (const sec of mergedSections) {
        const secEl = node("div", null, "proof-cluster-section");
        secEl.append(node("span", sec.label, "proof-cluster-role"));
        for (const para of sec.paragraphs) {
          secEl.append(node("p", para));
        }
        quotesWrap.append(secEl);
      }
      panelEl.append(quotesWrap);
    } else {
      panelEl.append(node("p", "Bấm liên kết bên dưới để đối chiếu đoạn trích trong tệp nguồn.", "muted"));
    }

    const primaryAction = clusterPrimaryAction(group);
    if (primaryAction) {
      const actions = node("div", null, "proof-cluster-actions");
      publicLink(actions, primaryAction.label, primaryAction.href);
      actions.firstChild.dataset.use = primaryAction.use;
      panelEl.append(actions);
    }

    const rawDetails = node("details", null, "proof-cluster-details");
    rawDetails.open = false;
    rawDetails.append(node("summary", `Chi tiết ${group.links.length} vị trí gốc`));
    const list = node("ul", null, "proof-cluster-list");
    for (const link of group.links) {
      const li = node("li");
      const info = proofRoleBucket(link.use);
      const posLabel = group.format === "DOCX"
        ? (parseDocxParagraph(link)?.xpath || link.position || "")
        : (link.position || "");
      const label = [info.label, posLabel].filter(Boolean).join(" · ");
      if (isSafeLocalHref(link.href)) {
        publicLink(li, label || link.file || "Vị trí nguồn", link.href);
        li.firstChild.dataset.use = link.use || "target";
        if (group.format === "DOCX" && link.locator?.xpath) {
          li.firstChild.title = link.locator.xpath;
        }
      } else {
        li.append(document.createTextNode(label || link.file || "Vị trí nguồn"));
      }
      list.append(li);
    }
    rawDetails.append(list);
    panelEl.append(rawDetails);

    toggle.onclick = () => {
      const willOpen = panelEl.hidden;
      panelEl.hidden = !willOpen;
      toggle.setAttribute("aria-expanded", String(willOpen));
    };

    wrap.append(toggle, panelEl);
    parent.append(wrap);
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
      if (envelope.source_links?.length) appendProofLinks(place, enrichSourceLinks(envelope));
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
    const cleanFull = String(rawText || "").replace(/\s+/g, " ").trim();
    const snippet = snippetText(rawText, 280);
    if (snippet) {
      previewBox.dataset.fullTextShown = String(cleanFull.length > 0 && cleanFull.length <= 280);
      const p = node("p");
      p.append(document.createTextNode(snippet));
      previewBox.replaceChildren(p);
    } else {
      previewBox.dataset.fullTextShown = "false";
      previewBox.replaceChildren();
    }
  }).catch(() => {
    previewBox.dataset.fullTextShown = "false";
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
const activeScope = () => document.querySelector("#source-filter").hidden ? null : lawFilter.value || null;
const activeType = () => document.querySelector("#type-filter").hidden ? null : recordTypeFilter.value || null;
const errorKind = error => error.status === 504 ? "timeout" : error.status === 503 ? "unavailable" : "error";
const sendSearch = (request, mode) => call("/api/search", {
  query: request.query,
  mode,
  top_k: request.count,
  law_id: request.law,
  record_type: request.recordType,
  evidence_rerank: false,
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
  pendingSearch = {
    id: ++searchGeneration,
    query,
    mode,
    count: Number(topK.value),
    law: activeScope(),
    recordType: activeType(),
  };
  clearActiveLoading();
  stopActiveLoading = renderLoadingPanel(results, query, mode, false);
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
    compareQuery.dispatchEvent(new Event("input", {bubbles: true}));
  }
  if (window.VTLS_SIMPLE?.onTabChange) {
    window.VTLS_SIMPLE.onTabChange(button.id);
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
if (compareForm && comparison) {
compareForm.addEventListener("submit", async event => {
  event.preventDefault();
  const query = compareQuery.value.trim();
  if (!query) return;
  const id = ++comparisonGeneration;
  const request = {query, count: Number(compareK.value), law: activeScope(), recordType: activeType()};
  const modes = ["bm25", "dense", "hybrid", "hybrid_rerank"];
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
      const data = await sendSearch(request, backend, false);
      clearInterval(compareTimer);
      if (id !== comparisonGeneration) return;
      const elapsed = performance.now() - start;
      state.dataset.phase = "done";
      state.textContent = "Đã chạy " + labels[data.executed_mode] +
        " · " + data.results.length + "/" + request.count + " kết quả";
      textBlock(card, "Phản hồi " + formatTime(elapsed) +
        (Number.isFinite(data.search_ms) ? " · Truy vấn " + formatTime(data.search_ms) : ""));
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
}

lawFilter.onchange = () => {
  for (const source of document.querySelectorAll("#source-list li")) {
    source.dataset.active = String(source.dataset.law === lawFilter.value);
  }
  if (window.VTLS_SIMPLE?.onScopeChange) window.VTLS_SIMPLE.onScopeChange();
};
recordTypeFilter.onchange = () => {
  if (window.VTLS_SIMPLE?.onScopeChange) window.VTLS_SIMPLE.onScopeChange();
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
      `v10-candidate.5-simple · RRF 60 · Xếp lại 10 · Đọc thêm 60/kênh | ${dataset.targets.toLocaleString("vi-VN")} bản ghi | Snapshot ${dataset.snapshot} | experimental / ${dataset.applicability || "pending_review"}`;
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
window.VTLS_CORE = {
  call, node, section, textBlock, publicLink, readRecord, drawDetail, appendReader,
  copyCitation, formatTime, activeScope, activeType, lawTitles,
  getModeStatus: () => modeStatus,
  refreshStatus, answerFor, rankedCard, errorKind, sendSearch,
  lawFilter, recordTypeFilter, queryBox, compareQuery, compareK,
};
void init();
