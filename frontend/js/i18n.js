export const STRINGS = {
  en: {
    brandName: "AdOps Lens",
    brandSub: "An AI Agent for Daily Ad Monetization Analysis",
    tabMonitor: "Daily Monitor",
    tabInvestigate: "AI Investigator",
    tabEval: "Evaluation",
    langToggle: "中文",
    modeLivePrimary: "Live · Primary",
    modeLiveFallback: "Live · Alternate first",
    modeServerReplay: "Replay · Recorded",
    modeOfflinePreview: "Preview · Offline",
    replayBannerTitle: "SERVER REPLAY MODE (Recorded Execution)",
    replayBannerDesc: "Replaying verified trace from `backend/.runs/v2/` (`REPLAYED`). Unrecorded follow-ups use local deterministic lookup.",
    previewBannerTitle: "OFFLINE PREVIEW MODE (Static Fixtures)",
    previewBannerDesc: "Local server unreachable. Start `uvicorn backend.v2.api:app` to enable live DuckDB queries and real LLM responses.",
    degradedBannerTitle: "Model Unavailable — Deterministic Findings Preserved",
    fallbackNoticePrefix: "Replied using",
    monitorTitle: "Daily Ad Monetization Monitor",
    monitorSubtitle: "Inspect daily funnel metrics vs. previous day and launch governed AI investigation on any anomaly.",
    btnEnterInvestigate: "✨ Investigate with AI Agent",
    datePickerLabel: "Target Date",
    calMonthTitle: "November 2026",
    calLegendOk: "Complete",
    calLegendLag: "Data Lag",
    comparePreviousDay: "vs Previous Day (DoD)",
    compareWindowActual: "Baseline Window",
    freshReady: "Data Complete",
    freshLag: "T-1 Data Lag",
    calendarWarningTitle: "Calendar Comparability Guardrail:",
    offsetAlertTitle: "Top-line Offsetting Detected:",
    offsetAlertDesc: "Positive and negative segment swings partially or completely cancel out at aggregate level.",
    chartTrendTitle: "24h Hourly Monitor",
    metricTabRevenue: "Revenue",
    metricTabDelta: "Hourly Delta",
    metricTabIpr: "IPR %",
    chartContribTitle: "Impact Contribution Breakdown",
    chartContribSub: "Top segments ranked by absolute revenue movement",
    breakdownTitle: "Multi-Dimensional Segment Breakdown",
    filterAll: "All",
    filterAnomalies: "Anomalies Only",
    searchPlaceholder: "Search segment...",
    dimPlacement: "Placement",
    dimDsp: "DSP",
    dimMedia: "Media Type",
    dimCross: "Placement × DSP",
    colSegment: "Segment",
    colBaseline: "Baseline",
    colCurrent: "Current",
    colDelta: "Delta",
    colShare: "Abs Share",
    colAction: "Action",
    btnAsk: "✨ Ask AI",
    btnBackMonitor: "← Monitor",
    btnBranchV1: "↺ Branch from Round 1",
    btnReset: "↻ Reset",
    replayQuickRunBtn: "▶ Run Verified Recording (Dec 7)",
    copilotTitle: "AdOps Lens AI Copilot",
    copilotSubtitle: "3-Tier Hybrid Data Access · Evidence-Bound Analysis",
    streamEmptyTitle: "Ready to analyze",
    streamEmptyDesc: "Launch from Daily Monitor or start below to run data quality checks, LMDI decomposition, causal refutation, and ad-hoc DuckDB queries.",
    btnStartNow: "✨ Start AI Investigation",
    agentFindingsTitle: "AI Verified Findings",
    deterministicSummaryToggle: "View structured audit summary",
    resolvedSummaryTitle: "Verified Mid-Funnel Diagnosis & Routing",
    evidenceAccordionPrefix: "Inspected",
    evidenceAccordionSuffix: "auditable data evidences (click to inspect)",
    sourceToggleShow: "▸ Source Data",
    sourceToggleHide: "▾ Hide Source",
    inspectSqlBtn: "📊 Inspect SQL & Table",
    sqlAuditTitle: "READ-ONLY DUCKDB SQL",
    sqlSpecLabel: "Structured Query Spec (Ratio = Sum(Num) / Sum(Den))",
    sqlDeltasTitle: "Matched Cohort Period Deltas",
    missingRecordTitle: "Missing Record ≠ Zero Guardrail",
    handoffCardTitle: "Engineering Handoff",
    handoffListTitle: "Concurrent Engineering Handoffs",
    viewLmdiBtn: "📊 View LMDI",
    missingRequestTitle: "Evidence Boundary Reached · Mid-Funnel Logs Required",
    targetSegment: "Target Segment",
    requiredFields: "Required Schema Fields",
    handoffTeam: "Suggested Team",
    btnUploadCsv: "📂 Choose Mid-Funnel Log CSV…",
    uploadDropHint: "Select your local .csv log via Finder or drag & drop here",
    sampleToggleLabel: "Built-in demo presets (fallback)",
    btnSampleA: "📎 Log A · Validation (sup_opt_1)",
    btnSampleB: "📎 Log B · Timeout (sup_opt_2)",
    btnDemo422: "🛡️ Test HTTP 422 Guardrail",
    btnDemoPartial: "⚠️ Test Partial 1h Guard",
    askPlaceholder: "Ask any ad-hoc slice question, time window, CTR/RPM metric, or chat with the Agent…",
    btnSend: "Send",
    workingInitTitle: "Analyzing anomaly & running audited checks…",
    workingSupplementTitle: "Re-computing 6-factor funnel on uploaded log…",
    workingFollowupTitle: "Planning read-only DuckDB SQL & verifying answer…",
    traceSummaryPrefix: "Audited",
    traceSummarySuffix: "execution steps",
    wfStepQuality: "1. Data Quality",
    wfStepMetrics: "2. Metrics & LMDI",
    wfStepCausal: "3. Onset & Refutation",
    wfStepBoundary: "4. Evidence Boundary",
    wfStepSql: "Ad-Hoc SQL",
    quickAdhocRpm: "From 09:00 to 12:59 on November 17 and 18, compare CTR and revenue per thousand requests for P01_NativeFeed by DSP. Which DSP had the largest absolute change in revenue per thousand requests?",
    quickAdhocRpmShort: "🔎 09–12h CTR & RPM by DSP",
    quickRollback: "Did the 14:00 traffic rule trigger the drop, or did it start earlier?",
    quickRollbackShort: "⏱️ Check 14:00 Rollback?",
    quickOffset: "How much did Rewarded Video offset the Native Feed drop?",
    quickOffsetShort: "⚖️ Offsetting Impact",
    quickBoundary: "Why must we stop here and request mid-funnel logs?",
    quickBoundaryShort: "🛑 Why Stop & Request Logs?",
    wbTabCharts: "📊 Charts",
    wbTabHypotheses: "💡 Hypotheses",
    wbTabAudit: "🛡️ Audit & Trace",
    tabWaterfall: "LMDI Waterfall",
    tabOnset: "24h Onset & Changes",
    hypTitle: "Hypotheses & Counter-Evidence",
    ledgerTitle: "Diagnostic Check Ledger",
    telemetryTitle: "Run & Model Telemetry",
    btnExportTicket: "📋 Copy Ticket",
    copiedTicket: "Copied ✓",
    guardrail422Title: "HTTP 422 Guardrail Blocked Invalid CSV",
    guardrail422Note: "Parent pause snapshot preserved untouched.",
    partialWarnTitle: "Partial Supplement Coverage Detected",
    externalEvidenceTitle: "External Evidence Required (CSV Disabled)",
    externalEvidenceNote: "This issue points to external ad-platform or landing-page conversion telemetry outside this workspace. Automated CSV upload is disabled.",
    evalTitle: "Evaluation & Empirical Evidence",
    evalCallout: "Read-only evidence exhibit: proves why AdOps Lens is not a thin LLM wrapper — combining 4 classes of code-level guardrails, SHA-256 held-out validation, 3-way baseline comparisons, 5/5 unseen generalization, and DeepSeek vs. GLM ablation.",
    evalGuardrailsTitle: "4-Class Code-Level Guardrail Architecture",
    evalComparisonTitle: "Layer 1 · 3-Way Comparative Experiment (Standard 7 + Ad-Hoc 10)",
    evalAblationTitle: "Layers 2–4 · Iteration, Unseen H01–H05 & Model Ablation",
    evalPractitionerTitle: "Practitioner Workflow Breakdown vs. Automated Runtime",
    evalPendingBadge: "Pending Eval Run",
    evalAutoCompleteBadge: "v1 Frozen Complete · v2 Comparison Pending",
    evalAllCompleteBadge: "v1 Frozen & 3-Way Comparison Complete",
    evalPendingDesc: "Live benchmark summary (`/api/eval/summary`) has not been generated yet.",
    evalAutoCompleteDesc: "Locked v1 automated benchmark (`7/7` core, `3/3` held-out, `1/1` variant, `1/1` regression) completed on frozen datasets. Unconstrained LLM & 10 ad-hoc comparative runs update automatically from `/api/eval/comparison`.",
    evalDesignTitle: "Locked Evaluation Scenarios",
    evalMatrixLiveTitle: "Case-by-Case Quantitative Matrix (All 9 Slices)",
    evalProviderTitle: "Model Provider Telemetry & Tokens",
    evalFallbackTitle: "Injected HTTP 503 Real Fallback Verification",
    evalFreezeTitle: "Dataset & Rules Checksums (SHA-256)",
    evalTargetQ10: "Field Pilot Adoption Target: ≥ 50% active human operation time reduction (strictly separating warehouse SQL queue wait).",
    caseColId: "Blind Case ID",
    caseColSet: "Split",
    caseColScenario: "Diagnostic Scenario",
    caseColExpected: "Expected Guardrail",
    caseColStatus: "Status"
  },
  zh: {
    brandName: "AdOps Lens",
    brandSub: "广告商业化日常数据分析智能体",
    tabMonitor: "日常监控",
    tabInvestigate: "AI 深度分析",
    tabEval: "评测报告",
    langToggle: "EN",
    modeLivePrimary: "在线 · 主模型",
    modeLiveFallback: "在线 · 优先使用备选模型",
    modeServerReplay: "服务端回放 · 真实录制",
    modeOfflinePreview: "离线预览 · 静态样例",
    replayBannerTitle: "服务端回放模式（REPLAYED · Verified Recording）",
    replayBannerDesc: "当前从本地 `backend/.runs/v2/` 回放已验证的执行轨迹（`REPLAYED`）。未录制的追问走本地查表。",
    previewBannerTitle: "离线静态预览模式（Offline Preview）",
    previewBannerDesc: "未检测到本地后端服务，当前展示静态预览数据。启动 `uvicorn backend.v2.api:app` 可启用真 DuckDB 与大模型交互。",
    degradedBannerTitle: "模型调用不可用 / 降级 — 确定性排查结果已保留",
    fallbackNoticePrefix: "已切换，本轮由",
    monitorTitle: "广告商业化日常经营监控",
    monitorSubtitle: "按日历查看大盘核心指标与较前一日变化，点击一键呼出 AI 智能体完成取数、归因与排雷。",
    btnEnterInvestigate: "✨ 一键 AI 深度分析",
    datePickerLabel: "监测日期",
    calMonthTitle: "2026 年 11 月",
    calLegendOk: "数据完备",
    calLegendLag: "T-1 数据延迟",
    comparePreviousDay: "较前一日 (DoD)",
    compareWindowActual: "对照基准日",
    freshReady: "数据完备",
    freshLag: "T-1 数据延迟",
    calendarWarningTitle: "日期可比性警示：",
    offsetAlertTitle: "检测到正负对冲掩盖：",
    offsetAlertDesc: "不同广告位一涨一跌在大盘上互相抵消了一部分，建议直接点击排查穿透明细。",
    chartTrendTitle: "24 小时分时监控",
    metricTabRevenue: "收入走势",
    metricTabDelta: "分时差额",
    metricTabIpr: "展示率 IPR",
    chartContribTitle: "异动贡献拆解",
    chartContribSub: "按绝对收入变动排序（红色拖累 vs 绿色对冲）",
    breakdownTitle: "多维度业务切片拆解",
    filterAll: "全部",
    filterAnomalies: "仅看异常",
    searchPlaceholder: "搜索切片名称...",
    dimPlacement: "广告位",
    dimDsp: "需求方 DSP",
    dimMedia: "媒体类型",
    dimCross: "广告位 × DSP",
    colSegment: "业务切片",
    colBaseline: "基线收入",
    colCurrent: "当期收入",
    colDelta: "净差额",
    colShare: "绝对波动占比",
    colAction: "操作",
    btnAsk: "✨ 问 AI",
    btnBackMonitor: "← 返回监控",
    btnBranchV1: "↺ 从第 1 轮分叉",
    btnReset: "↻ 重置",
    replayQuickRunBtn: "▶ 运行已录制轨迹 (12月7日)",
    copilotTitle: "AdOps Lens 智能分析助手",
    copilotSubtitle: "三层混合取数决策 · 零算术幻觉证据链",
    streamEmptyTitle: "准备就绪",
    streamEmptyDesc: "从日常监控切入或点击下方按钮，执行数据质检、LMDI 因子拆解、变更先序排雷与自由 SQL 查数。",
    btnStartNow: "✨ 启动 AI 深度分析",
    agentFindingsTitle: "AI 核验结论",
    deterministicSummaryToggle: "展开结构化核验底稿",
    resolvedSummaryTitle: "中段核验结论与派单路由",
    evidenceAccordionPrefix: "已完成",
    evidenceAccordionSuffix: "项可审计数据证据核验（点击展开源表 / SQL）",
    sourceToggleShow: "▸ 源数据 / SQL",
    sourceToggleHide: "▾ 收起",
    inspectSqlBtn: "📊 查看只读 SQL 与明细表",
    sqlAuditTitle: "受控只读 DUCKDB SQL",
    sqlSpecLabel: "结构化查询口径（比率强制先求和再相除）",
    sqlDeltasTitle: "同组切片跨期变化对照",
    missingRecordTitle: "缺记录不等于零护栏（Missing Record ≠ Zero）",
    handoffCardTitle: "研发交接建议",
    handoffListTitle: "并发工程交接清单",
    viewLmdiBtn: "📊 查看 LMDI",
    missingRequestTitle: "证据边界停步 · 需补充中段漏斗日志",
    targetSegment: "目标切片",
    requiredFields: "缺失 Schema 字段",
    handoffTeam: "建议协同团队",
    btnUploadCsv: "📂 选择本地补数日志 CSV…",
    uploadDropHint: "点击从文件夹选择 .csv 日志文件，或直接拖拽到此处",
    sampleToggleLabel: "内置演示样例（备用快捷入口）",
    btnSampleA: "📎 日志 A · 素材校验 (sup_opt_1)",
    btnSampleB: "📎 日志 B · 超时分支 (sup_opt_2)",
    btnDemo422: "🛡️ 演示 HTTP 422 漏斗护栏拦截",
    btnDemoPartial: "⚠️ 演示局部 1 小时补数保护",
    askPlaceholder: "直接提问任意时段、维度、CTR/RPM 对比，或与 Agent 自由对话…",
    btnSend: "发送",
    workingInitTitle: "正在执行确定性核验与智能分析…",
    workingSupplementTitle: "正在基于新日志重算六因子漏斗与归因…",
    workingFollowupTitle: "正在生成只读 DuckDB SQL 并核验口径…",
    traceSummaryPrefix: "已核验",
    traceSummarySuffix: "步执行轨迹",
    wfStepQuality: "1. 数据质检",
    wfStepMetrics: "2. 指标与归因",
    wfStepCausal: "3. 起跌与排雷",
    wfStepBoundary: "4. 证据边界",
    wfStepSql: "动态 SQL",
    quickAdhocRpm: "比较 11月17日和18日 09:00–12:59 的 P01_NativeFeed，按 DSP 查点击率和千次请求收入，哪个 DSP 的千次请求收入变化最大？",
    quickAdhocRpmShort: "🔎 查 09–12点分平台 CTR & RPM",
    quickRollback: "下午 14:00 的流量规则需要回滚吗？起跌是什么时候？",
    quickRollbackShort: "⏱️ 14:00 规则需要回滚吗？",
    quickOffset: "激励视频的增长抵消了多少信息流的下跌？",
    quickOffsetShort: "⚖️ 抵消比例计算",
    quickBoundary: "为什么必须停下来补充中段日志？",
    quickBoundaryShort: "🛑 为什么缺数停步？",
    wbTabCharts: "📊 归因图表",
    wbTabHypotheses: "💡 假设与交接",
    wbTabAudit: "🛡️ 审计与台账",
    tabWaterfall: "LMDI 瀑布图",
    tabOnset: "24h 起跌与变更",
    hypTitle: "候选假设与反证排雷",
    ledgerTitle: "排查检查台账（Check Ledger）",
    telemetryTitle: "运行态与模型调用明细",
    btnExportTicket: "📋 复制交接单",
    copiedTicket: "已复制 ✓",
    guardrail422Title: "HTTP 422 校验护栏已拦截异常上传",
    guardrail422Note: "父暂停快照保持完好未受损。",
    partialWarnTitle: "检测到局部覆盖补数（Partial Coverage）",
    externalEvidenceTitle: "需外部证据确认（已禁用 CSV 上传）",
    externalEvidenceNote: "该问题指向投放平台或落地页外部转化链路，无法通过本地补数 CSV 续跑，已自动禁用上传入口。",
    evalTitle: "评测报告与实证对照",
    evalCallout: "只读实验展板：呈现 4 层递进科学证据——代码级 4 类防错护栏、三方对照实验、迭代复测、5 题全新未见泛化（5/5 vs 裸大模型 1/5）及 DeepSeek 与 GLM 消融对比。",
    evalGuardrailsTitle: "四类代码级防错护栏架构",
    evalComparisonTitle: "第一层 · 三方对照实验（7 道标准案 + 10 道临时追问）",
    evalAblationTitle: "第二至四层 · 工程迭代、未见题泛化（H01–H05）与模型消融",
    evalPractitionerTitle: "人工从业者流程拆解 vs. 自动化实测耗时",
    evalPendingBadge: "待跑批实测",
    evalAutoCompleteBadge: "v1 盲测已完成 · v2 三方对照待 Codex 回传",
    evalAllCompleteBadge: "v1 盲测与三方对照全部完成",
    evalPendingDesc: "后端暂未产出 `/api/eval/summary` 实测汇总。",
    evalAutoCompleteDesc: "已完成锁定数据集自动化评测（核心 7/7、Held-Out 3/3、独立变体 1/1、回归防倒退 1/1）。无约束大模型基线与 10 题临时追问对照将在 Codex 生成 `/api/eval/comparison` 后自动点亮。",
    evalDesignTitle: "锁定评测场景设计",
    evalMatrixLiveTitle: "逐案定量核验明细矩阵（全部 9 条评测切片）",
    evalProviderTitle: "模型调用遥测与 Token 计量",
    evalFallbackTitle: "真实 HTTP 503 注入故障转移验证",
    evalFreezeTitle: "评测规则与数据集冻结指纹（SHA-256）",
    evalTargetQ10: "真实试点拟议采纳标准（目标而非实测断言）：主动人工操作时间降低 ≥ 50%（严格剥离数仓排队耗时）。",
    caseColId: "盲化编号",
    caseColSet: "集合划分",
    caseColScenario: "场景机制设计",
    caseColExpected: "预期护栏与核验能力",
    caseColStatus: "评测状态"
  }
};

