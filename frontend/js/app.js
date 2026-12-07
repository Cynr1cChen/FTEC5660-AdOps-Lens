import { ApiClient } from "./api.js";
import {
  t,
  humanStatusText,
  localizeLedgerLabel,
  fmtCny,
  fmtSignedCny,
  fmtPct,
  escapeHtml,
  fmtRichText
} from "./i18n.js";
import { PENDING_EVAL_CASES } from "./mock_data.js";
import {
  renderDailyTrendChart,
  renderMonitorContributionChart,
  renderLmdiWaterfallChart,
  renderOnsetChangeChart,
  renderEvalChart
} from "./charts.js";

const api = new ApiClient();

const state = {
  lang: "en",
  view: "monitor", // "monitor" | "investigate" | "eval"
  execMode: "offline_preview", // "live_primary" | "live_fallback" | "server_replay" | "offline_preview"
  backendReachable: false,
  health: null,
  cases: [],
  datasetId: "INC-001",
  compareMode: "dod", // Default Day-over-Day (backend uses DoD when available, falls back gracefully when only WoW exists)
  dimTab: "placement_id",
  dashboard: null,

  // Monitor UI state
  calendarOpen: false,
  calYear: null,
  calMonth: null,
  monitorChartMetric: "revenue", // "revenue" | "delta" | "ipr"
  monitorFilterAnomaly: false,
  monitorSearch: "",

  // Investigation Copilot state
  activeRunId: null,
  rootV1RunId: null,
  snapshot: null,
  isStreaming: false,
  isSending: false,
  workKind: "init", // "init" | "supplement" | "followup"
  lastTraceSteps: [],
  lastTraceDurationSec: null,
  liveEvents: [],
  messages: [],
  evidenceListOpen: false, // Collapsed by default for clean Copilot conversation
  highlightedEvidenceId: null,
  expandedEvidences: {},
  workbenchTab: "charts", // "charts" | "hypotheses" | "audit"
  chartTab: "waterfall", // "waterfall" | "onset"
  chartFocus: null, // { chart_type, segment, evidence_id }
  attachMenuOpen: false,
  errorBanner: null,
  partialBanner: null,
  copiedTicket: false,

  // Eval state
  evalSummary: { status: "pending" },
  evalComparison: { status: "pending" }
};

let activeStreamStopper = null;
let workStartedAtMs = 0;
let workTimerId = null;
const revealedKeys = new Set();
let activeReveal = null;

function getElapsedText() {
  if (!workStartedAtMs) return "0.0s";
  return `${((Date.now() - workStartedAtMs) / 1000).toFixed(1)}s`;
}

function startElapsedClock(kind = "init") {
  state.workKind = kind;
  workStartedAtMs = Date.now();
  if (workTimerId) clearInterval(workTimerId);
  workTimerId = setInterval(() => {
    const el = document.querySelector('[data-live-timer="1"]');
    if (el) el.textContent = getElapsedText();
  }, 150);
}

function stopElapsedClock() {
  const elapsed = workStartedAtMs ? Number(((Date.now() - workStartedAtMs) / 1000).toFixed(1)) : null;
  if (workTimerId) {
    clearInterval(workTimerId);
    workTimerId = null;
  }
  workStartedAtMs = 0;
  return elapsed;
}

function stopActiveReveal({ markDone = true } = {}) {
  if (!activeReveal) return;
  clearInterval(activeReveal.timerId);
  if (markDone && activeReveal.key) revealedKeys.add(activeReveal.key);
  activeReveal = null;
}

function startProgressiveReveal(key, fullText, targetId) {
  stopActiveReveal({ markDone: false });
  if (!fullText || revealedKeys.has(key)) return;
  const plain = String(fullText).replace(/\*\*([^*]+)\*\*/g, "$1");
  const step = Math.max(2, Math.ceil(plain.length / 75));
  activeReveal = {
    key,
    fullText,
    plain,
    shown: 0,
    targetId,
    timerId: setInterval(() => {
      if (!activeReveal) return;
      activeReveal.shown = Math.min(activeReveal.plain.length, activeReveal.shown + step);
      const node = document.getElementById(activeReveal.targetId);
      if (node) {
        node.innerHTML = `${escapeHtml(activeReveal.plain.slice(0, activeReveal.shown)).replace(/\n/g, "<br/>")}<span class="stream-cursor"></span>`;
        const sc = document.getElementById("stream-scroll");
        if (sc) sc.scrollTop = sc.scrollHeight;
      }
      if (activeReveal.shown >= activeReveal.plain.length) {
        stopActiveReveal({ markDone: true });
        render();
        const scDone = document.getElementById("stream-scroll");
        if (scDone) scDone.scrollTop = scDone.scrollHeight;
      }
    }, 22)
  };
}

function markSnapshotRevealed(snap) {
  if (!snap) return;
  if (snap.run_id) revealedKeys.add(`snap:${snap.run_id}`);
  for (const m of snap.conversation_messages || []) {
    if (m.turn_id) revealedKeys.add(`msg:${m.turn_id}`);
  }
}

function humanStepLabel(ev) {
  const raw = String(ev?.tool_name || ev?.step || ev?.evidence_id || "step").toLowerCase();
  if (raw.includes("quality")) return isZh() ? "校验小时分区与数据完备性" : "Validating hourly partitions & keys";
  if (raw.includes("lmdi")) return isZh() ? "计算 LMDI 收入归因因子" : "Computing LMDI attribution factors";
  if (raw.includes("onset")) return isZh() ? "检测分时起跌点" : "Detecting hourly onset point";
  if (raw.includes("change")) return isZh() ? "排查变更日志与先序关系" : "Cross-checking engineering change logs";
  if (raw.includes("mix")) return isZh() ? "分解结构占比 vs 单价效应" : "Decomposing mix shift vs rate";
  if (raw.includes("rank")) return isZh() ? "按异动幅度排序业务切片" : "Ranking impacted segments";
  if (raw.includes("funnel") || raw.includes("supplement")) return isZh() ? "融合中段漏斗补数日志" : "Analyzing mid-funnel log telemetry";
  if (raw.includes("sql") || raw.includes("query")) return isZh() ? "执行只读 DuckDB SQL" : "Running read-only DuckDB SQL";
  if (raw.includes("model") || raw.includes("synthes")) return isZh() ? "大模型综合证据并核验引文" : "Synthesizing grounded findings";
  return ev?.summary || ev?.label || ev?.step || (isZh() ? "执行确定性核验" : "Running audited check");
}

function recordLiveMilestone(evtType, parsed) {
  if (!parsed || !parsed.payload) return;
  if (evtType === "ledger_updated" || evtType === "hypothesis_updated") return;
  const p = parsed.payload;
  const key = p.tool_name || p.step || p.evidence_id;
  if (!key) return;
  const item = { ...p, _key: key, _evt: evtType };
  const idx = state.liveEvents.findIndex((x) => x._key === key);
  if (idx === -1) state.liveEvents.push(item);
  else state.liveEvents[idx] = { ...state.liveEvents[idx], ...item };
}

function isZh() {
  return state.lang === "zh";
}

function tr(key) {
  return t(state.lang, key);
}

function statusPillHtml(status, customLabel = null) {
  const map = {
    CHECKED_NORMAL: ["pill-green", "CHECKED_NORMAL"],
    CHECKED_ANOMALY: ["pill-red", "CHECKED_ANOMALY"],
    MISSING_DATA: ["pill-amber", "MISSING_DATA"],
    NOT_TRIGGERED: ["pill-slate", "NOT_TRIGGERED"],
    INCOMPLETE_BUDGET_OR_ERROR: ["pill-purple", "INCOMPLETE_BUDGET_OR_ERROR"],
    AWAITING_SUPPLEMENT: ["pill-amber", "AWAITING_SUPPLEMENT"],
    COMPLETED: ["pill-green", "COMPLETED"],
    RUNNING: ["pill-blue", "RUNNING"],
    FAILED: ["pill-red", "FAILED"],
    SUCCEEDED: ["pill-green", "SUCCEEDED"],
    REPLAYED: ["pill-amber", "REPLAYED"],
    DEGRADED: ["pill-purple", "DEGRADED"],
    NOT_CONFIGURED: ["pill-purple", "NOT_CONFIGURED"],
    NOT_REQUIRED: ["pill-slate", "NOT_REQUIRED"],
    NOT_APPLICABLE: ["pill-slate", "NOT_APPLICABLE"],
    EXTERNAL_EVIDENCE_REQUIRED: ["pill-amber", "EXTERNAL_EVIDENCE_REQUIRED"],
    MIX_DOMINATED_SHIFT: ["pill-blue", "MIX_DOMINATED_SHIFT"],
    OFFSETTING_MOVEMENTS: ["pill-blue", "OFFSETTING_MOVEMENTS"],
    STAGE_IDENTIFIED: ["pill-green", "STAGE_IDENTIFIED"],
    STAGE_UNRESOLVED: ["pill-amber", "STAGE_UNRESOLVED"],
    PASSED: ["pill-green", "PASSED"],
    passed: ["pill-green", "PASSED"],
    failed: ["pill-red", "FAILED"],
    pending: ["pill-amber", "PENDING"],
    measured: ["pill-green", "MEASURED"],
    automated_complete: ["pill-blue", "AUTOMATED_COMPLETE"],
    complete: ["pill-green", "COMPLETE"]
  };
  const [cls, defaultText] = map[status] || ["pill-slate", status || "—"];
  const text = customLabel || defaultText;
  return `<span class="pill ${cls}">${escapeHtml(text)}</span>`;
}

