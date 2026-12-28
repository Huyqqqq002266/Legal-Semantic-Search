"use strict";

(() => {
  const C = window.VTLS_CORE;
  if (!C || !document.getElementById("comparison-simple")) return;

  const MODES = ["bm25", "dense", "hybrid", "hybrid_rerank"];
  const META = {
    bm25: { name: "BM25", desc: "Từ khóa" },
    dense: { name: "Dense", desc: "Ngữ nghĩa" },
    hybrid: { name: "Hybrid", desc: "Kết hợp" },
    hybrid_rerank: { name: "Hybrid + Reranker", desc: "Xếp hạng lại" },
    reserve: { name: "Hybrid + Reranker (mở rộng)", desc: "Đối chiếu căn cứ" },
  };
  const LAW_SHORT = {
    "36/2024/QH15": "Luật 36/2024",
    "168/2024/NĐ-CP": "NĐ168",
    "35/2024/QH15": "Luật 35/2024",
    "165/2024/NĐ-CP": "NĐ165",
    "38/2024/TT-BGTVT": "TT38",
    "51/2024/TT-BGTVT": "QCVN 41",
    "35/2024/TT-BGTVT": "TT35",
  };

  // DOM
  const form = document.getElementById("compare-form");
  const queryInput = C.compareQuery;
  const kSelect = C.compareK;
  const dev54Note = document.getElementById("compare-dev54-note");
  const mainBox = document.getElementById("comparison-simple");
  const detailsDrawer = document.getElementById("simple-details-drawer");
  const detailsBody = document.getElementById("simple-details-body");
  const matrixDrawer = document.getElementById("simple-matrix-drawer");
  const matrixBody = document.getElementById("simple-matrix-body");
  const benchDrawer = document.getElementById("simple-benchmark-drawer");
  const benchBody = document.getElementById("simple-benchmark-body");
  const suggestBtns = [...document.querySelectorAll("[data-suggest]")];

  // State
  let dev54ByQid = new Map();
  let dev54ByExactText = new Map(); // exact trimmed text -> {qid, text, ...} (NEVER fuzzy!)
  let benchData = null;
  let benchLoaded = false;
  let benchLoading = false;
  let runGen = 0;
  let currentRun = null;
  const citationCache = new Map(); // record_id -> readable short label

  const fmtPct = v => (v == null || !Number.isFinite(v)) ? "—" : (v * 100).toFixed(2).replace(".", ",") + "%";
  const fmtNum = (v, d = 4) => (v == null || !Number.isFinite(v)) ? "—" : v.toFixed(d).replace(".", ",");
  const fmtTime = ms => {
    if (ms == null || !Number.isFinite(ms)) return "—";
    return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2).replace(".", ",")} s`;
  };

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k === "dataset") Object.assign(node.dataset, v);
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : String(v));
    }
    for (const ch of children.flat()) {
      if (ch === null || ch === undefined || ch === false) continue;
      node.append(typeof ch === "string" || typeof ch === "number" ? document.createTextNode(String(ch)) : ch);
    }
    return node;
  }

  function readableCitation(cit, lawId) {
    if (!cit) return LAW_SHORT[lawId] || lawId || "Chưa rõ căn cứ";
    const parts = String(cit).trim().split(/\s*>\s*/);
    const head = parts[0] || "";
    const shortLaw = LAW_SHORT[lawId] || LAW_SHORT[head] || (head.includes("QCVN") ? "QCVN 41" : head);
    const tail = parts.slice(1).filter(p => !/^Chương\s+/i.test(p) && !/^Mục\s+\d+\b/i.test(p));
    if (!tail.length) return String(cit).trim();
    const compact = tail
      .map(p => p.replace(/^Khoản\s+(\d+)/i, "K$1").replace(/^Mục phụ lục\s+/i, "Phụ lục ").replace(/\s*\(#\d+\)$/, ""))
      .join(" ");
    return `${shortLaw} ${compact}`.replace(/\s+/g, " ").trim();
  }

  function getLabelForRecord(rid, fallbackCit, fallbackLaw) {
    if (citationCache.has(rid)) return citationCache.get(rid);
    if (fallbackCit) {
      const label = readableCitation(fallbackCit, fallbackLaw);
      citationCache.set(rid, label);
      return label;
    }
    return "Đang tải tên căn cứ…";
  }

  function cacheHitLabels(results) {
    for (const h of results || []) {
      if (h.record_id && h.citation_path) {
        citationCache.set(h.record_id, readableCitation(h.citation_path, h.law_id));
      }
    }
  }

  async function ensureCitationLabel(rid) {
    if (!rid || citationCache.has(rid)) return citationCache.get(rid);
    try {
      const env = await C.readRecord(rid);
      const det = env.dataset_response || {};
      const rec = det.record || {};
      const law = det.membership?.law_id || det.law_id || rec.law_id;
      const cit = det.membership?.citation_path || det.citation_path || rec.citation_path || rec.source_record?.citation_path;
      if (cit) {
        const label = readableCitation(cit, law);
        citationCache.set(rid, label);
        return label;
      }
    } catch { /* ignore */ }
    return rid;
  }

  function exactMatchedDev54(text) {
    const clean = String(text || "").trim();
    return clean ? (dev54ByExactText.get(clean) || null) : null;
  }

  function isBenchmarkScope() {
    return !C.activeScope() && !C.activeType() && Number(kSelect.value) === 10;
  }

  function updateDev54Notice() {
    const matched = exactMatchedDev54(queryInput.value);
    if (!matched) {
      dev54Note.hidden = true;
      dev54Note.textContent = "";
      return;
    }
    dev54Note.hidden = false;
    dev54Note.textContent = isBenchmarkScope()
      ? "Câu hỏi thuộc tập đánh giá Dev54."
      : "Câu hỏi thuộc tập đánh giá Dev54 (phạm vi khác chuẩn Top-10 không lọc).";
  }

  // Fixed, deterministic, rank-independent default reference record from locked required_groups.json.
  // Never looks at retrieval ranks or which method scored best!
  function buildDev54RefOptions(qrelsBundle) {
    const reqGroups = qrelsBundle.required_groups || {};
    const judged = qrelsBundle.judged || {};
    const orderedIds = [];
    const seen = new Set();

    // 1. Sort group keys ascending (e.g. Q024-0, Q024-1), pick record_ids sorted lexicographically
    for (const gKey of Object.keys(reqGroups).sort()) {
      for (const rid of [...reqGroups[gKey]].sort()) {
        if (!seen.has(rid)) {
          seen.add(rid);
          orderedIds.push(rid);
        }
      }
    }
    // 2. Append any remaining grade > 0 IDs sorted lexicographically
    const restPos = Object.entries(judged)
      .filter(([rid, g]) => g > 0 && !seen.has(rid))
      .sort(([a, ga], [b, gb]) => gb - ga || a.localeCompare(b))
      .map(([rid]) => rid);
    orderedIds.push(...restPos);
    return orderedIds;
  }

  function bestSet(values, dir = "min") {
    const valid = values.filter(v => v != null && Number.isFinite(v));
    if (!valid.length) return new Set();
    const target = dir === "min" ? Math.min(...valid) : Math.max(...valid);
    const out = new Set();
    values.forEach((v, i) => {
      if (v != null && Number.isFinite(v) && Math.abs(v - target) < 1e-9) out.add(i);
    });
    return out;
  }

  // ==================== MAIN COMPARISON TABLE ====================
  function renderMainTable(run) {
    if (!run) {
      mainBox.replaceChildren();
      detailsDrawer.hidden = true;
      matrixDrawer.hidden = true;
      return;
    }

    const modes = run.modes;
    const entries = modes.map(m => run.entries[m]);
    const refRid = run.refRid || null;
    const hasRefCol = Boolean(refRid);

    const ranks = entries.map(e => {
      if (!refRid || e.phase !== "done") return null;
      const hit = (e.data.results || []).find(h => h.record_id === refRid);
      return hit ? hit.rank : null;
    });
    const times = entries.map(e => (e.phase === "done" && Number.isFinite(e.httpMs)) ? e.httpMs : null);
    const rankWinners = hasRefCol ? bestSet(ranks, "min") : new Set();
    const timeWinners = bestSet(times, "min");
    const rankTie = rankWinners.size > 1;
    const timeTie = timeWinners.size > 1;

    // Reference bar above table
    const headerBar = el("div", { class: "simple-ref-bar" });
    if (hasRefCol) {
      const refLabel = getLabelForRecord(refRid);
      const controls = el("div", { class: "simple-ref-controls" });
      if (run.isDev54Valid && run.refOptions.length > 1) {
        const picker = el("select", {
          "aria-label": "Đổi căn cứ đối chiếu",
          onchange: () => {
            run.refRid = picker.value;
            renderMainTable(run);
            renderMatrixDrawer(run);
          },
        }, ...run.refOptions.map((rid, idx) =>
          el("option", { value: rid, selected: rid === refRid, text: getLabelForRecord(rid) || `Căn cứ ${idx + 1}` })
        ));
        controls.append(el("label", { text: "Đổi căn cứ:" }), picker);
      } else if (!run.isDev54Valid) {
        controls.append(el("button", {
          type: "button",
          class: "simple-btn-sm",
          text: "Bỏ chọn",
          onclick: () => {
            run.refRid = null;
            renderMainTable(run);
          },
        }));
      }
      headerBar.append(
        el("span", { class: "simple-ref-text" }, "Căn cứ đối chiếu: ", el("strong", { text: refLabel })),
        controls
      );
    } else if (run.isDev54Mismatch) {
      headerBar.append(
        el("span", { class: "simple-hint", style: "margin:0", text: "Phạm vi hiện tại khác chuẩn đánh giá Dev54 (Top-10, không lọc). Bạn có thể chọn một căn cứ bên dưới để đối chiếu thứ hạng." })
      );
    } else {
      headerBar.append(
        el("span", { class: "simple-hint", style: "margin:0", text: "Bạn có thể chọn một căn cứ để đối chiếu thứ hạng giữa các phương pháp." })
      );
    }

    const headRow = el("tr", {},
      el("th", { text: "Phương pháp" }),
      el("th", { text: "Kết quả đứng đầu" }),
      hasRefCol ? el("th", { class: "ctr", text: "Hạng căn cứ đối chiếu" }) : null,
      el("th", { class: "num", text: "Phản hồi" })
    );

    const rows = modes.map((mode, idx) => {
      const e = entries[idx];
      const meta = META[mode] || { name: mode, desc: "" };
      let top1Cell;
      let rankCell = null;
      let timeCell;

      if (e.phase === "waiting") {
        top1Cell = el("td", { class: "simple-state-text", text: "Đang chờ" });
        if (hasRefCol) rankCell = el("td", { class: "ctr simple-state-text", text: "—" });
        timeCell = el("td", { class: "num simple-state-text", text: "—" });
      } else if (e.phase === "loading") {
        top1Cell = el("td", { class: "simple-state-text", text: "Đang xử lý…" });
        if (hasRefCol) rankCell = el("td", { class: "ctr simple-state-text", text: "—" });
        timeCell = el("td", { class: "num simple-state-text", id: `simp-time-${mode}`, text: "…" });
      } else if (e.phase === "timeout") {
        top1Cell = el("td", { class: "simple-state-error", text: "Quá thời gian xử lý" });
        if (hasRefCol) rankCell = el("td", { class: "ctr simple-state-text", text: "—" });
        timeCell = el("td", { class: "num simple-state-error", text: "Quá thời gian" });
      } else if (e.phase !== "done") {
        top1Cell = el("td", { class: "simple-state-error", text: "Không khả dụng" });
        if (hasRefCol) rankCell = el("td", { class: "ctr simple-state-text", text: "—" });
        timeCell = el("td", { class: "num simple-state-text", text: "—" });
      } else {
        const hit1 = (e.data.results || [])[0];
        top1Cell = el("td", { class: "simple-top1-text" },
          hit1
            ? el("span", { title: hit1.citation_path, text: readableCitation(hit1.citation_path, hit1.law_id) })
            : el("span", { class: "simple-state-text", text: "Không có kết quả" })
        );
        if (hasRefCol) {
          const rk = ranks[idx];
          const isBestRk = rankWinners.has(idx);
          rankCell = el("td", { class: isBestRk ? "ctr simple-highlight" : "ctr" },
            rk != null
              ? el("span", { class: "simple-rank-val", text: `#${rk}` })
              : el("span", { class: "simple-rank-out", text: `Ngoài Top-${run.topK}` }),
            isBestRk ? el("span", { class: "simple-mini-note", text: rankTie ? "Đồng hạng" : "Cao nhất" }) : null
          );
        }
        const isBestTime = timeWinners.has(idx);
        timeCell = el("td", { class: isBestTime ? "num simple-highlight" : "num" },
          fmtTime(e.httpMs),
          isBestTime ? el("span", { class: "simple-mini-note", text: timeTie ? "Đồng hạng" : "Nhanh nhất" }) : null
        );
      }

      return el("tr", {
        class: "simple-main-row",
        title: "Nhấp để xem chi tiết kết quả của phương pháp này",
        onclick: () => {
          run.activeDetailMode = mode;
          detailsDrawer.open = true;
          renderDetailsDrawer(run);
          detailsDrawer.scrollIntoView({ behavior: "smooth", block: "nearest" });
        },
      },
        el("td", {},
          el("span", { class: "simple-method-name", text: meta.name }),
          el("span", { class: "simple-method-desc", text: meta.desc })
        ),
        top1Cell,
        rankCell,
        timeCell
      );
    });

    const card = el("div", { class: "card simple-result-card" },
      headerBar,
      el("div", { class: "simple-table-wrap" },
        el("table", { class: "simple-table" },
          el("thead", {}, headRow),
          el("tbody", {}, ...rows)
        )
      )
    );
    mainBox.replaceChildren(card);

    // Show drawers once any mode finishes
    const anyDone = entries.some(e => e.phase === "done");
    detailsDrawer.hidden = !anyDone;
    matrixDrawer.hidden = !anyDone;
    if (anyDone) {
      if (detailsDrawer.open) renderDetailsDrawer(run);
      if (matrixDrawer.open) renderMatrixDrawer(run);
    }
  }

  // ==================== DRAWER 1: XEM KẾT QUẢ CHI TIẾT ====================
  function renderDetailsDrawer(run) {
    if (!run) return;
    const modes = run.modes;
    if (!run.activeDetailMode || !modes.includes(run.activeDetailMode)) {
      run.activeDetailMode = modes.find(m => run.entries[m].phase === "done") || modes[0];
    }

    const tabs = el("div", { class: "simple-subtabs", role: "tablist", "aria-label": "Chọn phương pháp xem chi tiết" },
      ...modes.map(m => el("button", {
        type: "button",
        role: "tab",
        class: "simple-subtab",
        "aria-selected": String(run.activeDetailMode === m),
        onclick: () => {
          run.activeDetailMode = m;
          renderDetailsDrawer(run);
        },
      }, META[m]?.name || m))
    );

    const active = run.activeDetailMode;
    const entry = run.entries[active];
    const wrap = el("div", { class: "simple-detail-wrap" });

    if (entry.phase === "waiting") {
      wrap.append(el("p", { class: "muted", text: "Phương pháp này đang chờ lượt chạy." }));
    } else if (entry.phase === "loading") {
      wrap.append(el("p", { class: "muted", text: "Đang xử lý yêu cầu…" }));
    } else if (entry.phase === "timeout") {
      wrap.append(el("p", { class: "simple-state-error", text: "Quá thời gian xử lý." }));
    } else if (entry.phase !== "done") {
      wrap.append(el("p", { class: "simple-state-error", text: entry.errorMessage || "Phương pháp hiện không khả dụng." }));
    } else {
      const data = entry.data;
      // Top-answer card intentionally omitted in Compare tab; show Top-K ranking cards directly.
      for (const hit of data.results || []) {
        const card = C.rankedCard(hit, run.query);
        const bar = el("div", { class: "simple-hit-bar" },
          el("span", { class: "simple-origin-pill", dataset: { in: "true" }, text: "Trong Top-K" }),
          el("button", {
            type: "button",
            class: "simple-btn-sm",
            text: run.refRid === hit.record_id ? "Đang đối chiếu" : "Đối chiếu căn cứ này",
            onclick: () => {
              if (run.isDev54Valid && !run.refOptions.includes(hit.record_id)) {
                run.refOptions = [...run.refOptions, hit.record_id];
              }
              run.refRid = hit.record_id;
              cacheHitLabels([hit]);
              renderMainTable(run);
              renderDetailsDrawer(run);
              mainBox.scrollIntoView({ behavior: "smooth", block: "start" });
            },
          })
        );
        // Add collapsed "Thông tin kỹ thuật" for optional inspection (hidden by default!)
        const techDetails = el("details", { class: "simple-hit-tech" },
          el("summary", { text: "Thông tin kỹ thuật" }),
          el("pre", {
            text: JSON.stringify({
              record_id: hit.record_id,
              record_type: hit.record_type,
              score: Number.isFinite(hit.score) ? Number(hit.score.toFixed(4)) : null,
              score_type: hit.score_type || null,
            }, null, 2),
          })
        );
        const readerBtn = card.querySelector(".btn-reader");
        if (readerBtn) readerBtn.before(bar);
        else card.append(bar);
        card.append(techDetails);
        wrap.append(card);
      }
    }

    detailsBody.replaceChildren(tabs, wrap);
  }

  // ==================== DRAWER 2: ĐỐI CHIẾU THÊM CÁC CĂN CỨ ====================
  function renderMatrixDrawer(run) {
    if (!run) return;
    const modes = run.modes;
    const modeMaps = {};
    const union = new Map();

    for (const m of modes) {
      modeMaps[m] = new Map();
      const e = run.entries[m];
      if (e.phase !== "done") continue;
      for (const h of e.data.results || []) {
        modeMaps[m].set(h.record_id, h.rank);
        if (!union.has(h.record_id)) {
          union.set(h.record_id, {
            record_id: h.record_id,
            label: readableCitation(h.citation_path, h.law_id),
            fullCitation: h.citation_path,
          });
        }
      }
    }

    const rows = [...union.values()].map(rec => {
      const ranks = {};
      let minRank = 9999;
      let count = 0;
      for (const m of modes) {
        const rk = modeMaps[m].get(rec.record_id) ?? null;
        ranks[m] = rk;
        if (rk != null) {
          count++;
          if (rk < minRank) minRank = rk;
        }
      }
      return { ...rec, ranks, minRank, count };
    });

    rows.sort((a, b) => {
      if (run.refRid) {
        if (a.record_id === run.refRid) return -1;
        if (b.record_id === run.refRid) return 1;
      }
      if (a.minRank !== b.minRank) return a.minRank - b.minRank;
      if (a.count !== b.count) return b.count - a.count;
      return a.record_id.localeCompare(b.record_id);
    });

    const shown = run.showAllMatrix ? rows : rows.slice(0, 5);
    const thead = el("thead", {},
      el("tr", {},
        el("th", { text: "Căn cứ" }),
        ...modes.map(m => el("th", { class: "ctr", text: META[m]?.name || m }))
      )
    );
    const tbody = el("tbody", {},
      ...shown.map(rec => el("tr", {},
        el("td", {},
          el("button", {
            type: "button",
            class: "simple-cite-btn",
            title: rec.fullCitation,
            text: rec.label,
            onclick: () => {
              run.openRid = run.openRid === rec.record_id ? null : rec.record_id;
              renderMatrixDrawer(run);
            },
          })
        ),
        ...modes.map(m => {
          const e = run.entries[m];
          if (e.phase !== "done") return el("td", { class: "ctr simple-state-text", text: "—" });
          const rk = rec.ranks[m];
          return el("td", { class: "ctr" },
            rk != null
              ? el("span", { class: "simple-rank-val", text: `#${rk}` })
              : el("span", { class: "simple-rank-out", text: `Ngoài Top-${run.topK}` })
          );
        })
      ))
    );

    const footer = rows.length > 5 ? el("div", { class: "simple-matrix-footer" },
      el("span", { text: `Hiển thị ${shown.length}/${rows.length} căn cứ.` }),
      el("button", {
        type: "button",
        class: "simple-btn-sm",
        text: run.showAllMatrix ? "Thu gọn" : "Xem thêm",
        onclick: () => {
          run.showAllMatrix = !run.showAllMatrix;
          renderMatrixDrawer(run);
        },
      })
    ) : null;

    const sourceBox = run.openRid ? el("div", { class: "simple-source-box" },
      el("div", { class: "simple-source-head" },
        el("strong", { text: getLabelForRecord(run.openRid) }),
        el("div", { class: "simple-ref-controls" },
          el("button", {
            type: "button",
            class: "simple-btn-sm",
            text: "Chọn làm căn cứ đối chiếu",
            onclick: () => {
              run.refRid = run.openRid;
              renderMainTable(run);
              renderMatrixDrawer(run);
            },
          }),
          el("button", {
            type: "button",
            class: "simple-btn-sm",
            text: "Đóng",
            onclick: () => { run.openRid = null; renderMatrixDrawer(run); },
          })
        )
      ),
      el("div", { id: "simple-matrix-source-detail", text: "Đang tải nội dung nguồn…" })
    ) : null;

    matrixBody.replaceChildren(
      ...[
        el("div", { class: "simple-table-wrap" },
          el("table", { class: "simple-table" }, thead, tbody)
        ),
        footer,
        sourceBox,
      ].filter(Boolean)
    );

    if (run.openRid) {
      const targetRid = run.openRid;
      void C.readRecord(targetRid).then(env => {
        const box = document.getElementById("simple-matrix-source-detail");
        if (!box || currentRun?.openRid !== targetRid) return;
        C.drawDetail(box, env, { record_id: targetRid });
      }).catch(err => {
        const box = document.getElementById("simple-matrix-source-detail");
        if (box) box.textContent = "Không tải được nguồn: " + err.message;
      });
    }
  }

  // ==================== DRAWER 3: KẾT QUẢ ĐÁNH GIÁ THỰC NGHIỆM ====================
  async function loadBenchmarkIfNeeded() {
    if (benchLoaded || benchLoading) return;
    benchLoading = true;
    try {
      benchData = await C.call("/api/evaluation/summary");
      benchLoaded = true;
      renderBenchmark();
    } catch (err) {
      benchBody.replaceChildren(el("p", { class: "simple-state-error", text: "Không tải được số liệu thực nghiệm." }));
    } finally {
      benchLoading = false;
    }
  }

  function renderBenchmark() {
    if (!benchData) return;
    const rows = benchData.summary_c || [];
    const byMode = Object.fromEntries(rows.map(r => [r.mode, r]));
    const r5Best = bestSet(rows.map(r => r.r5), "max");
    const r10Best = bestSet(rows.map(r => r.r10), "max");
    const mrrBest = bestSet(rows.map(r => r.mrr), "max");
    const ndcgBest = bestSet(rows.map(r => r.ndcg), "max");
    const p50Best = bestSet(rows.map(r => r.p50_ms), "min");

    const table = el("table", { class: "simple-table simple-bench-table" },
      el("thead", {},
        el("tr", {},
          el("th", { text: "Phương pháp" }),
          el("th", { class: "num", text: "Recall@5" }),
          el("th", { class: "num", text: "Recall@10" }),
          el("th", { class: "num", text: "MRR@10" }),
          el("th", { class: "num", text: "nDCG@10" }),
          el("th", { class: "num", text: "p50" })
        )
      ),
      el("tbody", {},
        ...rows.map((r, i) => el("tr", {},
          el("td", {}, el("span", { class: "simple-method-name", text: META[r.mode]?.name || r.mode })),
          el("td", { class: r5Best.has(i) ? "num simple-best-cell" : "num", text: fmtPct(r.r5) }),
          el("td", { class: r10Best.has(i) ? "num simple-best-cell" : "num", text: fmtPct(r.r10) }),
          el("td", { class: mrrBest.has(i) ? "num simple-best-cell" : "num", text: fmtNum(r.mrr) }),
          el("td", { class: ndcgBest.has(i) ? "num simple-best-cell" : "num", text: fmtNum(r.ndcg) }),
          el("td", { class: p50Best.has(i) ? "num simple-best-cell" : "num", text: fmtTime(r.p50_ms) })
        ))
      )
    );

    const b = byMode.bm25;
    const h = byMode.hybrid;
    const rr = byMode.hybrid_rerank;
    const r10Delta = ((h.r10 - b.r10) * 100).toFixed(2).replace(".", ",");
    const mrrDelta = (rr.mrr - h.mrr).toFixed(4).replace(".", ",");
    const ndcgDelta = (rr.ndcg - h.ndcg).toFixed(4).replace(".", ",");

    const takeaways = el("ul", { class: "simple-takeaways" },
      el("li", { text: `Hybrid tăng Recall@10 thêm ${r10Delta} điểm phần trăm so với BM25 (${fmtPct(b.r10)} lên ${fmtPct(h.r10)}).` }),
      el("li", { text: `Reranker giữ nguyên Recall@10 (${fmtPct(rr.r10)}) nhưng cải thiện MRR@10 thêm ${mrrDelta} (${fmtNum(h.mrr)} lên ${fmtNum(rr.mrr)}) và nDCG@10 thêm ${ndcgDelta} (${fmtNum(h.ndcg)} lên ${fmtNum(rr.ndcg)}).` }),
      el("li", { text: `Đánh đổi tốc độ trên CPU: thời gian trung vị (p50) của Hybrid + Reranker là ${fmtTime(rr.p50_ms)}, cao hơn nhiều so với Hybrid (${fmtTime(h.p50_ms)}) và BM25 (${fmtTime(b.p50_ms)}).` })
    );

    const glossary = el("details", { class: "simple-glossary" },
      el("summary", { text: "Giải thích chỉ số và phương pháp đánh giá" }),
      el("ul", {},
        el("li", { text: "Recall@5 / Recall@10: tỷ lệ căn cứ liên quan đã biết xuất hiện trong Top-5 / Top-10 của mỗi câu (trung bình trên 54 câu)." }),
        el("li", { text: "MRR@10: trung bình của 1/hạng kết quả liên quan đầu tiên (bằng 0 nếu ngoài Top-10)." }),
        el("li", { text: "nDCG@10: đánh giá độ đúng thứ tự với trọng số mức độ liên quan (mức 2 bắt buộc, mức 1 bổ trợ, mức 0 không liên quan; gain = 2^grade − 1)." }),
        el("li", { text: "p50 / p95: thời gian phản hồi trung vị và phân vị 95% trên 54 lượt chạy không lọc. Trên Dev54, p95 của BM25 / Dense / Hybrid / Reranker lần lượt là " + `${fmtTime(b.p95_ms)} / ${fmtTime(byMode.dense.p95_ms)} / ${fmtTime(h.p95_ms)} / ${fmtTime(rr.p95_ms)}.` }),
        el("li", { text: "Phạm vi & nguồn: 2.830 bản ghi từ 7 văn bản, snapshot 01/01/2025, Top-10 không lọc. Bộ Dev54 gồm 54 câu (18 nhóm ý định, 386 cặp đã chấm với 339 cặp dương) có AI hỗ trợ và người rà." }),
        el("li", { text: "Giới hạn: đây là tập phát triển Dev54 đã lưu (chưa phải đánh giá độc lập trên tập mới). Chỉ số truy hồi không đồng nghĩa với độ chính xác pháp lý của câu trả lời." })
      )
    );

    benchBody.replaceChildren(
      el("h3", { class: "simple-bench-title", text: "Kết quả thực nghiệm trên tập Dev54" }),
      el("p", { class: "simple-bench-sub", text: "54 câu hỏi · 4 phương pháp · 216 lượt truy vấn · Top-10" }),
      el("div", { class: "simple-table-wrap" }, table),
      takeaways,
      el("p", { class: "simple-bench-caveat", text: "Đây là kết quả đã lưu trên tập phát triển Dev54, chưa phải đánh giá độc lập trên tập mới." }),
      glossary
    );
  }

  // ==================== EXECUTION ====================
  async function runComparison(event) {
    event.preventDefault();
    const query = queryInput.value.trim();
    if (!query) return;

    const id = ++runGen;
    const law = C.activeScope();
    const recordType = C.activeType();
    const topK = Number(kSelect.value);
    const modes = [...MODES];

    const matched = exactMatchedDev54(query);
    const isDev54Valid = Boolean(matched && isBenchmarkScope());
    const isDev54Mismatch = Boolean(matched && !isBenchmarkScope());

    const entries = {};
    for (const m of modes) {
      entries[m] = { phase: "waiting", httpMs: null, startedAt: null, data: null, errorMessage: null };
    }

    const run = {
      id, query, topK, law, recordType, modes, entries,
      dev54Qid: matched ? matched.qid : null,
      isDev54Valid,
      isDev54Mismatch,
      refOptions: [],
      refRid: null,
      showAllMatrix: false,
      activeDetailMode: "hybrid",
      openRid: null,
    };
    currentRun = run;
    detailsDrawer.open = false;
    matrixDrawer.open = false;
    renderMainTable(run);

    for (const mode of modes) {
      if (id !== runGen) return;
      const backend = mode === "reserve" ? "hybrid_rerank" : mode;
      const statusMap = C.getModeStatus();
      const entry = run.entries[mode];

      if (statusMap[backend]?.phase !== "ready") {
        entry.phase = "unavailable";
        entry.errorMessage = "Phương pháp chưa sẵn sàng.";
        renderMainTable(run);
        continue;
      }

      entry.phase = "loading";
      entry.startedAt = performance.now();
      renderMainTable(run);

      const timer = setInterval(() => {
        if (id !== runGen || entry.phase !== "loading") {
          clearInterval(timer);
          return;
        }
        const td = document.getElementById(`simp-time-${mode}`);
        if (td) td.textContent = `${((performance.now() - entry.startedAt) / 1000).toFixed(1)} s`;
      }, 100);

      try {
        // Never pass qid, qrels, or answer IDs into /api/search!
        const data = await C.sendSearch({ query, count: topK, law, recordType }, backend, false);
        clearInterval(timer);
        if (id !== runGen) return;
        entry.httpMs = performance.now() - entry.startedAt;
        entry.data = data;
        entry.phase = "done";
        cacheHitLabels(data.results);
        renderMainTable(run);
        if (detailsDrawer.open) renderDetailsDrawer(run);
        if (matrixDrawer.open) renderMatrixDrawer(run);
      } catch (err) {
        clearInterval(timer);
        if (id !== runGen) return;
        entry.phase = err.status === 504 ? "timeout" : "unavailable";
        entry.errorMessage = err.status === 504 ? "Quá thời gian xử lý." : "Không khả dụng.";
        renderMainTable(run);
      }
    }

    if (id !== runGen) return;
    // Post-hoc label lookup ONLY AFTER all retrieval requests have completed!
    if (run.isDev54Valid && run.dev54Qid) {
      try {
        const qrelsBundle = await C.call("/api/evaluation/qrels/" + encodeURIComponent(run.dev54Qid));
        if (id !== runGen) return;
        run.refOptions = buildDev54RefOptions(qrelsBundle);
        if (run.refOptions.length) {
          run.refRid = run.refOptions[0]; // Fixed, rank-independent default!
          renderMainTable(run);
          // Resolve human-readable labels for all reference options lazily
          await Promise.all(run.refOptions.slice(0, 10).map(ensureCitationLabel));
          if (id === runGen) {
            renderMainTable(run);
            if (matrixDrawer.open) renderMatrixDrawer(run);
          }
        }
      } catch { /* Keep clean 3-column table if evaluation file unavailable */ }
    }
    void C.refreshStatus().catch(() => {});
  }

  // ==================== BOOT & EVENTS ====================
  async function loadQueries() {
    try {
      const payload = await C.call("/api/evaluation/queries");
      for (const q of payload.queries || []) {
        dev54ByQid.set(q.qid, q);
        dev54ByExactText.set(q.text.trim(), q);
      }
      for (const btn of suggestBtns) {
        const q = dev54ByQid.get(btn.dataset.suggest);
        if (q) btn.disabled = false;
      }
      updateDev54Notice();
    } catch { /* Suggestions remain disabled safely if endpoint unreachable */ }
  }

  for (const btn of suggestBtns) {
    btn.addEventListener("click", () => {
      const q = dev54ByQid.get(btn.dataset.suggest);
      if (!q) return;
      queryInput.value = q.text;
      updateDev54Notice();
      queryInput.focus();
    });
  }

  form.addEventListener("submit", runComparison);
  queryInput.addEventListener("input", updateDev54Notice);
  kSelect.addEventListener("change", updateDev54Notice);

  detailsDrawer.addEventListener("toggle", () => {
    if (detailsDrawer.open && currentRun) renderDetailsDrawer(currentRun);
  });
  matrixDrawer.addEventListener("toggle", () => {
    if (matrixDrawer.open && currentRun) renderMatrixDrawer(currentRun);
  });
  benchDrawer.addEventListener("toggle", () => {
    if (benchDrawer.open) void loadBenchmarkIfNeeded();
  });

  window.VTLS_SIMPLE = {
    onTabChange(tabId) {
      if (tabId === "tab-compare") updateDev54Notice();
    },
    onScopeChange() {
      updateDev54Notice();
    },
  };

  void loadQueries();
})();