export function t(lang, key) {
  return (STRINGS[lang] && STRINGS[lang][key]) || STRINGS.en[key] || key;
}

export function humanStatusText(lang, status, assessmentStatus) {
  const code = assessmentStatus || status || "";
  const zhMap = {
    AWAITING_SUPPLEMENT: "待补充中段日志",
    STAGE_UNRESOLVED: "证据边界停步 · 待补充中段日志",
    COMPLETED: "分析完成",
    STAGE_IDENTIFIED: "根因环节已确认",
    MIX_DOMINATED_SHIFT: "结构占比转移主导（Mix Shift）",
    OFFSETTING_MOVEMENTS: "正负切片对冲抵消",
    EXTERNAL_EVIDENCE_REQUIRED: "需外部转化证据",
    ANOMALY_LOCALIZED: "异常切片已定位",
    WITHIN_NORMAL_BAND: "大盘正常波动区间",
    DATA_INCOMPLETE: "T-1 数据未到齐",
    RUNNING: "正在分析...",
    FAILED: "运行失败"
  };
  const enMap = {
    AWAITING_SUPPLEMENT: "Awaiting Mid-Funnel Logs",
    STAGE_UNRESOLVED: "Boundary Stop · Awaiting Logs",
    COMPLETED: "Analysis Complete",
    STAGE_IDENTIFIED: "Stage & Handoff Confirmed",
    MIX_DOMINATED_SHIFT: "Mix-Dominated Shift",
    OFFSETTING_MOVEMENTS: "Offsetting Movements",
    EXTERNAL_EVIDENCE_REQUIRED: "External Evidence Needed",
    ANOMALY_LOCALIZED: "Anomaly Localized",
    WITHIN_NORMAL_BAND: "Within Normal Band",
    DATA_INCOMPLETE: "T-1 Data Incomplete",
    RUNNING: "Analyzing...",
    FAILED: "Failed"
  };
  const table = lang === "zh" ? zhMap : enMap;
  if (assessmentStatus && status === "COMPLETED" && table[assessmentStatus]) {
    return `${lang === "zh" ? "已完成" : "Done"} · ${table[assessmentStatus]}`;
  }
  return table[code] || code || "—";
}