function miniSparkSvg(arr, tone) {
  if (!Array.isArray(arr) || arr.length < 2) return "";
  const w = 64, h = 22;
  const min = Math.min(...arr) * 0.97;
  const max = Math.max(...arr) * 1.02 || 1;
  const pts = arr.map((v, i) => {
    const x = (i / (arr.length - 1)) * w;
    const y = h - ((v - min) / (max - min || 1)) * (h - 4) - 2;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" L");
  const color = tone === "bad" ? "#DC2626" : (tone === "good" ? "#059669" : (tone === "warn" ? "#D97706" : "#2563EB"));
  return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" style="flex-shrink:0"><path d="M${pts}" fill="none" stroke="${color}" stroke-width="2" stroke-linecap="round"/></svg>`;
}

function extractIsoDate(caseObj) {
  if (!caseObj) return "";
  const raw = caseObj.label_en || caseObj.date_label || "";
  const m = String(raw).match(/\b(20\d{2}-\d{2}-\d{2})\b/);
  return m ? m[1] : "";
}

function formatCitations(text, evidences) {
  let html = fmtRichText(text || "");
  const evMap = evidences || {};
  html = html.replace(/\[([a-zA-Z0-9_]+)\]/g, (full, eid) => {
    if (evMap[eid]) {
      return `<button type="button" class="ev-cite" data-action="inspect-evidence" data-eid="${escapeHtml(eid)}">[${escapeHtml(eid)}]</button>`;
    }
    return full;
  });
  return html;
}

function fallbackReasonBanner(metrics, modelUsed) {
  if (!metrics || metrics.recorded_metrics || !["SUCCEEDED", "DEGRADED"].includes(metrics.model_call_status)) return "";
  const attempts = Array.isArray(metrics.model_attempts) ? metrics.model_attempts : [];
  const failures = attempts.filter((a) => a.status !== "SUCCEEDED")
    .map((a) => `${a.model} · ${a.message || a.status}`).join(" / ");
  if (metrics.model_call_status === "SUCCEEDED" && metrics.fallback_triggered && modelUsed) {
    return `${tr("fallbackNoticePrefix")} ${modelUsed}${failures ? ` · ${failures}` : ""}`;
  }
  if (metrics.model_call_status === "DEGRADED") {
    const label = isZh() ? "本轮实时模型未完成" : "No live model completed this turn";
    return failures ? `${label} · ${failures}` : label;
  }
  return "";
}

function formatProviderSourceChip(metrics, fallbackModelUsed = null) {
  const m = metrics || {};
  const callStatus = m.model_call_status;
  const modelUsed = m.model_used || fallbackModelUsed;
  const answerSrc = m.answer_source || m.narrative_source;
  if (callStatus === "REPLAYED" || m.recorded_metrics) {
    return `<span class="pill pill-amber mono">Replay · ${escapeHtml(modelUsed || "Recorded")}</span>`;
  }
  if (callStatus === "SUCCEEDED" && modelUsed) {
    const srcHint = answerSrc === "MODEL_SELECTED_LOCAL_WORDING" ? " · Grounded" : "";
    return `<span class="pill pill-blue mono">Live · ${escapeHtml(modelUsed)}${srcHint}</span>`;
  }
  if (answerSrc === "LOCAL_EVIDENCE" || callStatus === "DEGRADED" || callStatus === "NOT_REQUIRED") {
    return `<span class="pill pill-slate mono">Local Deterministic</span>`;
  }
  if (modelUsed) {
    return `<span class="pill pill-blue mono">${escapeHtml(modelUsed)}</span>`;
  }
  return "";
}

function renderCalendarWarningBanner(warning) {
  if (!warning) return "";
  const msg = isZh() ? (warning.message_zh || warning.message_en) : (warning.message_en || warning.message_zh);
  const rec = warning.recommended_compare ? ` · Recommended: ${String(warning.recommended_compare).toUpperCase()}` : "";
  return `
    <div class="banner banner-warn">
      <div><strong>${tr("calendarWarningTitle")}</strong> ${escapeHtml(msg || "")}<span class="mono" style="font-weight:700;">${escapeHtml(rec)}</span></div>
      <span class="pill pill-amber mono">${escapeHtml(warning.code || "CALENDAR_BOUNDARY_WARNING")}</span>
    </div>
  `;
}

function canOpenConversation() {
  return state.health?.general_chat === true && state.execMode.startsWith("live_");
}

function syncMessagesFromSnapshot(snapshot) {
  const conv = (snapshot && Array.isArray(snapshot.conversation_messages)) ? snapshot.conversation_messages : [];
  const evMap = (snapshot && snapshot.evidences) || {};
  state.messages = conv.map((m) => {
    if (m.role === "user") return { role: "user", text: m.text || "" };
    const claimEvIds = [...new Set((m.claims || []).map((c) => c.evidence_id).filter((id) => evMap[id]))];
    const newEvs = {};
    for (const eid of claimEvIds) newEvs[eid] = evMap[eid];
    return {
      role: "agent",
      turn_id: m.turn_id,
      assistant_message: m.assistant_message || m.text || "",
      new_evidences: newEvs,
      claims: m.claims || [],
      metrics: m.metrics || null
    };
  });
}

function renderTopbar() {
  const modeOptions = state.backendReachable ? [
    { v: "live_primary", lbl: `${tr("modeLivePrimary")} (${state.health?.primary_model || "deepseek-flash"})` },
    { v: "live_fallback", lbl: `${tr("modeLiveFallback")} (${state.health?.fallback_model || "glm-5.3-flash"})` },
    { v: "server_replay", lbl: tr("modeServerReplay") }
  ] : [
    { v: "offline_preview", lbl: tr("modeOfflinePreview") }
  ];

  const badgeHtml = state.execMode === "offline_preview"
    ? `<span class="pill pill-slate">● PREVIEW</span>`
    : (state.execMode === "server_replay"
      ? `<span class="pill pill-amber">● REPLAY</span>`
      : `<span class="pill pill-green">● LIVE</span>`);

  return `
    <header class="topbar">
      <div class="topbar-left">
        <div class="brand">
          <span class="brand-mark">AL</span>
          <div class="brand-stack">
            <span>${tr("brandName")}</span>
            <span class="brand-sub">${tr("brandSub")}</span>
          </div>
        </div>
        <span class="project-chip mono">ADX_CrossMedia_Monetization</span>
        <nav class="seg-tabs" role="tablist">
          <button class="seg-btn ${state.view === "monitor" ? "active" : ""}" data-action="switch-view" data-view="monitor">${tr("tabMonitor")}</button>
          <button class="seg-btn ${state.view === "investigate" ? "active" : ""}" data-action="switch-view" data-view="investigate">${tr("tabInvestigate")}</button>
          <button class="seg-btn ${state.view === "eval" ? "active" : ""}" data-action="switch-view" data-view="eval">${tr("tabEval")}</button>
        </nav>
      </div>

      <div class="topbar-right">
        <select class="select-ctrl" data-change="mode-select" aria-label="Execution Mode">
          ${modeOptions.map((o) => `<option value="${o.v}" ${state.execMode === o.v ? "selected" : ""}>${escapeHtml(o.lbl)}</option>`).join("")}
        </select>
        ${badgeHtml}
        <button class="btn btn-sm" data-action="toggle-lang">${tr("langToggle")}</button>
      </div>
    </header>
    ${state.execMode === "server_replay" ? `
      <div class="banner banner-replay">
        <div><strong>${tr("replayBannerTitle")}</strong> — ${fmtRichText(tr("replayBannerDesc"))}</div>
        <button class="btn btn-sm" data-action="switch-live">Switch to Live API</button>
      </div>
    ` : ""}
    ${state.execMode === "offline_preview" ? `
      <div class="banner banner-warn">
        <div><strong>${tr("previewBannerTitle")}</strong> — ${fmtRichText(tr("previewBannerDesc"))}</div>
      </div>
    ` : ""}
  `;
}

function getAvailableMonths() {
  const months = new Set();
  for (const c of state.cases) {
    const iso = extractIsoDate(c);
    if (iso) months.add(iso.slice(0, 7));
  }
  return [...months].sort();
}

function syncCalendarMonthToDataset(datasetId = state.datasetId) {
  const c = state.cases.find((item) => item.case_id === datasetId);
  const iso = extractIsoDate(c);
  const fallbackMonth = getAvailableMonths().slice(-1)[0] || "2026-11";
  const targetYm = iso ? iso.slice(0, 7) : fallbackMonth;
  const [y, m] = targetYm.split("-").map(Number);
  state.calYear = y;
  state.calMonth = m;
}

function renderCalendarPopover() {
  const dateMap = {};
  for (const c of state.cases) {
    const iso = extractIsoDate(c);
    if (iso) dateMap[iso] = c;
  }
  if (!state.calYear || !state.calMonth) syncCalendarMonthToDataset();
  const year = state.calYear || 2026;
  const month = state.calMonth || 11;
  const ym = `${year}-${String(month).padStart(2, "0")}`;
  const months = getAvailableMonths();
  const ymIdx = months.indexOf(ym);
  const canPrev = ymIdx > 0 || (ymIdx === -1 && months.length && ym > months[0]);
  const canNext = ymIdx !== -1 ? ymIdx < months.length - 1 : (months.length && ym < months[months.length - 1]);

  const monthNamesEn = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const monthTitle = isZh() ? `${year} 年 ${month} 月` : `${monthNamesEn[month - 1]} ${year}`;
  const weekdays = isZh()
    ? ["日", "一", "二", "三", "四", "五", "六"]
    : ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

  const firstWeekday = new Date(year, month - 1, 1).getDay();
  const daysInMonth = new Date(year, month, 0).getDate();
  const cells = [];
  for (let i = 0; i < firstWeekday; i++) {
    cells.push(`<span class="cal-cell"></span>`);
  }
  let monthAvailCount = 0;
  for (let day = 1; day <= daysInMonth; day++) {
    const iso = `${ym}-${String(day).padStart(2, "0")}`;
    const c = dateMap[iso];
    if (!c) {
      cells.push(`<span class="cal-cell cal-cell--disabled">${day}</span>`);
    } else {
      monthAvailCount += 1;
      const isActive = state.datasetId === c.case_id;
      const dotCls = c.freshness !== "COMPLETE" ? "cal-dot--lag" : "cal-dot--ok";
      cells.push(`
        <button
          type="button"
          class="cal-cell cal-cell--available ${isActive ? "cal-cell--active" : ""}"
          data-action="select-date"
          data-case="${escapeHtml(c.case_id)}"
          title="${escapeHtml(iso)} (${escapeHtml(c.case_id)})"
        >
          <span>${day}</span>
          <span class="cal-dot ${dotCls}"></span>
        </button>
      `);
    }
  }

  return `
    <div class="cal-popover" role="dialog" aria-label="Select monitoring date">
      <div class="cal-head">
        <div class="cal-nav-group">
          <button type="button" class="cal-nav-btn" data-action="cal-prev-month" ${canPrev ? "" : "disabled"} aria-label="Previous month">◀</button>
          <span class="cal-month-title">${escapeHtml(monthTitle)}</span>
          <button type="button" class="cal-nav-btn" data-action="cal-next-month" ${canNext ? "" : "disabled"} aria-label="Next month">▶</button>
        </div>
        <span class="mono" style="font-size:11px; color:var(--muted);">${monthAvailCount} / ${Object.keys(dateMap).length}d</span>
      </div>
      <div class="cal-weekdays">
        ${weekdays.map((w) => `<div class="cal-weekday">${w}</div>`).join("")}
      </div>
      <div class="cal-grid">
        ${cells.join("")}
      </div>
      <div class="cal-legend">
        <span><span class="cal-dot cal-dot--ok" style="display:inline-block; vertical-align:middle; margin-right:4px;"></span>${tr("calLegendOk")}</span>
        <span><span class="cal-dot cal-dot--lag" style="display:inline-block; vertical-align:middle; margin-right:4px;"></span>${tr("calLegendLag")}</span>
      </div>
    </div>
  `;
}

function filteredMonitorRows(rows) {
  let list = rows || [];
  if (state.monitorFilterAnomaly) {
    list = list.filter((r) => r.status === "CHECKED_ANOMALY" || r.status === "MISSING_DATA");
  }
  const q = (state.monitorSearch || "").trim().toLowerCase();
  if (q) {
    list = list.filter((r) => String(r.segment || "").toLowerCase().includes(q));
  }
  return list;
}

function renderBreakdownRowsHtml(rows) {
  const filtered = filteredMonitorRows(rows);
  if (!filtered.length) {
    return `<tr><td colspan="6" style="text-align:center; color:var(--muted); padding:18px;">${isZh() ? "没有匹配当前筛选条件的切片。" : "No matching segments."}</td></tr>`;
  }
  return filtered.map((r) => {
    const hasDelta = r.delta_cny !== null && r.delta_cny !== undefined;
    const isBad = r.status === "CHECKED_ANOMALY" && hasDelta && r.delta_cny < 0;
    const isGain = r.status === "CHECKED_ANOMALY" && hasDelta && r.delta_cny > 0;
    const deltaCls = isBad ? "delta-bad" : (isGain ? "delta-good" : (r.status === "MISSING_DATA" ? "delta-warn" : "delta-neutral"));
    const deltaCell = hasDelta ? `${fmtSignedCny(r.delta_cny)} (${fmtPct(r.delta_pct)})` : "—";
    const shareNum = r.gross_abs_share_pct === null || r.gross_abs_share_pct === undefined ? null : Number(r.gross_abs_share_pct);
    const barFillCls = hasDelta && r.delta_cny > 0 ? "share-bar-fill--pos" : (hasDelta && r.delta_cny < 0 ? "share-bar-fill--neg" : "");
    return `
      <tr>
        <td class="mono" style="font-weight:600">${escapeHtml(r.segment)}</td>
        <td class="num-right">${fmtCny(r.baseline_cny)}</td>
        <td class="num-right">${fmtCny(r.current_cny)}</td>
        <td class="num-right ${deltaCls}" style="font-weight:700">${escapeHtml(deltaCell)}</td>
        <td class="num-right">
          ${shareNum === null ? `<span class="mono" style="color:var(--muted)">—</span>` : `
            <div class="share-bar-wrap">
              <div class="share-bar-bg"><div class="share-bar-fill ${barFillCls}" style="width:${Math.min(100, Math.max(2, shareNum)).toFixed(1)}%"></div></div>
              <span>${shareNum.toFixed(1)}%</span>
            </div>
          `}
        </td>
        <td class="num-right">
          <button class="btn btn-sm ${r.status === "CHECKED_ANOMALY" ? "btn-ask-bad" : ""}" data-action="investigate-slice" data-dim="${escapeHtml(state.dimTab)}" data-target="${escapeHtml(r.segment)}">${tr("btnAsk")}</button>
        </td>
      </tr>
    `;
  }).join("");
}

function renderMonitorView() {
  const d = state.dashboard;
  if (!d) return `<div class="card">Loading dashboard…</div>`;
  const k = d.kpis || {};
  const isLag = d.freshness_status !== "COMPLETE";
  const revStatus = isLag ? "warn" : (k.net_delta_pct !== null && k.net_delta_pct <= -4.2 ? "bad" : (k.net_delta_pct !== null && k.net_delta_pct >= 4.2 ? "good" : "neutral"));
  const iprStatus = k.ipr_delta_pct !== null && k.ipr_delta_pct <= -4.2 ? "bad" : (isLag ? "warn" : "neutral");
  const imprStatus = k.impressions_delta_pct !== null && k.impressions_delta_pct <= -4.2 ? "bad" : (isLag ? "warn" : "neutral");

  const iprValStr = (k.impressions_total != null && k.requests_total)
    ? `${((k.impressions_total / k.requests_total) * 100).toFixed(2)}%`
    : "—";

  const revDeltaStr = (k.net_delta_cny === null || k.net_delta_cny === undefined)
    ? (isZh() ? "—（暂缺对比）" : "— (Unavailable)")
    : `${fmtSignedCny(k.net_delta_cny)} (${fmtPct(k.net_delta_pct)})`;

  const reqStatus = isLag
    ? "warn"
    : (k.requests_delta_pct !== null && k.requests_delta_pct !== undefined && Math.abs(k.requests_delta_pct) >= 8 ? "bad" : "neutral");
  const ecpmStatus = isLag
    ? "warn"
    : (k.ecpm_delta_pct !== null && k.ecpm_delta_pct <= -5
      ? "bad"
      : (k.ecpm_delta_pct !== null && k.ecpm_delta_pct >= 1 ? "good" : "neutral"));

  const cards = [
    {
      label: isZh() ? "项目总收入" : "Total Revenue",
      val: fmtCny(k.total_revenue_cny),
      delta: revDeltaStr,
      sub: `${isZh() ? "基线" : "Base"}: ${fmtCny(k.baseline_revenue_cny)}`,
      status: revStatus,
      spark: k.spark_rev,
      ask: true,
      target: "Total Revenue"
    },
    {
      label: isZh() ? "有效广告请求" : "Ad Requests",
      val: k.requests_total != null ? `${(k.requests_total / 1e6).toFixed(2)}M` : "—",
      delta: fmtPct(k.requests_delta_pct),
      sub: `${d.date_label}`,
      status: reqStatus,
      spark: k.spark_req,
      ask: reqStatus === "bad" || reqStatus === "warn",
      target: "Ad Requests"
    },
    {
      label: isZh() ? "有效展示量" : "Impressions",
      val: k.impressions_total != null ? `${(k.impressions_total / 1e6).toFixed(2)}M` : "—",
      delta: fmtPct(k.impressions_delta_pct),
      sub: `${d.date_label}`,
      status: imprStatus,
      spark: k.spark_imp,
      ask: imprStatus === "bad" || imprStatus === "warn",
      target: "Impressions"
    },
    {
      label: isZh() ? "每请求展示 (IPR)" : "Impr / Req (IPR)",
      val: iprValStr,
      delta: fmtPct(k.ipr_delta_pct),
      sub: isZh() ? "展示/请求转化率" : "Impr / Request ratio",
      status: iprStatus,
      spark: k.spark_ipr,
      ask: iprStatus === "bad" || iprStatus === "warn",
      target: "IPR Collapse"
    },
    {
      label: "eCPM",
      val: fmtCny(k.ecpm_cny, 2),
      delta: fmtPct(k.ecpm_delta_pct),
      sub: isZh() ? "千次展示收入" : "Revenue per 1k impr",
      status: ecpmStatus,
      spark: k.spark_ecpm,
      ask: ecpmStatus === "bad" || ecpmStatus === "warn",
      target: "eCPM"
    }
  ];

  const rows = (d.breakdowns && d.breakdowns[state.dimTab]) || [];
  const activeCase = state.cases.find((c) => c.case_id === state.datasetId);
  const currentIso = extractIsoDate(activeCase) || d.date_label || state.datasetId;
  const compareModeLabel = d.compare_mode_used === "dod"
    ? tr("comparePreviousDay")
    : `${tr("compareWindowActual")}: ${d.baseline_date_label}`;

  return `
    <div class="stack">
      <div class="monitor-toolbar">
        <div class="toolbar-left">
          <div>
            <div class="card-title" style="font-size:15px;">${tr("monitorTitle")}</div>
            <div class="card-sub">${tr("monitorSubtitle")}</div>
          </div>
        </div>
        <div class="toolbar-right">
          <div class="cal-wrap">
            <button type="button" class="cal-trigger" data-action="toggle-calendar" aria-expanded="${state.calendarOpen ? "true" : "false"}">
              <span>📅</span>
              <span class="mono">${escapeHtml(currentIso)}</span>
              <span style="font-size:10px; color:var(--muted);">▾</span>
            </button>
            ${state.calendarOpen ? renderCalendarPopover() : ""}
          </div>
          <span class="compare-badge">
            <span>${escapeHtml(compareModeLabel)}</span>
            <span class="mono" style="color:var(--muted);">(${escapeHtml(d.date_label)} vs ${escapeHtml(d.baseline_date_label)})</span>
          </span>
          <span class="pill ${isLag ? "pill-amber" : "pill-green"}">${isLag ? tr("freshLag") : tr("freshReady")}</span>
          <button class="btn btn-primary" data-action="start-investigation">${tr("btnEnterInvestigate")}</button>
        </div>
      </div>

      ${renderCalendarWarningBanner(d.calendar_warning)}

      ${d.offsetting_detected ? `
        <div class="banner banner-warn">
          <div><strong>${tr("offsetAlertTitle")}</strong> ${tr("offsetAlertDesc")}</div>
          <button class="btn btn-sm btn-ask-warn" data-action="start-investigation">${tr("btnAsk")}</button>
        </div>
      ` : ""}

      ${isLag ? `
        <div class="banner banner-error">
          <div><strong>${escapeHtml(isZh() ? (d.freshness_message_zh || d.freshness_message) : (d.freshness_message_en || d.freshness_message))}</strong></div>
          <button class="btn btn-sm btn-ask-bad" data-action="start-investigation">${tr("btnAsk")}</button>
        </div>
      ` : ""}

      <div class="kpi-grid">
        ${cards.map((c) => `
          <div class="kpi-card kpi-card--${c.status}">
            <div class="kpi-top">
              <span class="kpi-label">${escapeHtml(c.label)}</span>
              ${c.ask ? `<button class="btn btn-sm ${c.status === "warn" ? "btn-ask-warn" : "btn-ask-bad"}" data-action="investigate-slice" data-target="${escapeHtml(c.target)}">${tr("btnAsk")}</button>` : ""}
            </div>
            <div class="kpi-bottom">
              <div>
                <div class="kpi-value tabular-nums">${escapeHtml(c.val)}</div>
                <div class="kpi-delta tabular-nums delta-${c.status}">${escapeHtml(c.delta)}</div>
                <div class="kpi-sub tabular-nums">${escapeHtml(c.sub)}</div>
              </div>
              ${miniSparkSvg(c.spark, c.status)}
            </div>
          </div>
        `).join("")}
      </div>

      <div class="monitor-charts-grid">
        <div class="card">
          <div class="card-header">
            <div>
              <h3 class="card-title">${tr("chartTrendTitle")}</h3>
              <div class="card-sub">${escapeHtml(d.date_label)} vs ${escapeHtml(d.baseline_date_label)}</div>
            </div>
            <div class="seg-tabs">
              <button class="seg-btn ${state.monitorChartMetric === "revenue" ? "active" : ""}" data-action="set-monitor-metric" data-metric="revenue">${tr("metricTabRevenue")}</button>
              <button class="seg-btn ${state.monitorChartMetric === "delta" ? "active" : ""}" data-action="set-monitor-metric" data-metric="delta">${tr("metricTabDelta")}</button>
              <button class="seg-btn ${state.monitorChartMetric === "ipr" ? "active" : ""}" data-action="set-monitor-metric" data-metric="ipr">${tr("metricTabIpr")}</button>
            </div>
          </div>
          <div id="chart-daily-trend" class="chart-box"></div>
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h3 class="card-title">${tr("chartContribTitle")}</h3>
              <div class="card-sub">${tr("chartContribSub")}</div>
            </div>
            <span class="pill pill-slate mono">${escapeHtml(state.dimTab)}</span>
          </div>
          <div id="chart-monitor-contrib" class="chart-box"></div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div style="display:flex; flex-wrap:wrap; align-items:center; gap:10px;">
            <h3 class="card-title">${tr("breakdownTitle")}</h3>
            <div class="seg-tabs">
              ${[
                ["placement_id", tr("dimPlacement")],
                ["dsp_id", tr("dimDsp")],
                ["media_type", tr("dimMedia")],
                ["placement_x_dsp", tr("dimCross")]
              ].map(([kdim, lbl]) => `
                <button class="seg-btn ${state.dimTab === kdim ? "active" : ""}" data-action="set-dim" data-dim="${kdim}">${lbl}</button>
              `).join("")}
            </div>
          </div>
          <div class="table-toolbar">
            <div class="seg-tabs">
              <button class="seg-btn ${!state.monitorFilterAnomaly ? "active" : ""}" data-action="toggle-anomaly-filter" data-only="0">${tr("filterAll")}</button>
              <button class="seg-btn ${state.monitorFilterAnomaly ? "active" : ""}" data-action="toggle-anomaly-filter" data-only="1">${tr("filterAnomalies")}</button>
            </div>
            <input id="monitor-search-input" class="filter-search" type="text" value="${escapeHtml(state.monitorSearch)}" placeholder="${escapeHtml(tr("searchPlaceholder"))}" data-input="monitor-search" />
          </div>
        </div>
        <div class="table-wrap">
          <table class="data-table tabular-nums">
            <thead>
              <tr>
                <th>${tr("colSegment")}</th>
                <th class="num-right">${tr("colBaseline")}</th>
                <th class="num-right">${tr("colCurrent")}</th>
                <th class="num-right">${tr("colDelta")}</th>
                <th class="num-right">${tr("colShare")}</th>
                <th class="num-right">${tr("colAction")}</th>
              </tr>
            </thead>
            <tbody id="monitor-breakdown-tbody">
              ${renderBreakdownRowsHtml(rows)}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
}

function formatFactValue(key, val) {
  if (val === null || val === undefined) return "null";
  if (Array.isArray(val)) {
    if (["hours", "baseline_revenue_cny", "current_revenue_cny", "baseline_ipr", "current_ipr"].includes(key)) {
      return `[${val.length} hourly points — plotted in chart]`;
    }
    if (key === "required_field_scopes") {
      return `[${val.length} scoped missing field entries]`;
    }
    if (key === "rows" && val.length && typeof val[0] === "object" && "segment" in val[0]) {
      return val.map((r) => `${r.segment}: ${fmtSignedCny(r.delta_cny)} (${fmtPct(r.delta_pct)})`).join(" | ");
    }
    return JSON.stringify(val);
  }
  if (typeof val === "object") return JSON.stringify(val);
  return String(val);
}

function formatQueryCell(col, val) {
  if (val === null || val === undefined) return "—";
  const c = String(col).toLowerCase();
  if (c.includes("_cny")) return fmtCny(val, 2);
  if (c.includes("_pct")) return `${Number(val).toFixed(2)}%`;
  if (typeof val === "number" && Number.isInteger(val)) return val.toLocaleString("en-US");
  return String(val);
}

function formatDeltaCell(col, val) {
  if (val === null || val === undefined) return "—";
  const c = String(col).toLowerCase();
  if (c.includes("_cny")) return fmtSignedCny(val, 2);
  if (c.includes("_pct")) return fmtPct(val, true);
  if (typeof val === "number" && Number.isInteger(val)) {
    return (val > 0 ? "+" : "") + val.toLocaleString("en-US");
  }
  return String(val);
}

function renderQueryMetricsSqlSource(ev) {
  const facts = ev.structured_facts || {};
  const qp = ev.query_params || {};
  const cols = Array.isArray(facts.columns) ? facts.columns : [];
  const rows = Array.isArray(facts.rows) ? facts.rows : [];
  const deltas = facts.delta_values && typeof facts.delta_values === "object" ? Object.entries(facts.delta_values) : [];
  const largest = facts.largest_absolute_change || {};
  const largestRowIds = new Set([].concat(...Object.values(largest)));
  const unmatched = Array.isArray(facts.unmatched_cohorts) ? facts.unmatched_cohorts : [];
  const missingNote = facts.missing_record_note;

  const sqlText = facts.executed_sql
    || `SELECT ${cols.join(", ") || "*"}\nFROM ${facts.source === "change_logs" ? "change_logs" : "clean_metrics"}\nWHERE case_id = '${qp.case_id || "active"}'${Array.isArray(qp.dates) && qp.dates.length ? ` AND date IN (${qp.dates.map((d) => `'${d}'`).join(", ")})` : ""}${qp.hour_start !== undefined ? ` AND hour BETWEEN ${qp.hour_start} AND ${qp.hour_end}` : ""}${qp.scope && Object.keys(qp.scope).length ? ` AND ${Object.entries(qp.scope).map(([k, v]) => `${k} = '${v}'`).join(" AND ")}` : ""}${Array.isArray(qp.group_by) && qp.group_by.length ? `\nGROUP BY date, ${qp.group_by.join(", ")}` : ""}\nLIMIT 100;`;

  const deltaCols = deltas.length
    ? Object.keys(deltas[0][1]).filter((k) => !["baseline_date", "current_date"].includes(k))
    : [];

  return `
    <div class="source-box">
      <div class="source-meta mono">
        <span><b>evidence_id:</b> ${escapeHtml(ev.evidence_id)}</span>
        <span><b>tool:</b> ${escapeHtml(ev.tool_name)}</span>
        <span><b>window:</b> ${escapeHtml(ev.window)}</span>
        <span><b>rows:</b> ${rows.length}</span>
      </div>

      <div class="sql-audit-box">
        <div class="sql-audit-head">
          <span class="sql-badge mono">${tr("sqlAuditTitle")}</span>
          <span class="mono" style="font-size:10.5px; color:#94a3b8;">${escapeHtml(tr("sqlSpecLabel"))}</span>
        </div>
        <pre class="sql-code">${escapeHtml(sqlText)}</pre>
        ${Array.isArray(facts.sql_parameters) && facts.sql_parameters.length ? `
          <div class="mono" style="margin-top:4px; font-size:10.5px; color:#94a3b8;">params: ${escapeHtml(JSON.stringify(facts.sql_parameters))}</div>
        ` : ""}
      </div>

      ${cols.length && rows.length ? `
        <div class="table-wrap">
          <table class="query-result-table tabular-nums">
            <thead>
              <tr>
                ${cols.map((col) => `<th>${escapeHtml(col)}</th>`).join("")}
              </tr>
            </thead>
            <tbody>
              ${rows.map((r) => `
                <tr>
                  ${cols.map((col) => `<td class="${typeof r[col] === "number" ? "num-right mono" : "mono"}">${escapeHtml(formatQueryCell(col, r[col]))}</td>`).join("")}
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      ` : `<div class="card-sub">${isZh() ? "该查询返回 0 行记录。" : "Query returned 0 rows."}</div>`}

      ${deltas.length && deltaCols.length ? `
        <div style="margin-top:8px;">
          <div style="font-size:11.5px; font-weight:700; color:var(--navy); margin-bottom:4px;">${tr("sqlDeltasTitle")}</div>
          <div class="table-wrap">
            <table class="query-result-table tabular-nums">
              <thead>
                <tr>
                  <th>id</th>
                  ${deltaCols.map((col) => `<th>Δ ${escapeHtml(col)}</th>`).join("")}
                </tr>
              </thead>
              <tbody>
                ${deltas.map(([did, drow]) => `
                  <tr class="${largestRowIds.has(did) ? "query-result-row--highlight" : ""}">
                    <td class="mono">${escapeHtml(did)}${largestRowIds.has(did) ? " ★" : ""}</td>
                    ${deltaCols.map((col) => `<td class="${typeof drow[col] === "number" ? "num-right mono" : "mono"}">${escapeHtml(formatDeltaCell(col, drow[col]))}</td>`).join("")}
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      ` : ""}

      ${(unmatched.length || missingNote) ? `
        <div class="missing-record-note">
          <div><strong>⚠️ ${tr("missingRecordTitle")}</strong></div>
          ${missingNote ? `<div>${escapeHtml(missingNote)}</div>` : ""}
          ${unmatched.length ? `<div class="mono" style="margin-top:4px; font-size:11px;">unmatched_cohorts: ${escapeHtml(JSON.stringify(unmatched))}</div>` : ""}
        </div>
      ` : ""}
    </div>
  `;
}

function renderEvidenceSourceTable(ev) {
  const facts = ev.structured_facts || {};
  if (ev.tool_name === "query_metrics_sql" || (Array.isArray(facts.columns) && Array.isArray(facts.rows))) {
    return renderQueryMetricsSqlSource(ev);
  }
  const entries = Object.entries(facts);
  return `
    <div class="source-box">
      <div class="source-meta mono">
        <span><b>evidence_id:</b> ${escapeHtml(ev.evidence_id)}</span>
        <span><b>tool:</b> ${escapeHtml(ev.tool_name)}</span>
        <span><b>window:</b> ${escapeHtml(ev.window)}</span>
        <span><b>grain:</b> ${escapeHtml(ev.grain)}</span>
      </div>
      <table class="mini-table tabular-nums">
        <thead>
          <tr><th>Field / Key</th><th>Value (Deterministic DuckDB / Tool Output)</th></tr>
        </thead>
        <tbody>
          ${entries.map(([k, v]) => `
            <tr>
              <td class="mono">${escapeHtml(k)}</td>
              <td class="mono" style="word-break:break-word">${escapeHtml(formatFactValue(k, v))}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    </div>
  `;
}

function renderWorkflowStepper(s) {
  if (!s || s.conversation_only) return "";
  const evList = Object.values(s.evidences || {});
  const hasQuality = s.data_gate !== undefined;
  const qualityFail = s.data_gate === "DATA_INCOMPLETE" || s.assessment_status === "DATA_INCOMPLETE";
  const hasMetrics = evList.some((e) => ["rank_segments", "decompose_revenue_lmdi", "inspect_mix_vs_rate"].includes(e.tool_name));
  const hasCausal = evList.some((e) => ["detect_onset_timeseries", "search_change_logs"].includes(e.tool_name));
  const hasSql = evList.some((e) => e.tool_name === "query_metrics_sql");

  let boundaryCls = "wf-step--idle";
  let boundaryTag = "";
  if (s.status === "AWAITING_SUPPLEMENT") {
    boundaryCls = "wf-step--warn";
    boundaryTag = isZh() ? " · 缺数停步" : " · Stopped";
  } else if (s.assessment_status === "EXTERNAL_EVIDENCE_REQUIRED") {
    boundaryCls = "wf-step--warn";
    boundaryTag = isZh() ? " · 外部边界" : " · External";
  } else if (s.assessment_status === "STAGE_IDENTIFIED") {
    boundaryCls = "wf-step--done";
    boundaryTag = isZh() ? " · 6因子闭环" : " · Confirmed";
  } else if (s.status === "COMPLETED") {
    boundaryCls = "wf-step--done";
  }

  return `
    <div class="workflow-stepper" aria-label="Analytical Workflow">
      <span class="wf-step ${qualityFail ? "wf-step--warn" : (hasQuality ? "wf-step--done" : "wf-step--idle")}">${qualityFail ? "⚠️" : "✓"} ${tr("wfStepQuality")}</span>
      <span class="wf-arrow">→</span>
      <span class="wf-step ${hasMetrics ? "wf-step--done" : "wf-step--idle"}">${hasMetrics ? "✓" : "·"} ${tr("wfStepMetrics")}</span>
      <span class="wf-arrow">→</span>
      <span class="wf-step ${hasCausal ? "wf-step--done" : "wf-step--idle"}">${hasCausal ? "✓" : "·"} ${tr("wfStepCausal")}</span>
      <span class="wf-arrow">→</span>
      <span class="wf-step ${boundaryCls}">${boundaryCls === "wf-step--warn" ? "🛑" : (boundaryCls === "wf-step--done" ? "✓" : "·")} ${tr("wfStepBoundary")}${escapeHtml(boundaryTag)}</span>
      ${hasSql ? `
        <span class="wf-arrow">+</span>
        <span class="wf-step wf-step--sql">🔎 ${tr("wfStepSql")}</span>
      ` : ""}
    </div>
  `;
}

function renderInvestigateView() {
  const s = state.snapshot;
  const ledger = (s && s.check_ledger) || [];
  const evidences = (s && s.evidences) || {};
  const evList = Object.values(evidences);
  const canBranchV1 = Boolean(state.rootV1RunId && s && s.snapshot_version > 1);
  const missingReq = s && s.missing_data_request;
  const supportsCsvUpload = !(missingReq && missingReq.supports_csv_upload === false);
  const csvDisabled = !s || s.conversation_only || state.isStreaming || state.isSending || !supportsCsvUpload;
  const chatDisabled = (!s && !canOpenConversation()) || state.isStreaming || state.isSending;
  const handoffs = (s?.executive_summary?.handoffs && s.executive_summary.handoffs.length)
    ? s.executive_summary.handoffs
    : (s?.executive_summary?.handoff ? [s.executive_summary.handoff] : []);
  const agentFindings = s && s.executive_summary && s.executive_summary.agent_findings;
  const narrative = s && s.executive_summary && s.executive_summary.narrative;
  const headline = s && s.executive_summary && s.executive_summary.headline;
  const isModelDegraded = s && ["DEGRADED", "NOT_CONFIGURED"].includes(s.model_call_status);
  const runFallbackMsg = fallbackReasonBanner(s?.metrics, s?.model_used);
  const initialProviderChip = s ? formatProviderSourceChip(
    {
      model_call_status: s.model_call_status,
      model_used: s.model_used,
      narrative_source: s.executive_summary?.narrative_source,
      recorded_metrics: s.metrics?.recorded_metrics
    },
    s.model_used
  ) : "";

  const activeCase = state.cases.find((c) => c.case_id === (s?.case_id || state.datasetId));
  const dateDisplay = extractIsoDate(activeCase) || s?.case_id || state.datasetId;
  const statusPillCode = s?.assessment_status || s?.status || "RUNNING";
  const friendlyStatus = s ? humanStatusText(state.lang, s.status, s.assessment_status) : (isZh() ? "待启动" : "Ready");

  const hyps = (s && s.hypotheses) || [];
  const workbenchChartsActive = state.workbenchTab === "charts";
  const workbenchHypsActive = state.workbenchTab === "hypotheses";
  const workbenchAuditActive = state.workbenchTab === "audit";

  return `
    <div class="stack">
      <div class="investigate-topbar">
        <div class="investigate-topbar-left">
          <button class="btn btn-sm" data-action="switch-view" data-view="monitor">${tr("btnBackMonitor")}</button>
          <span class="mono" style="font-weight:800; font-size:14.5px;">${escapeHtml(dateDisplay)}</span>
          <span class="pill pill-slate mono">${escapeHtml(s?.case_id || state.datasetId)}</span>
          ${s ? statusPillHtml(statusPillCode, friendlyStatus) : ""}
          ${initialProviderChip}
          ${runFallbackMsg ? `<span class="pill pill-amber">⚠️ ${escapeHtml(runFallbackMsg)}</span>` : ""}
        </div>
        <div class="investigate-topbar-right">
          ${canBranchV1 ? `<button class="btn btn-sm btn-primary" data-action="branch-v1">${tr("btnBranchV1")}</button>` : ""}
          ${s && !s.conversation_only ? `<button class="btn btn-sm" data-action="copy-ticket">${state.copiedTicket ? tr("copiedTicket") : tr("btnExportTicket")}</button>` : ""}
          ${(s || state.isStreaming || state.messages.length || state.errorBanner)
            ? `<button class="btn btn-sm" data-action="reset-investigation">${tr("btnReset")}</button>`
            : ""}
        </div>
      </div>

      ${renderWorkflowStepper(s)}

      ${renderCalendarWarningBanner(s?.calendar_warning)}

      ${isModelDegraded ? `
        <div class="banner banner-warn">
          <div><strong>${tr("degradedBannerTitle")}</strong> — <span class="mono">${escapeHtml(s.model_call_status)}</span>.</div>
        </div>
      ` : ""}

      ${s?.recorded_from_run_id ? `
        <div class="banner banner-info" style="padding:7px 12px; font-size:12px;">
          <div>Replaying verified recording <span class="mono"><b>${escapeHtml(s.recorded_from_run_id)}</b></span></div>
        </div>
      ` : ""}

      ${state.errorBanner ? `
        <div class="banner banner-error">
          <div>
            <strong>${escapeHtml(state.errorBanner.error_code || tr("guardrail422Title"))}</strong>:
            ${escapeHtml(state.errorBanner.message || tr("guardrail422Note"))}
            ${state.execMode === "server_replay" && state.errorBanner.error_code === "NO_RECORDED_RUN"
              ? `<button class="btn btn-sm btn-primary" style="margin-left:10px;" data-action="run-verified-replay">${tr("replayQuickRunBtn")}</button>`
              : ""}
          </div>
          <button class="btn btn-sm" data-action="dismiss-error">✕</button>
        </div>
      ` : ""}

      ${state.partialBanner ? `
        <div class="banner banner-warn">
          <div>
            <strong>${tr("partialWarnTitle")}</strong> —
            Coverage <span class="mono">${((state.partialBanner.coverage_ratio || 0) * 100).toFixed(1)}%</span>
            (${state.partialBanner.covered_keys_count}/${state.partialBanner.expected_keys_count} keys).
            Missing: <span class="mono">${(state.partialBanner.missing_fields || []).join(", ")}</span>
          </div>
          <button class="btn btn-sm" data-action="dismiss-partial">✕</button>
        </div>
      ` : ""}

      <div class="copilot-grid">
        <div class="chat-card">
          <div class="chat-head">
            <div>
              <span class="card-title">${tr("copilotTitle")}</span>
              <span class="card-sub" style="margin-left:8px;">${tr("copilotSubtitle")}</span>
            </div>
            ${state.isStreaming ? `<span class="pill pill-blue"><span class="pulse-dot"></span> Analyzing…</span>` : ""}
          </div>

          <div class="chat-thread" id="stream-scroll">
            ${!s && !state.isStreaming ? `
              <div style="padding:36px 20px; text-align:center;">
                <div style="font-size:16px; font-weight:800; color:var(--navy); margin-bottom:6px;">${tr("streamEmptyTitle")} · ${escapeHtml(dateDisplay)}</div>
                <div class="card-sub" style="max-width:480px; margin:0 auto 16px;">${canOpenConversation()
                  ? (isZh() ? "可以直接在底部对话或提问任意指标，也可以点击启动完整的标准化 AI 排查。" : "Ask any ad-hoc data question below, or start the full governed investigation.")
                  : tr("streamEmptyDesc")}</div>
                <button class="btn btn-primary" data-action="start-investigation">${tr("btnStartNow")}</button>
              </div>
            ` : ""}

            ${state.isStreaming ? (() => {
              const steps = state.liveEvents;
              const latest = steps[steps.length - 1];
              const activeText = latest ? humanStepLabel(latest) : (state.workKind === "supplement" ? tr("workingSupplementTitle") : tr("workingInitTitle"));
              const tail = steps.slice(-4);
              return `
                <div class="msg-row">
                  <div class="msg-avatar">AL</div>
                  <div class="msg-bubble-ai" style="background:#ffffff;">
                    <div class="agent-working-card">
                      <div class="working-head">
                        <div class="working-status-left">
                          <span class="thinking-orb"></span>
                          <span class="working-title">${escapeHtml(activeText)}</span>
                        </div>
                        <span class="elapsed-pill" data-live-timer="1">${escapeHtml(getElapsedText())}</span>
                      </div>
                      ${tail.length ? `
                        <div class="working-ticker">
                          ${tail.map((ev, idx) => {
                            const isCurrent = idx === tail.length - 1;
                            const lbl = humanStepLabel(ev);
                            return `<span class="ticker-chip ${isCurrent ? "ticker-chip--active" : "ticker-chip--done"}">${isCurrent ? "●" : "✓"} ${escapeHtml(lbl)}</span>`;
                          }).join("")}
                        </div>
                      ` : ""}
                    </div>
                  </div>
                </div>
              `;
            })() : ""}

            ${s && !s.conversation_only ? (() => {
              const snapKey = `snap:${s.run_id}`;
              const isRevealingSnap = Boolean(activeReveal && activeReveal.key === snapKey);
              const traceCount = state.lastTraceSteps.length;
              return `
              <div class="msg-row">
                <div class="msg-avatar">AL</div>
                <div class="msg-bubble-ai">
                  ${traceCount ? `
                    <details class="trace-collapse">
                      <summary>✓ ${tr("traceSummaryPrefix")} ${traceCount} ${tr("traceSummarySuffix")}${state.lastTraceDurationSec != null ? ` · ${state.lastTraceDurationSec.toFixed(1)}s` : ""}</summary>
                      <div class="trace-list">
                        ${state.lastTraceSteps.map((ev) => `
                          <div class="trace-item">
                            <span>✓ ${escapeHtml(humanStepLabel(ev))}</span>
                            <span class="mono" style="color:var(--muted);">${escapeHtml(ev.evidence_id || ev.tool_name || ev.step || "")}</span>
                          </div>
                        `).join("")}
                      </div>
                    </details>
                  ` : ""}

                  ${narrative ? `
                    <div class="msg-narrative" id="type-target-snap-${escapeHtml(s.run_id)}">${isRevealingSnap
                      ? `${escapeHtml(activeReveal.plain.slice(0, activeReveal.shown)).replace(/\n/g, "<br/>")}<span class="stream-cursor"></span>`
                      : formatCitations(narrative, evidences)}</div>
                    ${(!isRevealingSnap && headline) ? (() => {
                      const autoOpenSummary = Boolean(s.parent_run_id);
                      return `
                        <details class="headline-compact${autoOpenSummary ? " headline-compact--resolved" : ""}"${autoOpenSummary ? " open" : ""}>
                          <summary>${autoOpenSummary ? tr("resolvedSummaryTitle") : tr("deterministicSummaryToggle")}</summary>
                          <div class="headline-compact-body">${formatCitations(headline, evidences)}</div>
                        </details>
                      `;
                    })() : ""}
                  ` : `
                    <div class="msg-headline" id="type-target-snap-${escapeHtml(s.run_id)}">${isRevealingSnap
                      ? `${escapeHtml(activeReveal.plain.slice(0, activeReveal.shown)).replace(/\n/g, "<br/>")}<span class="stream-cursor"></span>`
                      : formatCitations(headline || "", evidences)}</div>
                    ${agentFindings ? `
                      <div class="findings-box">
                        <div style="font-weight:700; margin-bottom:4px; color:var(--navy);">${tr("agentFindingsTitle")}</div>
                        <div>${formatCitations(agentFindings, evidences)}</div>
                      </div>
                    ` : ""}
                  `}

                  ${missingReq ? (supportsCsvUpload ? `
                    <div class="missing-card">
                      <div><strong>${tr("missingRequestTitle")}</strong></div>
                      <div><b>${tr("targetSegment")}:</b> <span class="mono">${escapeHtml(missingReq.target_segment)}</span> · <b>${tr("handoffTeam")}:</b> ${escapeHtml(missingReq.handoff_team)}</div>
                      <div class="field-tags">
                        ${(missingReq.required_fields || []).map((f) => `<span class="field-tag">${escapeHtml(f)}</span>`).join("")}
                      </div>
                      <div class="upload-dropzone" data-dropzone="csv">
                        <div>
                          <div style="font-weight:700; color:var(--navy); font-size:12.5px;">${tr("uploadDropHint")}</div>
                          <div class="upload-hint mono">sup_opt_1 / sup_opt_2 · CSV schema &amp; 24h coverage validated</div>
                        </div>
                        <button class="btn btn-primary" data-action="pick-local-csv" ${state.isStreaming ? "disabled" : ""}>${tr("btnUploadCsv")}</button>
                      </div>
                      <details class="preset-fallback">
                        <summary>${tr("sampleToggleLabel")}</summary>
                        <div class="inline-actions" style="margin-top:6px;">
                          <button class="btn btn-sm" data-action="load-preset-sup" data-preset="sup_opt_1" ${state.isStreaming ? "disabled" : ""}>${tr("btnSampleA")}</button>
                          <button class="btn btn-sm" data-action="load-preset-sup" data-preset="sup_opt_2" ${state.isStreaming ? "disabled" : ""}>${tr("btnSampleB")}</button>
                        </div>
                      </details>
                    </div>
                  ` : `
                    <div class="external-card">
                      <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                        <strong>${tr("externalEvidenceTitle")}</strong>
                        <span class="pill pill-amber mono">CSV DISABLED</span>
                      </div>
                      <div style="color:#92400e;">${tr("externalEvidenceNote")}</div>
                      <div><b>${tr("targetSegment")}:</b> <span class="mono">${escapeHtml(missingReq.target_segment || "—")}</span> · <b>${tr("handoffTeam")}:</b> <span class="mono">${escapeHtml(missingReq.handoff_team || "—")}</span></div>
                      ${missingReq.external_source ? `<div><b>External Source:</b> <span class="mono">${escapeHtml(missingReq.external_source)}</span></div>` : ""}
                      <div class="field-tags">
                        ${(missingReq.required_fields || []).map((f) => `<span class="field-tag">${escapeHtml(f)}</span>`).join("")}
                      </div>
                    </div>
                  `) : ""}

                  ${evList.length ? `
                    <div class="evidence-accordion" id="evidence-drawer">
                      <button type="button" class="evidence-toggle" data-action="toggle-evidence-list">
                        <span>🔍 ${tr("evidenceAccordionPrefix")} <b>${evList.length}</b> ${tr("evidenceAccordionSuffix")}</span>
                        <span>${state.evidenceListOpen ? "▾" : "▸"}</span>
                      </button>
                      ${state.evidenceListOpen ? `
                        <div class="evidence-body">
                          <div class="step-list">
                            ${evList.map((ev) => {
                              const isOpen = !!state.expandedEvidences[ev.evidence_id];
                              const isHi = state.highlightedEvidenceId === ev.evidence_id;
                              return `
                                <div class="step-item ${isHi ? "step-item--highlight" : ""}" id="ev-row-${escapeHtml(ev.evidence_id)}">
                                  <button type="button" class="step-row" data-action="toggle-evidence" data-eid="${escapeHtml(ev.evidence_id)}">
                                    <span class="step-left">
                                      <span class="pill ${ev.tool_name === "query_metrics_sql" ? "pill-blue" : "pill-slate"} mono" style="padding:1px 6px; font-size:11px;">${escapeHtml(ev.evidence_id)}</span>
                                      <span class="step-title">${escapeHtml(ev.summary_text || ev.tool_name)}</span>
                                    </span>
                                    <span class="step-toggle">${isOpen ? tr("sourceToggleHide") : tr("sourceToggleShow")}</span>
                                  </button>
                                  ${isOpen ? renderEvidenceSourceTable(ev) : ""}
                                </div>
                              `;
                            }).join("")}
                          </div>
                        </div>
                      ` : ""}
                    </div>
                  ` : ""}

                  <div class="msg-meta mono">
                    <span>Snapshot v${s.snapshot_version}</span>
                    <span>· ${s.metrics?.steps_used ?? 0} steps</span>
                    ${initialProviderChip}
                    ${s.metrics?.model_tokens ? `<span>· ${s.metrics.model_tokens.toLocaleString()} tok</span>` : ""}
                  </div>
                </div>
              </div>
            `;
            })() : ""}

            ${state.messages.map((m) => {
              if (m.role === "user") {
                return `
                  <div class="msg-row msg-row--user">
                    <div class="msg-bubble-user">${escapeHtml(m.text)}</div>
                  </div>
                `;
              }
              const msgKey = m.turn_id ? `msg:${m.turn_id}` : "";
              const isRevealingMsg = Boolean(msgKey && activeReveal && activeReveal.key === msgKey);
              const turnFb = fallbackReasonBanner(m.metrics, m.metrics?.model_used);
              const newEvs = Object.values(m.new_evidences || {});
              const sqlEv = newEvs.find((e) => e.tool_name === "query_metrics_sql");
              const turnChip = formatProviderSourceChip(m.metrics, null);
              return `
                <div class="msg-row">
                  <div class="msg-avatar">AL</div>
                  <div class="msg-bubble-ai">
                    <div id="${m.turn_id ? `type-target-msg-${escapeHtml(m.turn_id)}` : ""}">${isRevealingMsg
                      ? `${escapeHtml(activeReveal.plain.slice(0, activeReveal.shown)).replace(/\n/g, "<br/>")}<span class="stream-cursor"></span>`
                      : formatCitations(m.assistant_message || "", evidences)}</div>
                    ${turnFb ? `<div class="pill pill-amber" style="align-self:flex-start;">⚠️ ${escapeHtml(turnFb)}</div>` : ""}
                    ${(!isRevealingMsg && (turnChip || newEvs.length || sqlEv)) ? `
                      <div class="msg-meta">
                        ${turnChip}
                        ${sqlEv ? `<button type="button" class="btn btn-sm" style="padding:2px 8px; font-size:11.5px;" data-action="inspect-evidence" data-eid="${escapeHtml(sqlEv.evidence_id)}">${tr("inspectSqlBtn")} [${escapeHtml(sqlEv.evidence_id)}]</button>` : ""}
                        ${newEvs.length ? `
                          <span>${isZh() ? "本轮证据：" : "Turn evidences:"}</span>
                          ${newEvs.map((ev) => `<button type="button" class="ev-cite" data-action="inspect-evidence" data-eid="${escapeHtml(ev.evidence_id)}">[${escapeHtml(ev.evidence_id)}]</button>`).join("")}
                        ` : ""}
                      </div>
                    ` : ""}
                  </div>
                </div>
              `;
            }).join("")}

            ${state.isSending ? `
              <div class="msg-row">
                <div class="msg-avatar">AL</div>
                <div class="msg-bubble-ai" style="background:#ffffff;">
                  <div class="agent-working-card">
                    <div class="working-head">
                      <div class="working-status-left">
                        <span class="thinking-orb"></span>
                        <span class="working-title">${tr("workingFollowupTitle")}</span>
                      </div>
                      <span class="elapsed-pill" data-live-timer="1">${escapeHtml(getElapsedText())}</span>
                    </div>
                    <div class="working-ticker">
                      <span class="ticker-chip ticker-chip--active">● ${isZh() ? "解析指标、维度与时间窗口" : "Parsing grain, metric & window"}</span>
                      <span class="ticker-chip">· DuckDB SQL + Sum(Num)/Sum(Den)</span>
                    </div>
                  </div>
                </div>
              </div>
            ` : ""}
          </div>

          <div class="chat-composer">
            <div class="quick-chips">
              <button class="chip-btn" data-action="quick-ask" data-q="${escapeHtml(buildLocalizedQuickAdhocQuery())}" ${chatDisabled ? "disabled" : ""}>${tr("quickAdhocRpmShort")}</button>
              <button class="chip-btn" data-action="quick-ask" data-q="${escapeHtml(tr("quickRollback"))}" ${!s || state.isStreaming ? "disabled" : ""}>${tr("quickRollbackShort")}</button>
              <button class="chip-btn" data-action="quick-ask" data-q="${escapeHtml(tr("quickOffset"))}" ${!s || state.isStreaming ? "disabled" : ""}>${tr("quickOffsetShort")}</button>
              <button class="chip-btn" data-action="quick-ask" data-q="${escapeHtml(tr("quickBoundary"))}" ${!s || state.isStreaming ? "disabled" : ""}>${tr("quickBoundaryShort")}</button>
            </div>
            <div class="input-row">
              <div class="attach-wrap">
                <button class="btn" data-action="toggle-attach" title="${supportsCsvUpload ? "Upload / Attach Supplement CSV" : "Supplement CSV disabled for external evidence cases"}" ${csvDisabled ? "disabled" : ""}>📎 CSV</button>
                ${state.attachMenuOpen && !csvDisabled ? `
                  <div class="attach-menu">
                    <button class="attach-item" data-action="pick-local-csv"><strong>${tr("btnUploadCsv")}</strong></button>
                    <div class="attach-divider"></div>
                    <button class="attach-item" data-action="load-preset-sup" data-preset="sup_opt_1">${tr("btnSampleA")}</button>
                    <button class="attach-item" data-action="load-preset-sup" data-preset="sup_opt_2">${tr("btnSampleB")}</button>
                    <div class="attach-divider"></div>
                    <button class="attach-item" data-action="demo-sup-guardrail" data-demo="invalid422">${tr("btnDemo422")}</button>
                    <button class="attach-item" data-action="demo-sup-guardrail" data-demo="partial">${tr("btnDemoPartial")}</button>
                  </div>
                ` : ""}
              </div>
              <input id="followup-input" class="chat-input" type="text" placeholder="${escapeHtml(tr("askPlaceholder"))}" ${chatDisabled ? "disabled" : ""} />
              <button class="btn btn-primary" data-action="send-followup" ${chatDisabled ? "disabled" : ""}>${state.isSending ? (isZh() ? "回复中…" : "Replying…") : tr("btnSend")}</button>
            </div>
          </div>
        </div>

        <div class="workbench-card">
          <div class="workbench-tabs">
            <div class="seg-tabs">
              <button class="seg-btn ${workbenchChartsActive ? "active" : ""}" data-action="set-workbench-tab" data-wtab="charts">${tr("wbTabCharts")}</button>
              <button class="seg-btn ${workbenchHypsActive ? "active" : ""}" data-action="set-workbench-tab" data-wtab="hypotheses">${tr("wbTabHypotheses")} (${hyps.length + handoffs.length})</button>
              <button class="seg-btn ${workbenchAuditActive ? "active" : ""}" data-action="set-workbench-tab" data-wtab="audit">${tr("wbTabAudit")} (${ledger.length})</button>
            </div>
          </div>

          <div class="workbench-body">
            ${workbenchChartsActive ? `
              <div>
                <div class="card-header" style="margin-bottom:8px;">
                  <span class="card-title">${state.chartTab === "waterfall" ? tr("tabWaterfall") : tr("tabOnset")}</span>
                  <div class="seg-tabs">
                    <button class="seg-btn ${state.chartTab === "waterfall" ? "active" : ""}" data-action="set-chart-tab" data-tab="waterfall">${tr("tabWaterfall")}</button>
                    <button class="seg-btn ${state.chartTab === "onset" ? "active" : ""}" data-action="set-chart-tab" data-tab="onset">${tr("tabOnset")}</button>
                  </div>
                </div>
                <div id="chart-investigate-main" class="chart-box-tall"></div>
                <div id="chart-investigate-note" class="chart-note"></div>
              </div>

              ${handoffs.length ? `
                <div class="handoff-stack">
                  <div style="font-size:12px; font-weight:700; color:var(--muted);">
                    ${handoffs.length > 1 ? `${tr("handoffListTitle")} (${handoffs.length})` : tr("handoffCardTitle")}
                  </div>
                  ${handoffs.map((handoff) => {
                    const lmdiEid = (handoff.evidence_ids || []).find((eid) => evidences[eid]?.tool_name === "decompose_revenue_lmdi") || "";
                    const isFocused = state.chartTab === "waterfall" && state.chartFocus?.segment === handoff.segment;
                    return `
                      <div class="handoff-card" style="${isFocused ? "box-shadow:0 0 0 2px #2563eb33;" : ""}">
                        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px; flex-wrap:wrap;">
                          <span class="pill pill-blue mono">${escapeHtml(handoff.team)}</span>
                          <button class="btn btn-sm ${isFocused ? "btn-primary" : ""}" data-action="focus-handoff" data-segment="${escapeHtml(handoff.segment || "")}" data-eid="${escapeHtml(lmdiEid)}">${tr("viewLmdiBtn")}</button>
                        </div>
                        <div><b>Stage:</b> <span class="mono">${escapeHtml(handoff.stage)}</span> · <span class="mono">${escapeHtml(handoff.segment)}</span></div>
                        <div class="mono" style="font-size:11.5px; color:var(--muted);">Anchors: ${(handoff.evidence_ids || []).join(", ")}</div>
                      </div>
                    `;
                  }).join("")}
                </div>
              ` : ""}
            ` : ""}

            ${workbenchHypsActive ? `
              <div>
                <div class="card-header" style="margin-bottom:8px;">
                  <h4 class="card-title">${tr("hypTitle")}</h4>
                </div>
                <div class="stack" style="gap:8px;">
                  ${hyps.map((h) => {
                    const cls = h.status === "REFUTED_AS_INITIAL_TRIGGER" ? "hyp-refuted" : (h.status === "STRONGLY_SUPPORTED" || h.status === "SUPPORTED" ? "hyp-supported" : "hyp-pending");
                    return `
                      <div class="hyp-box ${cls}">
                        <div style="display:flex; justify-content:space-between; gap:8px; align-items:center;">
                          <span class="hyp-title">${escapeHtml(h.title)}</span>
                          <span class="mono" style="font-size:10.5px; font-weight:700;">${escapeHtml(h.status)}</span>
                        </div>
                        ${h.refutation_reason ? `<div>${escapeHtml(h.refutation_reason)}</div>` : ""}
                        ${h.next_verification ? `<div>${escapeHtml(h.next_verification)}</div>` : ""}
                      </div>
                    `;
                  }).join("") || `<div class="card-sub">${isZh() ? "启动分析后展示结构化假设与反证排雷。" : "Start investigation to populate hypotheses."}</div>`}
                </div>
              </div>

              ${handoffs.length ? `
                <div class="handoff-stack">
                  <div style="font-size:12px; font-weight:700; color:var(--muted);">${tr("handoffListTitle")} (${handoffs.length})</div>
                  ${handoffs.map((handoff) => {
                    const lmdiEid = (handoff.evidence_ids || []).find((eid) => evidences[eid]?.tool_name === "decompose_revenue_lmdi") || "";
                    return `
                      <div class="handoff-card">
                        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
                          <strong>${tr("handoffCardTitle")}</strong>
                          <span class="pill pill-blue mono">${escapeHtml(handoff.team)}</span>
                        </div>
                        <div><b>Stage:</b> <span class="mono">${escapeHtml(handoff.stage)}</span> · <b>Segment:</b> <span class="mono">${escapeHtml(handoff.segment)}</span></div>
                        <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
                          <span class="mono" style="font-size:11.5px; color:var(--muted);">Anchors: ${(handoff.evidence_ids || []).join(", ")}</span>
                          <button class="btn btn-sm" data-action="focus-handoff" data-segment="${escapeHtml(handoff.segment || "")}" data-eid="${escapeHtml(lmdiEid)}">${tr("viewLmdiBtn")}</button>
                        </div>
                      </div>
                    `;
                  }).join("")}
                </div>
              ` : ""}
            ` : ""}

            ${workbenchAuditActive ? `
              <div>
                <div class="card-header" style="margin-bottom:8px;">
                  <h4 class="card-title">${tr("ledgerTitle")}</h4>
                </div>
                <div class="table-wrap">
                  <table class="mini-table">
                    <thead>
                      <tr><th>Scope</th><th>Status</th><th>Anchors</th></tr>
                    </thead>
                    <tbody>
                      ${ledger.map((item) => `
                        <tr>
                          <td style="font-weight:600">${escapeHtml(localizeLedgerLabel(state.lang, item))}</td>
                          <td>${statusPillHtml(item.status)}</td>
                          <td class="mono">${(item.evidence_ids || []).map((eid) => evidences[eid] ? `<button type="button" class="ev-cite" data-action="inspect-evidence" data-eid="${escapeHtml(eid)}">${escapeHtml(eid)}</button>` : escapeHtml(eid)).join(" ") || "—"}</td>
                        </tr>
                      `).join("") || `<tr><td colspan="3" class="card-sub">No ledger recorded yet.</td></tr>`}
                    </tbody>
                  </table>
                </div>
              </div>

              ${s ? `
                <div class="telemetry-card mono">
                  <div style="font-weight:700; color:var(--navy); font-family:inherit; margin-bottom:2px;">${tr("telemetryTitle")}</div>
                  <div>run_id: ${escapeHtml(s.run_id)}</div>
                  <div>case: ${escapeHtml(s.case_id)} · compare: ${escapeHtml((s.compare_mode_used || "—").toUpperCase())} · v${s.snapshot_version}</div>
                  <div>status: ${escapeHtml(s.status)} · assessment: ${escapeHtml(s.assessment_status || "—")}</div>
                  <div>model_call: ${escapeHtml(s.model_call_status || "—")} · model_used: ${escapeHtml(s.model_used || "—")} · steps: ${s.metrics?.steps_used ?? 0}</div>
                  ${Array.isArray(s.metrics?.model_attempts) && s.metrics.model_attempts.length ? `
                    <div style="margin-top:4px; padding-top:4px; border-top:1px solid var(--border);">
                      <div>model_attempts:</div>
                      ${s.metrics.model_attempts.map((a) => `<div>• ${escapeHtml(a.model)} [${escapeHtml(a.status)}] (${a.latency_sec ?? 0}s)${a.message ? `: ${escapeHtml(a.message)}` : ""}</div>`).join("")}
                    </div>
                  ` : ""}
                </div>
              ` : ""}
            ` : ""}
          </div>
        </div>
      </div>
    </div>
  `;
}

function formatSplitDenominators(splits) {
  if (!splits) return "—";
  return Object.entries(splits)
    .map(([k, v]) => `${k}: ${v.passed}/${v.total}`)
    .join(" · ");
}

function sumCaseLatencySec(sysResult) {
  const phases = sysResult?.phases || [];
  const total = phases.reduce((acc, p) => acc + (typeof p.latency_sec === "number" ? p.latency_sec : (p.elapsed_sec || 0)), 0);
  return phases.length ? `${total.toFixed(3)}s` : "—";
}

function sumCaseTokens(sysResult) {
  const phases = sysResult?.phases || [];
  return phases.reduce((acc, p) => acc + (p.model_tokens || 0), 0);
}

function flattenCaseHandoffs(sysResult) {
  const map = sysResult?.handoffs || {};
  const list = [];
  Object.values(map).forEach((arr) => {
    if (Array.isArray(arr)) arr.forEach((h) => list.push(h));
  });
  return list;
}

function renderGuardrailsArchitectureCard() {
  const cards = isZh() ? [
    {
      title: "1. 数据本身不可信",
      checks: "缺失分区/T-1 延迟拦截、重复键检查、补数 422 守恒 & 局部覆盖警示、缺记录 ≠ 零护栏",
      tag: "取数前拦截"
    },
    {
      title: "2. 算错与幻觉",
      checks: "比率强制先求和再相除、总账精确加总对账、Python 槽位证据渲染（LLM 禁抄数字）",
      tag: "零算术幻觉"
    },
    {
      title: "3. 因果推错",
      checks: "起跌变点先序排除晚发变更、辛普森结构占比 vs 单价分解、跨周末/节假日可比性警示",
      tag: "科学反证"
    },
    {
      title: "4. 超出证据边界",
      checks: "三层决策（标准口径 → 只读 SQL 明细 → 诚实停步开取数单）与外部转化链路转交",
      tag: "诚实停步"
    }
  ] : [
    {
      title: "1. Data Untrustworthy",
      checks: "Missing hours / T-1 lag gate, duplicate-key block, 422 funnel & partial coverage checks, Missing Record ≠ Zero",
      tag: "Pre-Query Gate"
    },
    {
      title: "2. Arithmetic & Grounding",
      checks: "Forced ratio-of-sums, exact ledger reconciliation, slot-rendered citations (LLM never types metrics)",
      tag: "0 Numeric Error"
    },
    {
      title: "3. Causal Misattribution",
      checks: "Onset-before-change refutation, Simpson mix-vs-rate decomposition, weekday/weekend & holiday warning",
      tag: "Counter-Evidence"
    },
    {
      title: "4. Evidence Boundary",
      checks: "3-tier routing (Standard tool → Sandboxed SQL → Honest stop & log request) + external conversion handoff",
      tag: "Honest Stopping"
    }
  ];

  return `
    <div class="card">
      <div class="card-header">
        <div>
          <h3 class="card-title">${tr("evalGuardrailsTitle")}</h3>
          <div class="card-sub">${isZh() ? "约束写在代码层而非堆进提示词：新增一条规则仅需 1 个检查函数 + 1 条处置逻辑 + 1 个单测。" : "Code-level guardrails instead of brittle prompt stuffing: each new rule is one check function + one test."}</div>
        </div>
        <span class="pill pill-blue mono">4 Error Classes</span>
      </div>
      <div class="guardrail-grid">
        ${cards.map((c) => `
          <div class="guardrail-card">
            <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
              <span class="guardrail-card-title">${escapeHtml(c.title)}</span>
              <span class="pill pill-slate mono" style="font-size:10.5px;">${escapeHtml(c.tag)}</span>
            </div>
            <div style="color:var(--text-secondary); line-height:1.45;">${escapeHtml(c.checks)}</div>
          </div>
        `).join("")}
      </div>
    </div>
  `;
}

function renderThreeWayComparisonCard(ev, comp) {
  const isComplete = comp && comp.status === "complete" && Array.isArray(comp.systems);
  const v1Fixed = (ev?.systems || []).find((s) => s.system === "fixed_baseline");
  const v1Agent = (ev?.systems || []).find((s) => s.system === "agent");

  const rows = isComplete ? comp.systems : [
    {
      system: "fixed_baseline",
      label: isZh() ? "固定流水线（写死规则）" : "Fixed Pipeline (Hardcoded)",
      standard_7: v1Fixed ? {
        passed: v1Fixed.case_passes?.passed ?? 7,
        total: v1Fixed.case_passes?.total ?? 7,
        rate_pct: v1Fixed.case_passes?.rate_pct ?? 100.0,
        mean_latency_sec: v1Fixed.execution_latency?.mean_sec ?? 0.194,
        total_tokens: 0
      } : null,
      adhoc_10: { passed: 0, total: 10, rate_pct: 0.0, supported: false, mean_latency_sec: null, total_tokens: 0 },
      failure_breakdown: { data_quality_violation: 0, arithmetic_error: 0, causal_misattribution: 0, evidence_boundary_fabrication: 0 },
      verdict: isZh() ? "可靠但不灵活（答不了临时追问）" : "Reliable, zero ad-hoc flexibility"
    },
    {
      system: "unconstrained_llm",
      label: isZh() ? "无约束普通大模型（裸 CSV）" : "Unconstrained LLM (Raw CSV)",
      standard_7: null,
      adhoc_10: null,
      failure_breakdown: null,
      verdict: isZh() ? "待 Codex Handoff 013 实测" : "Pending Codex Handoff 013"
    },
    {
      system: "adops_lens",
      label: isZh() ? "AdOps Lens（受控智能体）" : "AdOps Lens (Governed Agent)",
      standard_7: v1Agent ? {
        passed: v1Agent.case_passes?.passed ?? 7,
        total: v1Agent.case_passes?.total ?? 7,
        rate_pct: v1Agent.case_passes?.rate_pct ?? 100.0,
        mean_latency_sec: v1Agent.execution_latency?.mean_sec ?? 5.821,
        total_tokens: v1Agent.api_tokens ?? 110376
      } : null,
      adhoc_10: null,
      failure_breakdown: { data_quality_violation: 0, arithmetic_error: 0, causal_misattribution: 0, evidence_boundary_fabrication: 0 },
      verdict: isZh() ? "标准 7/7 已测 · 10 题追问待 Handoff 013" : "Standard 7/7 measured · Ad-hoc 10 pending 013"
    }
  ];

  const adhocList = (isComplete && Array.isArray(comp.adhoc_questions)) ? comp.adhoc_questions : [];

  return `
    <div class="card">
      <div class="card-header">
        <div>
          <h3 class="card-title">${tr("evalComparisonTitle")}</h3>
          <div class="card-sub">${isZh() ? "回答两个核心质疑：① 为什么不能用固定脚本替代（测 10 道临时追问）？② 为什么不能直接裸调大模型（测 4 类错误率）？" : "Directly proves why neither a hardcoded script nor an unconstrained LLM suffices."}</div>
        </div>
        ${statusPillHtml(isComplete ? "complete" : "pending", isComplete ? "MEASURED · 3-WAY" : "PENDING HANDOFF 013")}
      </div>

      <div class="table-wrap">
        <table class="data-table comparison-table tabular-nums">
          <thead>
            <tr>
              <th>${isZh() ? "对比系统" : "System"}</th>
              <th>${isZh() ? "7 道标准排查（可靠性）" : "7 Standard Cases (Reliability)"}</th>
              <th>${isZh() ? "10 道临时追问（灵活性）" : "10 Ad-Hoc Queries (Flexibility)"}</th>
              <th>${isZh() ? "4 类护栏失败分布" : "4-Class Guardrail Failures"}</th>
              <th>${isZh() ? "核心结论" : "Takeaway"}</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map((r) => {
              const s7 = r.standard_7;
              const a10 = r.adhoc_10;
              const fb = r.failure_breakdown;
              const s7Str = s7 ? `${s7.passed}/${s7.total} (${s7.rate_pct}%) · ${typeof s7.mean_latency_sec === "number" ? `${s7.mean_latency_sec.toFixed(3)}s` : "—"}` : "Pending (Handoff 013)";
              const a10Str = a10
                ? (a10.supported === false
                  ? `0/${a10.total} (UNSUPPORTED)`
                  : `${a10.passed}/${a10.total} (${a10.rate_pct}%)${typeof a10.mean_latency_sec === "number" ? ` · ${a10.mean_latency_sec.toFixed(2)}s` : ""}`)
                : "Pending (Handoff 013)";
              const fbStr = fb
                ? `Data:${fb.data_quality_violation} · Math:${fb.arithmetic_error} · Causal:${fb.causal_misattribution} · Bound:${fb.evidence_boundary_fabrication}`
                : "Pending (Handoff 013)";
              return `
                <tr>
                  <td><strong>${escapeHtml(r.label || r.system)}</strong></td>
                  <td class="mono">${escapeHtml(s7Str)}</td>
                  <td class="mono">${escapeHtml(a10Str)}</td>
                  <td class="mono" style="font-size:11.5px;">${escapeHtml(fbStr)}</td>
                  <td>${escapeHtml(r.verdict || (r.system === "adops_lens" ? "Flexible & Governed" : (r.system === "fixed_baseline" ? "Rigid" : "Unreliable")))}</td>
                </tr>
              `;
            }).join("")}
          </tbody>
        </table>
      </div>

      ${adhocList.length ? `
        <details style="margin-top:10px;">
          <summary style="cursor:pointer; font-size:12.5px; font-weight:700; color:var(--primary);">${isZh() ? `展开 ${adhocList.length} 道临时追问逐题对比结果` : `Inspect all ${adhocList.length} ad-hoc benchmark questions`}</summary>
          <div class="table-wrap" style="margin-top:8px;">
            <table class="mini-table tabular-nums">
              <thead>
                <tr><th>ID</th><th>Case</th><th>Question</th><th>Fixed</th><th>Unconstrained LLM</th><th>AdOps Lens</th></tr>
              </thead>
              <tbody>
                ${adhocList.map((q) => `
                  <tr>
                    <td class="mono"><b>${escapeHtml(q.qid)}</b></td>
                    <td class="mono">${escapeHtml(q.case_id)}</td>
                    <td>${escapeHtml(q.question)}</td>
                    <td>${statusPillHtml(q.fixed_baseline?.passed ? "PASSED" : "failed", q.fixed_baseline?.status || "UNSUPPORTED")}</td>
                    <td>${statusPillHtml(q.unconstrained_llm?.passed ? "PASSED" : "failed", q.unconstrained_llm?.passed ? "PASS" : (q.unconstrained_llm?.error_type || "FAIL"))}</td>
                    <td>${statusPillHtml(q.adops_lens?.passed ? "PASSED" : "failed", q.adops_lens?.passed ? `PASS (${q.adops_lens?.latency_sec ?? "—"}s)` : "FAIL")}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </details>
      ` : ""}
    </div>
  `;
}

function renderEmpiricalLayersCard() {
  const ablationRows = [
    {
      model: "AdOps Lens + deepseek-flash",
      tag: isZh() ? "主模型 (Primary)" : "Primary Model",
      pill: "pill-green",
      std10: "8 / 10 (80.0%)",
      retest015: "9 / 10 + 5 / 5 var",
      heldout5: "5 / 5 (100.0%)",
      overall15: "13 / 15 (86.7%)",
      latency: "5.27s mean · 3.60s med",
      tokens: "3,477 avg",
      failures: isZh() ? "仅 2 题因未走直出路径漏局部指标；0 幻觉 / 0 错位" : "2 incomplete (non-VERIFIED route); 0 schema hallucinations"
    },
    {
      model: "AdOps Lens + glm-5.3-flash",
      tag: isZh() ? "备选兜底 (Fallback)" : "Fallback Only",
      pill: "pill-amber",
      std10: "5 / 10 (50.0%)",
      retest015: "—",
      heldout5: "3 / 5 (60.0%)",
      overall15: "8 / 15 (53.3%)",
      latency: "6.53s mean · 5.80s med",
      tokens: "3,251 avg",
      failures: isZh() ? "3 题 requested_members 幻觉 · 2 题漏 group_by · 1 日期错 · 1 网络错" : "3 requested_members hallucinations · 2 missing group_by · 1 wrong date · 1 ConnectError"
    }
  ];

  return `
    <div class="card">
      <div class="card-header">
        <div>
          <h3 class="card-title">${tr("evalAblationTitle")}</h3>
          <div class="card-sub">${isZh() ? "所有消融对比均在相同 28s 单模型公平预算与隔离配置下执行，保留真实失败与长尾表现。" : "Fair single-provider 28s ablation on unmodified runtime (zero cherry-picking; all timeouts & tool misses counted)."}</div>
        </div>
        <span class="pill pill-green mono">Unseen Held-Out 5/5 (100%)</span>
      </div>

      <div class="ablation-grid" style="margin-bottom:12px;">
        <div class="guardrail-card" style="border-top-color:var(--success);">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <span class="guardrail-card-title">${isZh() ? "第二层 · 针对性工程迭代 (Handoff 015)" : "Layer 2 · Iterative Error Fixing (Handoff 015)"}</span>
            <span class="pill pill-green mono">5/10 → 9/10 + 5/5</span>
          </div>
          <div style="color:var(--text-secondary); line-height:1.5;">
            ${isZh()
              ? "原三方基线中 AdOps Lens 10 题得 5/10（2 题口播释义错位、3 题范围/缺口漏答）。经引入确定性直出渲染 <code class=\"inline-code\">query_answer.py</code>、<code class=\"inline-code\">check_fields</code> 与 <code class=\"inline-code\">requested_members</code> 迭代复测，原题提升至 <b>9/10</b>（仅 Q05 实时 ReadTimeout），5 道同结构变体 <b>5/5</b> 全通过。"
              : "Fixed the 5/10 interpretation & omission misses via deterministic query rendering (<code class=\"inline-code\">query_answer.py</code>), <code class=\"inline-code\">check_fields</code>, and <code class=\"inline-code\">requested_members</code> — raising the retest to <b>9/10</b> (1 honest ReadTimeout on Q05) and <b>5/5</b> on parameter variants."}
          </div>
        </div>

        <div class="guardrail-card" style="border-top-color:var(--primary);">
          <div style="display:flex; justify-content:space-between; align-items:center;">
            <span class="guardrail-card-title">${isZh() ? "第三层 · 全新未见题泛化测试 (H01–H05)" : "Layer 3 · Unseen Held-Out Generalization (H01–H05)"}</span>
            <span class="pill pill-blue mono">5/5 vs 1/5 · -88% Tok</span>
          </div>
          <div style="color:var(--text-secondary); line-height:1.5;">
            ${isZh()
              ? "在后端迭代期间完全不可见的 5 道新题上：裸 DeepSeek 直接读表仅对 <b>1/5 (20%)</b>、均值消耗 <b>27,256 tokens/题</b>；AdOps Lens + DeepSeek 达到 <b>5/5 (100%)</b>、均值 <b>3.19s</b>、仅耗 <b>3,256 tokens/题</b>（省 <b>88%</b>），直接反驳“过拟合开发题”质疑。"
              : "On 5 brand-new held-out queries unseen during development: Raw DeepSeek scored <b>1/5 (20%)</b> using <b>27,256 tok/query</b>, whereas AdOps Lens + DeepSeek scored <b>5/5 (100%)</b> in <b>3.19s</b> mean latency using <b>3,256 tok/query</b> (<b>88% token savings</b>)."}
          </div>
        </div>
      </div>

      <div class="table-wrap">
        <table class="mini-table comparison-table tabular-nums">
          <thead>
            <tr>
              <th>${isZh() ? "第四层 · 同护栏模型消融" : "Layer 4 · Model Ablation"}</th>
              <th>${isZh() ? "角色定位" : "Role"}</th>
              <th>${isZh() ? "原 10 题 (单次)" : "Standard 10Q"}</th>
              <th>${isZh() ? "未见 5 题 (H01–H05)" : "Unseen 5Q"}</th>
              <th>${isZh() ? "15 题总严格通过" : "Strict 15Q"}</th>
              <th>${isZh() ? "响应耗时 / Tokens" : "Latency / Tokens"}</th>
              <th>${isZh() ? "真实误差分析" : "Observed Error Taxonomy"}</th>
            </tr>
          </thead>
          <tbody>
            ${ablationRows.map((r) => `
              <tr>
                <td class="mono"><strong>${escapeHtml(r.model)}</strong></td>
                <td><span class="pill ${r.pill}">${escapeHtml(r.tag)}</span></td>
                <td class="mono">${escapeHtml(r.std10)}</td>
                <td class="mono"><strong>${escapeHtml(r.heldout5)}</strong></td>
                <td class="mono"><strong>${escapeHtml(r.overall15)}</strong></td>
                <td class="mono" style="font-size:11.5px;">${escapeHtml(r.latency)}<br/>${escapeHtml(r.tokens)}</td>
                <td style="font-size:12px; color:var(--text-secondary);">${escapeHtml(r.failures)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function renderEvalView() {
  const ev = state.evalSummary;
  const comp = state.evalComparison;
  const isPending = !ev || ev.status === "pending";
  const compComplete = comp && comp.status === "complete";

  if (isPending) {
    return `
      <div class="stack">
        <div class="card">
          <div class="card-header">
            <div>
              <h3 class="card-title">${tr("evalTitle")}</h3>
              <div class="card-sub">${tr("evalTargetQ10")}</div>
            </div>
            <span class="pill pill-amber">${tr("evalPendingBadge")}</span>
          </div>
          <div class="eval-callout" style="margin-top:8px;">${fmtRichText(tr("evalCallout"))}</div>
        </div>

        ${renderGuardrailsArchitectureCard()}
        ${renderThreeWayComparisonCard(ev, comp)}
        ${renderEmpiricalLayersCard()}

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">${tr("evalDesignTitle")}</h3>
          </div>
          <div class="table-wrap">
            <table class="data-table">
              <thead>
                <tr>
                  <th>${tr("caseColId")}</th>
                  <th>${tr("caseColSet")}</th>
                  <th>${tr("caseColScenario")}</th>
                  <th>${tr("caseColExpected")}</th>
                  <th>${tr("caseColStatus")}</th>
                </tr>
              </thead>
              <tbody>
                ${PENDING_EVAL_CASES.map((row) => `
                  <tr>
                    <td class="mono" style="font-weight:700">${escapeHtml(row.id)}</td>
                    <td><span class="pill ${row.split.includes("Held-Out") ? "pill-purple" : "pill-slate"}">${escapeHtml(row.split)}</span></td>
                    <td>${fmtRichText(isZh() ? row.scenario_zh : row.scenario_en)}</td>
                    <td>${fmtRichText(isZh() ? row.expected_zh : row.expected_en)}</td>
                    <td><span class="pill pill-amber">${escapeHtml(row.status)}</span></td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    `;
  }

  const systems = ev.systems || [];
  const providers = ev.provider_telemetry || [];
  const fb = ev.fallback_verification;
  const cases = ev.cases || [];
  const manualInfo = ev.manual_timing || {};
  const methods = ev.methods || {};
  const freeze = ev.freeze || {};
  const fmtSec = (v) => (typeof v === "number" ? `${v.toFixed(3)}s` : "—");

  return `
    <div class="stack">
      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">${tr("evalTitle")}</h3>
            <div class="card-sub">${tr("evalTargetQ10")}</div>
          </div>
          <span class="pill ${compComplete ? "pill-green" : "pill-blue"}">${compComplete ? tr("evalAllCompleteBadge") : tr("evalAutoCompleteBadge")}</span>
        </div>
        <div class="eval-callout" style="margin-top:6px;">${fmtRichText(tr("evalCallout"))}</div>
        <div class="banner banner-info" style="margin-top:8px;">
          <div>${fmtRichText(tr("evalAutoCompleteDesc"))}</div>
        </div>
        <div class="mono" style="margin-top:8px; font-size:12px; color:var(--text-secondary);">
          <b>Scope:</b> ${escapeHtml(methods.scope || "—")} · <b>Primary:</b> ${escapeHtml(methods.primary_model || "—")} · <b>Fallback:</b> ${escapeHtml(methods.fallback_model || "—")} · <b>Timeout:</b> ${methods.configured_model_timeout_sec ?? "—"}s · <b>Cost Basis:</b> ${escapeHtml(methods.cost_basis || "—")}
        </div>
      </div>

      ${renderGuardrailsArchitectureCard()}
      ${renderThreeWayComparisonCard(ev, comp)}
      ${renderEmpiricalLayersCard()}

      <div class="practitioner-box">
        <strong>${tr("evalPractitionerTitle")}：</strong>
        ${isZh()
          ? "由于离线干净 CSV 无法真实还原公司数仓 SQL 排队与跨团队拉齐摩擦，我们不做失真的合成自测提效断言。基于 vivo 广告商业化一线实习与团队复盘，传统人工 4 步（定思路选模板 → 等数仓跑数 → 导 Excel 拉透视拆公式 → 查变更并跨组开取数单）主动操作约需 <b>1.5–2 小时</b>（不含排队等待）；原型自动化实测均值 <b>5.82 秒</b>；拟议真实试点采纳标准为 <b>≥ 50% 主动人工耗时降低</b>。"
          : "Because clean offline CSVs cannot simulate production SQL queue waits or cross-team Slack friction, we avoid distorted synthetic timing claims. Based on practitioner workflow breakdown from vivo ad monetization operations (~<b>1.5–2 hours</b> active work excluding SQL queue wait) vs. prototype automated runtime (<b>5.82s</b> mean), a <b>≥ 50% active-time reduction</b> is defined as the Field Pilot adoption criterion."}
      </div>

      <div class="eval-summary-grid">
        ${systems.map((sys) => {
          const isManual = sys.system === "manual";
          const cardCls = sys.system === "agent" ? "eval-stat-card eval-stat-card--agent" : (isManual ? "eval-stat-card eval-stat-card--pending" : "eval-stat-card");
          const displayLabel = sys.system === "agent" ? "AdOps Lens Agent" : (sys.label || sys.system);
          return `
            <div class="${cardCls}">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px;">
                <strong style="font-size:14.5px;">${escapeHtml(displayLabel)}</strong>
                ${statusPillHtml(sys.status)}
              </div>
              ${isManual ? `
                <div style="font-size:12.5px; color:var(--text-secondary);">
                  <div><b>Practitioner Breakdown:</b> ~1.5–2h active (excl. SQL wait)</div>
                  <div><b>Controlled Sandbox Timing:</b> Deferred to Field Pilot</div>
                  <div><b>Adoption Target:</b> ≥ ${manualInfo.target_reduction_pct ?? 50}% active time reduction</div>
                  <div><b>Monetary Cost (CNY):</b> —</div>
                </div>
              ` : `
                <div style="font-size:12.5px;">
                  <div><b>Core Pass Rate:</b> <span class="mono">${sys.case_passes ? `${sys.case_passes.passed}/${sys.case_passes.total} (${sys.case_passes.rate_pct}%)` : "—"}</span></div>
                  <div><b>Splits:</b> <span class="mono">${escapeHtml(formatSplitDenominators(sys.splits))}</span></div>
                  ${sys.checks?.model_execution ? `<div><b>Model Exec Checks:</b> <span class="mono">${sys.checks.model_execution.passed}/${sys.checks.model_execution.total} (${sys.checks.model_execution.rate_pct}%)</span></div>` : ""}
                  <div><b>Latency (n=${sys.execution_latency?.n ?? 0}):</b> <span class="mono">mean ${fmtSec(sys.execution_latency?.mean_sec)} · P95 ${fmtSec(sys.execution_latency?.p95_sec)}</span></div>
                  <div><b>Reported Tokens:</b> <span class="mono">${(sys.api_tokens ?? 0).toLocaleString()}</span> · <b>Cost (CNY):</b> <span class="mono">${sys.cost_cny == null ? "—" : sys.cost_cny}</span></div>
                </div>
              `}
            </div>
          `;
        }).join("")}
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h3 class="card-title">Automated System Latency Comparison (Fixed Baseline vs. AdOps Lens)</h3>
            <div class="card-sub">Only measured automated runtime latencies are plotted (<span class="mono">Manual</span> reference remains unplotted and is never plotted as 0).</div>
          </div>
        </div>
        <div id="chart-eval-bar" class="chart-box" style="margin-top:8px;"></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <h3 class="card-title">${tr("evalProviderTitle")}</h3>
          </div>
          <div class="table-wrap">
            <table class="mini-table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Succeeded / Attempts</th>
                  <th>Mean / P95</th>
                  <th>Tokens</th>
                  <th>Cost (CNY)</th>
                </tr>
              </thead>
              <tbody>
                ${providers.map((p) => `
                  <tr>
                    <td class="mono" style="font-weight:700;">${escapeHtml(p.model)}</td>
                    <td class="mono">${p.successful_attempts}/${p.attempts}</td>
                    <td class="mono">${p.success_latency?.mean_sec != null ? `${fmtSec(p.success_latency.mean_sec)} / ${fmtSec(p.success_latency.p95_sec)}` : "—"}</td>
                    <td class="mono">${(p.provider_reported_tokens ?? 0).toLocaleString()}</td>
                    <td class="mono">${p.cost_cny == null ? "—" : p.cost_cny}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <h3 class="card-title">${tr("evalFallbackTitle")}</h3>
            ${fb ? statusPillHtml(fb.status) : ""}
          </div>
          ${fb ? `
            <div class="fallback-card">
              <div><b>Target Case:</b> <span class="mono">${escapeHtml(fb.case_id)}</span> · <b>Injected Fault:</b> ${escapeHtml(fb.fault)}</div>
              <div><b>Fallback Target:</b> <span class="mono">${escapeHtml(fb.real_fallback)}</span> · <b>Telemetry:</b> ${statusPillHtml(fb.telemetry?.model_call_status)} · <b>Assessment:</b> ${statusPillHtml(fb.telemetry?.assessment_status)}</div>
              <div style="font-size:12px; color:#7f1d1d;">
                ${(fb.telemetry?.model_attempts || []).map((a) => `<div>• <span class="mono"><b>${escapeHtml(a.model)}</b> [${escapeHtml(a.status)}]</span> (${fmtSec(a.latency_sec)}): ${escapeHtml(a.message || "")}</div>`).join("")}
              </div>
              <div style="font-size:12px; color:var(--text-secondary);"><b>Fallback Result:</b> Injected primary 503 routed to live <span class="mono">${escapeHtml(fb.real_fallback)}</span>; deterministic core findings were preserved cleanly. (v2 live interactive GLM low-reasoning failover also verified at 8.07s in Handoff 012.)</div>
            </div>
          ` : `<div class="card-sub">No fallback probe recorded.</div>`}
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">${tr("evalMatrixLiveTitle")}</h3>
          <span class="pill pill-slate mono">${cases.length} slices</span>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>${tr("caseColId")}</th>
                <th>${tr("caseColSet")}</th>
                <th>Round 2 Input Parity</th>
                <th>Fixed Baseline</th>
                <th>AdOps Lens Agent</th>
                <th>${tr("caseColStatus")}</th>
              </tr>
            </thead>
            <tbody>
              ${cases.map((c) => {
                const fx = c.systems?.fixed_baseline || {};
                const ag = c.systems?.agent || {};
                const fxPassed = (fx.checks || []).filter((x) => x.passed).length;
                const fxTotal = (fx.checks || []).length;
                const agPassed = (ag.checks || []).filter((x) => x.passed).length;
                const agTotal = (ag.checks || []).length;
                const agHandoffs = flattenCaseHandoffs(ag);
                const r2 = c.round2_match || {};
                const r2Text = r2.same_inputs === true ? `same_inputs=true (${String(r2.pause_sha256 || "").slice(0, 8)}…)` : (r2.same_inputs === false ? "MISMATCH" : "N/A (Single-Pass)");
                return `
                  <tr>
                    <td class="mono" style="font-weight:700;">${escapeHtml(c.case_id)}</td>
                    <td><span class="pill ${c.split === "held_out" ? "pill-purple" : (c.split === "variant" || c.split === "regression" ? "pill-blue" : "pill-slate")}">${escapeHtml(c.split)}</span></td>
                    <td class="mono" style="font-size:12px;">${escapeHtml(r2Text)}</td>
                    <td style="font-size:12.5px;">
                      <div><b>${fxPassed}/${fxTotal} checks</b> · <span class="mono">${sumCaseLatencySec(fx)}</span></div>
                      <div class="mono" style="font-size:11.5px; color:var(--muted);">${escapeHtml(fx.assessment_status || "—")}</div>
                    </td>
                    <td style="font-size:12.5px;">
                      <div><b>${agPassed}/${agTotal} checks</b> · <span class="mono">${sumCaseLatencySec(ag)}</span> · <span class="mono">${sumCaseTokens(ag).toLocaleString()} tok</span></div>
                      <div class="mono" style="font-size:11.5px; color:var(--muted);">${escapeHtml(ag.assessment_status || "—")}${agHandoffs.length ? ` · ${escapeHtml(agHandoffs.map((h) => h.team).join(" & "))}` : ""}</div>
                    </td>
                    <td>${statusPillHtml(c.status)}</td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">${tr("evalFreezeTitle")}</h3>
        </div>
        <div class="mono" style="font-size:12px; color:var(--text-secondary); line-height:1.7;">
          <div><b>rules_sha256:</b> ${escapeHtml(freeze.rules_sha256 || "—")}</div>
          <div><b>heldout_sha256:</b> ${escapeHtml(freeze.heldout_sha256 || "—")}</div>
          <div><b>created_at_utc:</b> ${escapeHtml(ev.created_at_utc || "—")}</div>
        </div>
      </div>
    </div>
  `;
}

function renderChartsAfterDom() {
  if (state.view === "monitor" && state.dashboard) {
    const elTrend = document.getElementById("chart-daily-trend");
    if (elTrend) renderDailyTrendChart(elTrend, state.dashboard, state.lang, state.monitorChartMetric);

    const elContrib = document.getElementById("chart-monitor-contrib");
    const rows = (state.dashboard.breakdowns && state.dashboard.breakdowns[state.dimTab]) || [];
    const isLag = state.dashboard.freshness_status !== "COMPLETE";
    if (elContrib) renderMonitorContributionChart(elContrib, rows, state.lang, isLag);
  } else if (state.view === "investigate" && state.workbenchTab === "charts") {
    const el = document.getElementById("chart-investigate-main");
    const noteEl = document.getElementById("chart-investigate-note");
    if (el) {
      let note = null;
      if (state.chartTab === "waterfall") {
        note = renderLmdiWaterfallChart(el, state.snapshot, state.lang, state.chartFocus);
        if (noteEl) noteEl.textContent = note || (isZh() ? "当运行生成 LMDI 归因或交叉对冲证据后，瀑布图将在此绘制。" : "Waterfall renders once LMDI attribution or cross-offsetting evidence is available.");
      } else {
        note = renderOnsetChangeChart(el, state.snapshot, state.lang, state.chartFocus);
        if (noteEl) noteEl.textContent = note || "";
      }
    }
  } else if (state.view === "eval" && state.evalSummary && state.evalSummary.status !== "pending") {
    const el = document.getElementById("chart-eval-bar");
    if (el) {
      const normalized = {
        ...state.evalSummary,
        systems: (state.evalSummary.systems || []).map((sys) => ({
          ...sys,
          label: sys.system === "agent" ? "AdOps Lens Agent" : sys.label
        }))
      };
      renderEvalChart(el, normalized, state.lang);
    }
  }
}

function render() {
  const root = document.getElementById("app");
  if (!root) return;

  let body = "";
  if (state.view === "monitor") body = renderMonitorView();
  else if (state.view === "investigate") body = renderInvestigateView();
  else body = renderEvalView();

  root.innerHTML = `<div class="shell">${renderTopbar()}${body}</div>`;
  renderChartsAfterDom();
}

async function loadDashboard(datasetId) {
  state.datasetId = datasetId;
  state.calendarOpen = false;
  syncCalendarMonthToDataset(datasetId);
  state.dashboard = await api.getDashboard(datasetId, state.compareMode, state.execMode);
  if (datasetId === "REG-OFFSET-2X2") {
    state.dimTab = "placement_x_dsp";
  } else if (state.dimTab === "placement_x_dsp") {
    state.dimTab = "placement_id";
  }
  render();
}

function activeDatePairText() {
  const c = state.cases.find((item) => item.case_id === state.datasetId);
  const curIso = extractIsoDate(c) || "2026-11-18";
  if (curIso === "2026-12-07") return { en: "December 6 and 7", zh: "12月6日和7日", iso: "2026-12-07" };
  if (curIso === "2026-11-18") return { en: "November 17 and 18", zh: "11月17日和18日", iso: "2026-11-18" };
  return { en: curIso, zh: curIso, iso: curIso };
}

function buildLocalizedQuickAdhocQuery() {
  const dt = activeDatePairText();
  if (isZh()) {
    return `比较 ${dt.zh} 09:00–12:59 的 P01_NativeFeed，按 DSP 查点击率和千次请求收入，哪个 DSP 的千次请求收入变化最大？`;
  }
  return `From 09:00 to 12:59 on ${dt.en}, compare CTR and revenue per thousand requests for P01_NativeFeed by DSP. Which DSP had the largest absolute change in revenue per thousand requests?`;
}

function buildLocalizedInitialQuery(targetHint, activeCompare) {
  const dt = activeDatePairText();
  const isHeroCase = state.datasetId === "INC-001" || dt.iso === "2026-12-07";
  if (isZh()) {
    if (targetHint) {
      return `请排查 ${dt.iso}（${state.datasetId}）在 ${targetHint} 维度上的收入异动原因（${activeCompare.toUpperCase()}），核对起跌时间与变更记录，并说明证据缺口。`;
    }
    if (isHeroCase) {
      return `请排查 ${dt.iso} 较前一日的收入异动原因，核对下午 14:00 的流量规则调整是否需要回滚，并给出证据与后续建议。`;
    }
    return `请排查 ${state.datasetId} 较对比基线（${activeCompare.toUpperCase()}）的收入变化原因，给出结构化证据与后续排查建议。`;
  }
  if (targetHint) {
    return `Investigate revenue anomaly on ${targetHint} for ${dt.iso} (${state.datasetId}, ${activeCompare.toUpperCase()}).`;
  }
  if (isHeroCase) {
    return `Why did advertising revenue drop on ${dt.iso} vs. previous day? Should we roll back the 14:00 traffic filter change, and what evidence is needed next?`;
  }
  return `Investigate revenue changes and candidate causes for ${state.datasetId} (${activeCompare.toUpperCase()}).`;
}

async function launchInvestigation(targetHint = "", focusSlice = null) {
  if (state.isSending) return;
  stopActiveReveal({ markDone: true });
  stopElapsedClock();
  if (activeStreamStopper) {
    activeStreamStopper();
    activeStreamStopper = null;
  }
  const activeCompare = (state.dashboard && state.dashboard.compare_mode_used) || state.compareMode || "dod";
  state.view = "investigate";
  state.calendarOpen = false;
  state.errorBanner = null;
  state.partialBanner = null;
  state.attachMenuOpen = false;
  state.evidenceListOpen = false;
  state.highlightedEvidenceId = null;
  state.expandedEvidences = {};
  state.workbenchTab = "charts";
  state.chartFocus = null;
  state.chartTab = "waterfall";
  state.liveEvents = [];
  state.lastTraceSteps = [];
  state.lastTraceDurationSec = null;
  state.snapshot = null;
  state.messages = [];

  const query = buildLocalizedInitialQuery(targetHint, activeCompare);

  state.isStreaming = true;
  startElapsedClock("init");
  render();

  const res = await api.startInvestigation(
    { case_id: state.datasetId, query, compare: activeCompare, focus_slice: focusSlice },
    state.execMode
  );

  if (!res.ok) {
    stopElapsedClock();
    state.isStreaming = false;
    state.errorBanner = res.detail || { error_code: `HTTP_${res.status}`, message: "Failed to start investigation." };
    render();
    return;
  }

  const started = res.data;
  state.activeRunId = started.run_id;
  state.rootV1RunId = started.run_id;
  window.location.hash = `run=${encodeURIComponent(started.run_id)}`;

  activeStreamStopper = api.streamInvestigation(started.run_id, {
    onProgress: (evtType, parsed) => {
      recordLiveMilestone(evtType, parsed);
      render();
    },
    onComplete: (fullSnap) => {
      const elapsed = stopElapsedClock();
      state.isStreaming = false;
      state.lastTraceSteps = [...state.liveEvents];
      state.lastTraceDurationSec = elapsed;
      state.snapshot = fullSnap;
      syncMessagesFromSnapshot(fullSnap);
      activeStreamStopper = null;
      const textToReveal = fullSnap?.executive_summary?.narrative || fullSnap?.executive_summary?.headline || "";
      const snapKey = `snap:${fullSnap.run_id}`;
      if (textToReveal && !revealedKeys.has(snapKey)) {
        startProgressiveReveal(snapKey, textToReveal, `type-target-snap-${fullSnap.run_id}`);
      }
      render();
    },
    onError: (err, recovered) => {
      const elapsed = stopElapsedClock();
      state.isStreaming = false;
      state.lastTraceSteps = [...state.liveEvents];
      state.lastTraceDurationSec = elapsed;
      if (recovered) {
        state.snapshot = recovered;
        markSnapshotRevealed(recovered);
        syncMessagesFromSnapshot(recovered);
      }
      state.errorBanner = { error_code: err?.error_code || "STREAM_ERROR", message: err?.message || "Investigation stream interrupted." };
      activeStreamStopper = null;
      render();
    }
  });
}

async function triggerSupplement({ file = null, preset = null, demo = null }) {
  if (!state.activeRunId) return;
  stopActiveReveal({ markDone: true });
  stopElapsedClock();
  state.attachMenuOpen = false;
  state.errorBanner = null;
  state.partialBanner = null;

  const parentId = state.activeRunId;
  const res = await api.uploadSupplement(parentId, { file, preset_supplement_id: preset, demo_case: demo }, state.execMode);

  if (!res.ok) {
    state.errorBanner = res.detail || { error_code: `HTTP_${res.status}`, message: "Upload validation failed." };
    render();
    return;
  }

  const d = res.data;
  if (d.coverage_report && d.coverage_report.coverage_status === "PARTIAL") {
    state.partialBanner = d.coverage_report;
  }

  state.activeRunId = d.run_id;
  window.location.hash = `run=${encodeURIComponent(d.run_id)}`;

  if (d.deduplicated && ["COMPLETED", "AWAITING_SUPPLEMENT", "FAILED"].includes(d.status)) {
    const recovered = await api.getInvestigation(d.run_id);
    if (recovered) {
      state.snapshot = recovered;
      syncMessagesFromSnapshot(recovered);
      const snapKey = `snap:${recovered.run_id}`;
      const textToReveal = recovered?.executive_summary?.narrative || recovered?.executive_summary?.headline || "";
      if (textToReveal && !revealedKeys.has(snapKey)) {
        startProgressiveReveal(snapKey, textToReveal, `type-target-snap-${recovered.run_id}`);
      }
    }
    state.chartTab = "waterfall";
    state.chartFocus = null;
    render();
    return;
  }

  state.liveEvents = [];
  state.lastTraceSteps = [];
  state.lastTraceDurationSec = null;
  state.isStreaming = true;
  startElapsedClock("supplement");
  render();

  activeStreamStopper = api.streamInvestigation(d.run_id, {
    onProgress: (evtType, parsed) => {
      recordLiveMilestone(evtType, parsed);
      render();
    },
    onComplete: (fullSnap) => {
      const elapsed = stopElapsedClock();
      state.isStreaming = false;
      state.lastTraceSteps = [...state.liveEvents];
      state.lastTraceDurationSec = elapsed;
      state.snapshot = fullSnap;
      syncMessagesFromSnapshot(fullSnap);
      state.workbenchTab = "charts";
      state.chartTab = "waterfall";
      state.chartFocus = null;
      activeStreamStopper = null;
      const snapKey = `snap:${fullSnap.run_id}`;
      const textToReveal = fullSnap?.executive_summary?.narrative || fullSnap?.executive_summary?.headline || "";
      if (textToReveal && !revealedKeys.has(snapKey)) {
        startProgressiveReveal(snapKey, textToReveal, `type-target-snap-${fullSnap.run_id}`);
      }
      render();
    },
    onError: (err, recovered) => {
      const elapsed = stopElapsedClock();
      state.isStreaming = false;
      state.lastTraceSteps = [...state.liveEvents];
      state.lastTraceDurationSec = elapsed;
      if (recovered) {
        state.snapshot = recovered;
        markSnapshotRevealed(recovered);
      }
      state.errorBanner = { error_code: err?.error_code || "STREAM_ERROR", message: err?.message || "Supplement run interrupted." };
      activeStreamStopper = null;
      render();
    }
  });
}

async function handleFollowupSend(textOverride = null) {
  const input = document.getElementById("followup-input");
  const msg = (textOverride !== null ? textOverride : (input ? input.value : "")).trim();
  if (!msg || state.isSending || state.isStreaming || (!state.snapshot && !canOpenConversation())) return;
  if (input) input.value = "";

  stopActiveReveal({ markDone: true });
  state.errorBanner = null;
  state.isSending = true;
  startElapsedClock("followup");
  state.messages.push({ role: "user", text: msg });
  render();
  const scBefore = document.getElementById("stream-scroll");
  if (scBefore) scBefore.scrollTop = scBefore.scrollHeight;

  const mode = state.execMode;
  if (!state.snapshot) {
    const opened = await api.openConversation(state.datasetId, state.dashboard?.compare_mode_used || state.compareMode, mode);
    const snapshot = opened.ok && await api.getInvestigation(opened.data.run_id);
    if (!snapshot) {
      stopElapsedClock();
      state.errorBanner = { error_code: "CHAT_START", message: isZh() ? "暂时无法开启对话，请重试。" : "Could not open the chat. Please retry." };
      state.messages.pop();
      state.isSending = false;
      render();
      const restored = document.getElementById("followup-input");
      if (restored) restored.value = msg;
      return;
    }
    state.activeRunId = snapshot.run_id;
    state.rootV1RunId = snapshot.run_id;
    state.snapshot = snapshot;
    window.location.hash = `run=${encodeURIComponent(snapshot.run_id)}`;
  }
  const runId = state.activeRunId;
  const res = await api.sendFollowupMessage(runId, state.snapshot, { message: msg }, mode, state.lang);
  stopElapsedClock();
  state.isSending = false;
  if (state.activeRunId !== runId) return;
  if (!res.ok) {
    state.errorBanner = res.detail || { error_code: `HTTP_${res.status}`, message: "Follow-up message failed." };
    render();
    return;
  }

  const reply = res.data;
  state.messages.push({ role: "agent", ...reply });
  if (reply.new_evidences) {
    state.snapshot.evidences = { ...(state.snapshot.evidences || {}), ...reply.new_evidences };
  }
  if (reply.chart_focus) {
    state.workbenchTab = "charts";
    state.chartTab = reply.chart_focus.chart_type === "onset" ? "onset" : "waterfall";
    state.chartFocus = reply.chart_focus;
  }
  if (reply.turn_id && reply.assistant_message && !revealedKeys.has(`msg:${reply.turn_id}`)) {
    startProgressiveReveal(`msg:${reply.turn_id}`, reply.assistant_message, `type-target-msg-${reply.turn_id}`);
  }
  render();
  const sc = document.getElementById("stream-scroll");
  if (sc) sc.scrollTop = sc.scrollHeight;
}

function buildHandoffMarkdown() {
  const s = state.snapshot;
  if (!s) return "";
  const hyps = (s.hypotheses || []).map((h) => `- [${h.status}] ${h.title}`).join("\n");
  const handoffs = (s.executive_summary?.handoffs && s.executive_summary.handoffs.length)
    ? s.executive_summary.handoffs
    : (s.executive_summary?.handoff ? [s.executive_summary.handoff] : []);
  const handoffLines = handoffs.map((h, i) => `- **Handoff Target${handoffs.length > 1 ? ` #${i + 1}` : ""}**: ${h.team} | Stage: ${h.stage} | Segment: ${h.segment} (${(h.evidence_ids || []).join(", ")})`).join("\n");
  return [
    `# AdOps Lens Handoff · ${s.case_id} (${(s.compare_mode_used || "dod").toUpperCase()} · v${s.snapshot_version})`,
    `- **Model**: ${s.model_used || "Deterministic"} (${s.model_call_status || "—"})`,
    `- **Assessment**: ${s.assessment_status || "—"}`,
    `- **Summary**: ${s.executive_summary?.narrative || s.executive_summary?.headline || ""}`,
    handoffLines,
    `## Hypotheses`,
    hyps,
    `## Missing Data`,
    s.missing_data_request ? JSON.stringify(s.missing_data_request) : "None (Complete)"
  ].filter(Boolean).join("\n\n");
}

function bindEvents() {
  const root = document.getElementById("app");
  const fileInput = document.getElementById("csv-file-input");

  if (fileInput) {
    fileInput.addEventListener("change", (e) => {
      const f = e.target.files && e.target.files[0];
      e.target.value = "";
      if (f) triggerSupplement({ file: f });
    });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && (state.calendarOpen || state.attachMenuOpen)) {
      state.calendarOpen = false;
      state.attachMenuOpen = false;
      render();
    }
  });

  document.addEventListener("click", (e) => {
    let dirty = false;
    if (state.calendarOpen && !e.target.closest(".cal-wrap")) {
      state.calendarOpen = false;
      dirty = true;
    }
    if (state.attachMenuOpen && !e.target.closest(".attach-wrap")) {
      state.attachMenuOpen = false;
      dirty = true;
    }
    if (dirty) render();
  });

  root.addEventListener("input", (e) => {
    const inp = e.target.closest("[data-input]");
    if (!inp) return;
    if (inp.getAttribute("data-input") === "monitor-search") {
      state.monitorSearch = inp.value || "";
      const tbody = document.getElementById("monitor-breakdown-tbody");
      if (tbody && state.dashboard) {
        const rows = (state.dashboard.breakdowns && state.dashboard.breakdowns[state.dimTab]) || [];
        tbody.innerHTML = renderBreakdownRowsHtml(rows);
      }
    }
  });

  root.addEventListener("dragover", (e) => {
    const dz = e.target.closest("[data-dropzone='csv']");
    if (!dz) return;
    e.preventDefault();
    dz.classList.add("upload-dropzone--drag");
  });

  root.addEventListener("dragleave", (e) => {
    const dz = e.target.closest("[data-dropzone='csv']");
    if (!dz) return;
    if (!dz.contains(e.relatedTarget)) dz.classList.remove("upload-dropzone--drag");
  });

  root.addEventListener("drop", (e) => {
    const dz = e.target.closest("[data-dropzone='csv']");
    if (!dz) return;
    e.preventDefault();
    dz.classList.remove("upload-dropzone--drag");
    const f = e.dataTransfer?.files && e.dataTransfer.files[0];
    if (f) triggerSupplement({ file: f });
  });

  root.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    stopActiveReveal({ markDone: true });
    const action = btn.getAttribute("data-action");

    if (action === "switch-view") {
      const nextView = btn.getAttribute("data-view");
      state.view = nextView;
      state.calendarOpen = false;
      if (nextView === "monitor") {
        if (!state.dashboard || state.dashboard.case_id !== state.datasetId || state.dashboard.compare_mode_used !== state.compareMode) {
          await loadDashboard(state.datasetId);
          return;
        }
      } else if (nextView === "eval") {
        const [summary, comparison] = await Promise.all([
          api.getEvalSummary(state.execMode),
          api.getEvalComparison(state.execMode)
        ]);
        state.evalSummary = summary;
        state.evalComparison = comparison;
      }
      render();
    } else if (action === "toggle-lang") {
      state.lang = state.lang === "en" ? "zh" : "en";
      render();
    } else if (action === "switch-live") {
      state.execMode = "live_primary";
      state.cases = await api.getCases(state.execMode);
      await loadDashboard(state.datasetId);
    } else if (action === "toggle-calendar") {
      state.calendarOpen = !state.calendarOpen;
      if (state.calendarOpen) syncCalendarMonthToDataset();
      render();
    } else if (action === "cal-prev-month") {
      const months = getAvailableMonths();
      const curYm = `${state.calYear}-${String(state.calMonth).padStart(2, "0")}`;
      const older = months.filter((m) => m < curYm);
      if (older.length) {
        const [y, m] = older[older.length - 1].split("-").map(Number);
        state.calYear = y;
        state.calMonth = m;
        render();
      }
    } else if (action === "cal-next-month") {
      const months = getAvailableMonths();
      const curYm = `${state.calYear}-${String(state.calMonth).padStart(2, "0")}`;
      const newer = months.filter((m) => m > curYm);
      if (newer.length) {
        const [y, m] = newer[0].split("-").map(Number);
        state.calYear = y;
        state.calMonth = m;
        render();
      }
    } else if (action === "select-date") {
      const cid = btn.getAttribute("data-case");
      if (cid) await loadDashboard(cid);
    } else if (action === "set-monitor-metric") {
      state.monitorChartMetric = btn.getAttribute("data-metric") || "revenue";
      render();
    } else if (action === "toggle-anomaly-filter") {
      state.monitorFilterAnomaly = btn.getAttribute("data-only") === "1";
      render();
    } else if (action === "set-dim") {
      state.dimTab = btn.getAttribute("data-dim");
      render();
    } else if (action === "start-investigation") {
      await launchInvestigation("", null);
    } else if (action === "investigate-slice") {
      const target = btn.getAttribute("data-target") || "";
      const dim = btn.getAttribute("data-dim");
      const focusSlice = dim && target ? { dimension: dim, segment: target } : null;
      await launchInvestigation(target, focusSlice);
    } else if (action === "run-verified-replay") {
      const heroId = defaultHeroCaseId(state.cases);
      state.datasetId = heroId;
      state.compareMode = "dod";
      state.dashboard = await api.getDashboard(heroId, "dod", state.execMode);
      syncCalendarMonthToDataset(heroId);
      await launchInvestigation("", null);
    } else if (action === "toggle-evidence-list") {
      state.evidenceListOpen = !state.evidenceListOpen;
      render();
    } else if (action === "toggle-evidence") {
      const eid = btn.getAttribute("data-eid");
      state.expandedEvidences[eid] = !state.expandedEvidences[eid];
      state.highlightedEvidenceId = eid;
      render();
    } else if (action === "inspect-evidence") {
      const eid = btn.getAttribute("data-eid");
      if (!eid) return;
      state.evidenceListOpen = true;
      state.expandedEvidences[eid] = true;
      state.highlightedEvidenceId = eid;
      render();
      const row = document.getElementById(`ev-row-${eid}`);
      if (row) row.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } else if (action === "set-workbench-tab") {
      state.workbenchTab = btn.getAttribute("data-wtab") || "charts";
      render();
    } else if (action === "set-chart-tab") {
      state.chartTab = btn.getAttribute("data-tab");
      render();
    } else if (action === "focus-handoff") {
      const seg = btn.getAttribute("data-segment") || null;
      const eid = btn.getAttribute("data-eid") || null;
      state.workbenchTab = "charts";
      state.chartTab = "waterfall";
      state.chartFocus = { chart_type: "waterfall", segment: seg, evidence_id: eid };
      render();
    } else if (action === "toggle-attach") {
      if (btn.disabled) return;
      state.attachMenuOpen = !state.attachMenuOpen;
      render();
    } else if (action === "pick-local-csv") {
      state.attachMenuOpen = false;
      render();
      if (fileInput) fileInput.click();
    } else if (action === "load-preset-sup") {
      await triggerSupplement({ preset: btn.getAttribute("data-preset") });
    } else if (action === "demo-sup-guardrail") {
      await triggerSupplement({ demo: btn.getAttribute("data-demo") });
    } else if (action === "branch-v1") {
      if (state.rootV1RunId) {
        state.activeRunId = state.rootV1RunId;
        window.location.hash = `run=${encodeURIComponent(state.rootV1RunId)}`;
        const recovered = await api.getInvestigation(state.rootV1RunId);
        if (recovered) {
          markSnapshotRevealed(recovered);
          state.snapshot = recovered;
          syncMessagesFromSnapshot(recovered);
        }
        state.lastTraceSteps = [];
        state.lastTraceDurationSec = null;
        state.errorBanner = null;
        state.partialBanner = null;
        state.evidenceListOpen = false;
        state.highlightedEvidenceId = null;
        state.workbenchTab = "charts";
        state.chartFocus = null;
        state.chartTab = "waterfall";
        render();
      }
    } else if (action === "reset-investigation") {
      stopActiveReveal({ markDone: false });
      stopElapsedClock();
      if (activeStreamStopper) {
        activeStreamStopper();
        activeStreamStopper = null;
      }
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
      state.activeRunId = null;
      state.rootV1RunId = null;
      state.snapshot = null;
      state.isStreaming = false;
      state.isSending = false;
      state.workKind = "init";
      state.lastTraceSteps = [];
      state.lastTraceDurationSec = null;
      state.liveEvents = [];
      state.messages = [];
      state.evidenceListOpen = false;
      state.highlightedEvidenceId = null;
      state.expandedEvidences = {};
      state.workbenchTab = "charts";
      state.chartTab = "waterfall";
      state.chartFocus = null;
      state.attachMenuOpen = false;
      state.errorBanner = null;
      state.partialBanner = null;
      state.copiedTicket = false;
      if (fileInput) fileInput.value = "";
      render();
    } else if (action === "send-followup") {
      await handleFollowupSend(null);
    } else if (action === "quick-ask") {
      await handleFollowupSend(btn.getAttribute("data-q") || "");
    } else if (action === "copy-ticket") {
      const md = buildHandoffMarkdown();
      try {
        await navigator.clipboard.writeText(md);
      } catch {
        // Ignored in restricted headless clipboards
      }
      state.copiedTicket = true;
      render();
      setTimeout(() => {
        state.copiedTicket = false;
        render();
      }, 1800);
    } else if (action === "dismiss-error") {
      state.errorBanner = null;
      render();
    } else if (action === "dismiss-partial") {
      state.partialBanner = null;
      render();
    }
  });

  root.addEventListener("change", async (e) => {
    const sel = e.target.closest("[data-change]");
    if (!sel) return;
    const chg = sel.getAttribute("data-change");
    if (chg === "mode-select") {
      state.execMode = sel.value;
      state.cases = await api.getCases(state.execMode);
      await loadDashboard(state.datasetId);
    }
  });

  root.addEventListener("keydown", async (e) => {
    if (e.key === "Enter" && e.target && e.target.id === "followup-input") {
      e.preventDefault();
      await handleFollowupSend(null);
    }
  });
}

function defaultHeroCaseId(cases) {
  const dec07 = (cases || []).find((c) => extractIsoDate(c) === "2026-12-07");
  return dec07 ? dec07.case_id : "INC-001";
}

async function init() {
  bindEvents();
  const h = await api.checkHealth();
  state.health = h;
  state.backendReachable = Boolean(h.reachable);
  state.execMode = state.backendReachable ? "live_primary" : "offline_preview";
  state.cases = await api.getCases(state.execMode);
  state.datasetId = defaultHeroCaseId(state.cases);
  syncCalendarMonthToDataset(state.datasetId);
  state.dashboard = await api.getDashboard(state.datasetId, state.compareMode, state.execMode);

  // URL hash run recovery (including persisted conversation_messages)
  const hashMatch = window.location.hash.match(/run=([^&]+)/);
  if (hashMatch && state.backendReachable) {
    const rid = decodeURIComponent(hashMatch[1]);
    const recovered = await api.getInvestigation(rid);
    if (recovered && recovered.run_id) {
      state.activeRunId = recovered.run_id;
      let ancestor = recovered.parent_run_id;
      let rootCandidate = recovered.parent_run_id || recovered.run_id;
      while (ancestor) {
        const parentSnap = await api.getInvestigation(ancestor);
        if (!parentSnap || !parentSnap.parent_run_id) {
          rootCandidate = ancestor;
          break;
        }
        ancestor = parentSnap.parent_run_id;
      }
      state.rootV1RunId = rootCandidate;
      state.datasetId = recovered.case_id || state.datasetId;
      state.compareMode = recovered.compare_mode_used || state.compareMode;
      syncCalendarMonthToDataset(state.datasetId);
      markSnapshotRevealed(recovered);
      state.snapshot = recovered;
      syncMessagesFromSnapshot(recovered);
      state.view = "investigate";
      if (window.location.hash.includes("chart=onset")) state.chartTab = "onset";
      if (recovered.mode === "replay") state.execMode = "server_replay";
      state.dashboard = await api.getDashboard(state.datasetId, state.compareMode, state.execMode);
    }
  }
  render();
}

init();