export function localizeLedgerLabel(lang, item) {
  if (!item) return "";
  if (lang !== "zh") return item.label || item.step || item.scope || "";
  const id = String(item.scope || item.step || item.id || item.label || "").toLowerCase();
  if (id.includes("calendar") || id.includes("weekend") || id.includes("holiday")) return "日历可比性校验（跨周末/节假日警示）";
  if (id.includes("quality") || id.includes("gate") || id.includes("core scan")) return "L1 数据完整性与基础指标扫描";
  if (id.includes("placement") || id.includes("reconcil")) return "广告位与 DSP 互斥对账";
  if (id.includes("factor") || (id.includes("lmdi") && !id.includes("funnel"))) return "LMDI 收入三因子拆解";
  if (id.includes("mix") || id.includes("within-cohort")) return "结构占比 vs 切片内单价效应";
  if (id.includes("onset") || id.includes("logged changes")) return "分小时起跌点与变更时间轴核验";
  if (id.includes("mid-funnel") || id.includes("mid_funnel")) return "中段广告漏斗日志（响应/竞得）";
  if (id.includes("landing") || id.includes("conversion")) return "落地页与外部转化链路";
  return item.label || item.scope || "";
}

export function fmtCny(val, decimals = 0) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return "¥" + Number(val).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals
  });
}

export function fmtSignedCny(val, decimals = 0) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const n = Number(val);
  const sign = n > 0 ? "+" : (n < 0 ? "-" : "");
  return `${sign}¥${Math.abs(n).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals
  })}`;
}

export function fmtPct(val, signed = true) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const n = Number(val);
  const sign = signed && n > 0 ? "+" : "";
  return `${sign}${n.toFixed(2)}%`;
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function fmtRichText(str) {
  return escapeHtml(str)
    .replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\n/g, "<br/>");
}
