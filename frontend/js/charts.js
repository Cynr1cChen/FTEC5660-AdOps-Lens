const managedEls = new Set();
let resizeBound = false;

function getOrInitChart(el) {
  if (!el || typeof window.echarts === "undefined") return null;
  let inst = window.echarts.getInstanceByDom(el);
  if (!inst) {
    inst = window.echarts.init(el);
    managedEls.add(el);
  }
  if (!resizeBound) {
    resizeBound = true;
    window.addEventListener("resize", () => {
      for (const node of managedEls) {
        if (!document.body.contains(node)) {
          managedEls.delete(node);
          continue;
        }
        const chart = window.echarts.getInstanceByDom(node);
        if (chart) chart.resize();
      }
    });
  }
  return inst;
}

export function renderDailyTrendChart(el, dashboard, lang, metricTab = "revenue") {
  const chart = getOrInitChart(el);
  if (!chart || !dashboard || !dashboard.hourly_series) return;

  const hs = dashboard.hourly_series;
  const hours = (hs.hours || []).map((h) => `${String(h).padStart(2, "0")}:00`);
  const baseVals = hs.baseline_revenue_cny || [];
  const curVals = hs.current_revenue_cny || [];
  const baseIpr = hs.baseline_ipr || [];
  const curIpr = hs.current_ipr || [];
  const isLag = dashboard.freshness_status !== "COMPLETE";
  const netDeltaPct = dashboard.kpis?.net_delta_pct;
  const isAnomaly = (netDeltaPct !== null && netDeltaPct !== undefined && Number(netDeltaPct) <= -4.2) || Boolean(dashboard.offsetting_detected);
  const actualColor = isLag ? "#B45309" : (isAnomaly ? "#DC2626" : "#1D4ED8");

  // Detect contiguous null spans dynamically for missing hourly partitions
  const markAreas = [];
  if (isLag && curVals.length === hours.length) {
    let spanStart = null;
    for (let i = 0; i < curVals.length; i++) {
      const isNull = curVals[i] === null || curVals[i] === undefined;
      if (isNull && spanStart === null) {
        spanStart = i;
      } else if (!isNull && spanStart !== null) {
        markAreas.push([
          { xAxis: hours[spanStart], itemStyle: { color: "rgba(217, 119, 6, 0.14)" }, name: lang === "zh" ? `${hours[spanStart]}–${hours[i - 1]} 缺失` : `${hours[spanStart]}–${hours[i - 1]} Missing` },
          { xAxis: hours[i - 1] }
        ]);
        spanStart = null;
      }
    }
    if (spanStart !== null) {
      markAreas.push([
        { xAxis: hours[spanStart], itemStyle: { color: "rgba(217, 119, 6, 0.14)" }, name: lang === "zh" ? `${hours[spanStart]}–${hours[hours.length - 1]} 缺失` : `${hours[spanStart]}–${hours[hours.length - 1]} Missing` },
        { xAxis: hours[hours.length - 1] }
      ]);
    }
  }

  if (metricTab === "delta") {
    const deltas = hours.map((_, i) => {
      const b = baseVals[i];
      const c = curVals[i];
      if (b == null || c == null) return null;
      const diff = Number((Number(c) - Number(b)).toFixed(2));
      return {
        value: diff,
        itemStyle: {
          color: diff >= 0 ? "#059669" : "#DC2626",
          borderRadius: diff >= 0 ? [3, 3, 0, 0] : [0, 0, 3, 3]
        }
      };
    });
    chart.setOption({
      animationDuration: 280,
      grid: { top: 32, right: 16, bottom: 26, left: 56 },
      tooltip: {
        trigger: "axis",
        valueFormatter: (v) => (v == null ? (lang === "zh" ? "缺失" : "Missing") : `${Number(v) >= 0 ? "+" : "-"}¥${Math.abs(Number(v)).toLocaleString("en-US", { maximumFractionDigits: 2 })}`)
      },
      legend: { top: 2, right: 6, textStyle: { fontSize: 11.5, color: "#475569" } },
      xAxis: {
        type: "category",
        data: hours,
        axisLabel: { color: "#64748B", fontSize: 11, interval: 2 },
        axisLine: { lineStyle: { color: "#E2E8F0" } }
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#64748B", fontSize: 11, formatter: (v) => `${v >= 0 ? "+" : "-"}¥${Math.abs(v / 1000).toFixed(1)}k` },
        splitLine: { lineStyle: { color: "#F1F5F9" } }
      },
      series: [{
        name: lang === "zh" ? "分时收入净差额" : "Hourly Revenue Delta",
        type: "bar",
        data: deltas,
        markArea: markAreas.length ? { data: markAreas, label: { color: "#92400E", fontWeight: 700, position: "insideTop" } } : undefined
      }]
    }, true);
    return;
  }

  if (metricTab === "ipr") {
    chart.setOption({
      animationDuration: 280,
      grid: { top: 32, right: 16, bottom: 26, left: 52 },
      tooltip: {
        trigger: "axis",
        valueFormatter: (v) => (v == null ? (lang === "zh" ? "缺失" : "Missing") : `${(Number(v) * 100).toFixed(2)}%`)
      },
      legend: { top: 2, right: 6, textStyle: { fontSize: 11.5, color: "#475569" } },
      xAxis: {
        type: "category",
        data: hours,
        axisLabel: { color: "#64748B", fontSize: 11, interval: 2 },
        axisLine: { lineStyle: { color: "#E2E8F0" } }
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#64748B", fontSize: 11, formatter: (v) => `${(Number(v) * 100).toFixed(0)}%` },
        splitLine: { lineStyle: { color: "#F1F5F9" } }
      },
      series: [
        {
          name: `${dashboard.baseline_date_label || "Baseline"} IPR`,
          type: "line",
          data: baseIpr,
          smooth: 0.25,
          symbol: "none",
          lineStyle: { color: "#94A3B8", width: 2, type: "dashed" }
        },
        {
          name: `${dashboard.date_label || "Current"} IPR`,
          type: "line",
          data: curIpr,
          smooth: 0.25,
          symbolSize: 5,
          connectNulls: false,
          itemStyle: { color: actualColor },
          lineStyle: { color: actualColor, width: 2.5 },
          markArea: markAreas.length ? { data: markAreas, label: { color: "#92400E", fontWeight: 700, position: "insideTop" } } : undefined
        }
      ]
    }, true);
    return;
  }

  chart.setOption({
    animationDuration: 320,
    grid: { top: 34, right: 16, bottom: 26, left: 54 },
    tooltip: {
      trigger: "axis",
      valueFormatter: (v) => (v == null ? (lang === "zh" ? "缺失" : "Missing") : `¥${Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 })}`)
    },
    legend: {
      top: 2,
      right: 6,
      textStyle: { fontSize: 11.5, color: "#475569" }
    },
    xAxis: {
      type: "category",
      data: hours,
      axisLabel: { color: "#64748B", fontSize: 11, interval: 2 },
      axisLine: { lineStyle: { color: "#E2E8F0" } }
    },
    yAxis: {
      type: "value",
      axisLabel: {
        color: "#64748B",
        fontSize: 11,
        formatter: (v) => `¥${(v / 1000).toFixed(0)}k`
      },
      splitLine: { lineStyle: { color: "#F1F5F9" } }
    },
    series: [
      {
        name: dashboard.baseline_date_label || (lang === "zh" ? "对比基线" : "Baseline"),
        type: "line",
        data: baseVals,
        smooth: 0.25,
        symbol: "none",
        lineStyle: { color: "#94A3B8", width: 2, type: "dashed" }
      },
      {
        name: dashboard.date_label || (lang === "zh" ? "当期收入" : "Current"),
        type: "line",
        data: curVals,
        smooth: 0.25,
        symbolSize: 5,
        connectNulls: false,
        itemStyle: { color: actualColor },
        lineStyle: { color: actualColor, width: 2.6 },
        areaStyle: {
          color: isLag ? "rgba(180, 83, 9, 0.08)" : (isAnomaly ? "rgba(220, 38, 38, 0.08)" : "rgba(29, 78, 216, 0.08)")
        },
        markArea: markAreas.length ? { data: markAreas, label: { color: "#92400E", fontWeight: 700, position: "insideTop" } } : undefined
      }
    ]
  }, true);
}

export function renderMonitorContributionChart(el, rows, lang, isLag) {
  const chart = getOrInitChart(el);
  if (!chart || !Array.isArray(rows) || !rows.length) return;

  const validDeltaRows = rows.filter((r) => r.delta_cny !== null && r.delta_cny !== undefined);
  if (isLag || !validDeltaRows.length) {
    const topRev = [...rows]
      .sort((a, b) => (b.current_cny || 0) - (a.current_cny || 0))
      .slice(0, 8)
      .reverse();
    chart.setOption({
      animationDuration: 280,
      grid: { top: 24, right: 64, bottom: 24, left: 136 },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (v) => `¥${Number(v || 0).toLocaleString("en-US", { maximumFractionDigits: 0 })}`
      },
      xAxis: {
        type: "value",
        axisLabel: { color: "#64748B", fontSize: 10.5, formatter: (v) => `¥${(v / 1000).toFixed(0)}k` },
        splitLine: { lineStyle: { color: "#F1F5F9" } }
      },
      yAxis: {
        type: "category",
        data: topRev.map((r) => r.segment.replace("Placement_", "").replace("DSP_", "")),
        axisLabel: { color: "#334155", fontSize: 11, width: 128, overflow: "truncate" },
        axisLine: { lineStyle: { color: "#E2E8F0" } }
      },
      series: [{
        name: lang === "zh" ? "暂估当期收入（待完整对比）" : "Provisional Revenue",
        type: "bar",
        barMaxWidth: 20,
        data: topRev.map((r) => ({
          value: Number(r.current_cny || 0),
          itemStyle: { color: "#D97706", borderRadius: [0, 4, 4, 0] }
        })),
        label: {
          show: true,
          position: "right",
          fontSize: 10.5,
          color: "#92400E",
          formatter: (p) => `¥${(p.value / 1000).toFixed(1)}k`
        }
      }]
    }, true);
    return;
  }

  const top = [...validDeltaRows]
    .sort((a, b) => Math.abs(b.delta_cny || 0) - Math.abs(a.delta_cny || 0))
    .slice(0, 8)
    .reverse();

  chart.setOption({
    animationDuration: 280,
    grid: { top: 20, right: 68, bottom: 24, left: 138 },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (v) => `${Number(v) >= 0 ? "+" : "-"}¥${Math.abs(Number(v)).toLocaleString("en-US", { maximumFractionDigits: 0 })}`
    },
    xAxis: {
      type: "value",
      axisLabel: { color: "#64748B", fontSize: 10.5, formatter: (v) => `${v >= 0 ? "" : "-"}¥${Math.abs(v / 1000).toFixed(0)}k` },
      splitLine: { lineStyle: { color: "#F1F5F9" } }
    },
    yAxis: {
      type: "category",
      data: top.map((r) => r.segment.replace("Placement_", "").replace("DSP_", "")),
      axisLabel: { color: "#334155", fontSize: 11, fontWeight: 600, width: 130, overflow: "truncate" },
      axisLine: { lineStyle: { color: "#E2E8F0" } }
    },
    series: [{
      name: lang === "zh" ? "收入净变动" : "Revenue Delta",
      type: "bar",
      barMaxWidth: 20,
      data: top.map((r) => {
        const val = Number(r.delta_cny || 0);
        return {
          value: val,
          itemStyle: {
            color: val >= 0 ? "#059669" : "#DC2626",
            borderRadius: val >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4]
          }
        };
      }),
      label: {
        show: true,
        position: (p) => (p.value >= 0 ? "right" : "left"),
        fontSize: 10.5,
        fontWeight: 700,
        formatter: (p) => {
          const v = Number(p.value);
          if (Math.abs(v) < 1) return "¥0";
          return `${v > 0 ? "+" : "-"}¥${(Math.abs(v) / 1000).toFixed(1)}k`;
        }
      }
    }]
  }, true);
}

const LMDI_FACTOR_DEFS = [
  ["lmdi_requests_cny", "Req"],
  ["lmdi_impressions_cny", "Impr"],
  ["lmdi_response_rate_cny", "Resp%"],
  ["lmdi_valid_rate_cny", "Valid%"],
  ["lmdi_win_rate_cny", "Win%"],
  ["lmdi_show_rate_cny", "Show%"],
  ["lmdi_ipr_cny", "IPR"],
  ["lmdi_ecpm_cny", "eCPM"]
];

function selectLmdiEvidence(snapshot, chartFocus) {
  const evMap = (snapshot && snapshot.evidences) || {};
  const list = Object.values(evMap).filter((ev) => ev && ev.tool_name === "decompose_revenue_lmdi");
  if (!list.length) return null;

  if (chartFocus && chartFocus.evidence_id && evMap[chartFocus.evidence_id]?.tool_name === "decompose_revenue_lmdi") {
    return evMap[chartFocus.evidence_id];
  }

  const pickHighest = (items) => items.reduce((best, cur) => {
    const bf = Number(best?.structured_facts?.factor_count ?? 0);
    const cf = Number(cur?.structured_facts?.factor_count ?? 0);
    return cf >= bf ? cur : best;
  });

  if (chartFocus && chartFocus.segment) {
    const segMatches = list.filter((ev) => ev.segment === chartFocus.segment);
    if (segMatches.length) return pickHighest(segMatches);
  }

  const handoffSeg = snapshot?.executive_summary?.handoff?.segment;
  if (handoffSeg) {
    const handoffMatches = list.filter((ev) => ev.segment === handoffSeg && !String(ev.evidence_id).startsWith("ev_turn_"));
    if (handoffMatches.length) return pickHighest(handoffMatches);
  }

  const coreList = list.filter((ev) => !String(ev.evidence_id).startsWith("ev_turn_"));
  return pickHighest(coreList.length ? coreList : list);
}

function buildWaterfallData(snapshot, lang, chartFocus) {
  const ev = selectLmdiEvidence(snapshot, chartFocus);
  if (ev && ev.structured_facts) {
    const f = ev.structured_facts;
    const factors = [{ label: lang === "zh" ? "基线" : "Baseline", val: Number(f.baseline_rev_cny || 0), isTotal: true }];
    let roundedSum = 0;

    for (const [key, lbl] of LMDI_FACTOR_DEFS) {
      if (f[key] !== undefined && f[key] !== null) {
        const raw = Number(f[key]);
        const r2 = Number(raw.toFixed(2));
        roundedSum += r2;
        factors.push({ label: lbl, val: raw, isTotal: false });
      }
    }

    const boundaryList = Array.isArray(f.boundary_segments_exact_delta) ? f.boundary_segments_exact_delta : [];
    const boundarySum = boundaryList.reduce((acc, row) => acc + Number(row.delta_cny || 0), 0);
    if (Math.abs(boundarySum) >= 0.01) {
      roundedSum += Number(boundarySum.toFixed(2));
      factors.push({ label: lang === "zh" ? "边界零值" : "Boundary", val: boundarySum, isTotal: false });
    }

    factors.push({ label: lang === "zh" ? "当期" : "Current", val: Number(f.anomaly_rev_cny || 0), isTotal: true });

    const exact = Number(f.exact_total_delta_cny ?? (Number(f.anomaly_rev_cny || 0) - Number(f.baseline_rev_cny || 0)));
    const fcount = Number(f.factor_count ?? Math.max(0, factors.length - 2));
    const hasRoundDiff = Math.abs(roundedSum - exact) >= 0.005;
    const fmt = (n) => `${n > 0 ? "+" : (n < 0 ? "-" : "")}¥${Math.abs(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

    let note = `${ev.segment} (${ev.evidence_id}) · ${fcount}-factor LMDI exact delta ${fmt(exact)}.`;
    if (lang === "zh") {
      note = `${ev.segment}（${ev.evidence_id}）· ${fcount} 因子 LMDI 精确总差额 ${fmt(exact)}。`;
    }
    if (hasRoundDiff) {
      note += lang === "zh"
        ? ` 逐项保留两位小数之和为 ${fmt(roundedSum)}（属展示舍入差）。`
        : ` Displayed 2-decimal items sum to ${fmt(roundedSum)} (display rounding difference).`;
    }

    return {
      title: `${ev.segment} · ${fcount}-Factor LMDI`,
      factors,
      note
    };
  }

  // Fallback visualization for pure cross-offsetting (e.g. REG-OFFSET-2X2)
  const evMap = (snapshot && snapshot.evidences) || {};
  const crossRank = Object.values(evMap).find(
    (item) => item && item.tool_name === "slice_and_rank_segments" && item.structured_facts?.dimension === "placement_x_dsp" && item.structured_facts?.offsetting_detected
  );
  if (crossRank && Array.isArray(crossRank.structured_facts.rows)) {
    const f = crossRank.structured_facts;
    const rows = f.rows.filter((r) => Math.abs(r.delta_cny || 0) >= 1);
    const factors = [
      { label: "Baseline", val: Number(f.baseline_cny || 0), isTotal: true },
      ...rows.map((r) => ({ label: r.segment.replace("Placement_", "").replace("DSP_", ""), val: Number(r.delta_cny || 0), isTotal: false })),
      { label: "Current", val: Number(f.current_cny || 0), isTotal: true }
    ];
    return {
      title: lang === "zh" ? "Placement × DSP 交叉对冲分解" : "Placement × DSP Cross-Offsetting",
      factors,
      note: crossRank.summary_text || ""
    };
  }

  return null;
}

export function renderLmdiWaterfallChart(el, snapshot, lang, chartFocus) {
  const wf = buildWaterfallData(snapshot, lang, chartFocus);
  if (!el || !wf) {
    const existing = el && typeof window.echarts !== "undefined" ? window.echarts.getInstanceByDom(el) : null;
    if (existing) existing.clear();
    return null;
  }
  const chart = getOrInitChart(el);
  if (!chart) return wf.note;

  let running = 0;
  const placeholders = [];
  const positiveBars = [];
  const negativeBars = [];
  const totalBars = [];

  for (const item of wf.factors) {
    if (item.isTotal) {
      placeholders.push(0);
      positiveBars.push("-");
      negativeBars.push("-");
      totalBars.push(Number(item.val.toFixed(2)));
      running = item.val;
    } else {
      const v = Number(item.val);
      const next = running + v;
      const base = Math.min(running, next);
      placeholders.push(Number(base.toFixed(2)));
      totalBars.push("-");
      if (v >= 0) {
        positiveBars.push(Number(v.toFixed(2)));
        negativeBars.push("-");
      } else {
        positiveBars.push("-");
        negativeBars.push(Number(Math.abs(v).toFixed(2)));
      }
      running = next;
    }
  }

  chart.setOption({
    animationDuration: 320,
    title: {
      text: wf.title,
      left: 4,
      top: 0,
      textStyle: { fontSize: 12.5, fontWeight: 700, color: "#0F172A" }
    },
    grid: { top: 44, right: 16, bottom: 30, left: 56 },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params) => {
        const idx = params[0]?.dataIndex ?? 0;
        const item = wf.factors[idx];
        const sign = !item.isTotal && item.val > 0 ? "+" : "";
        return `<b>${item.label}</b><br/>${sign}¥${Number(item.val).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
      }
    },
    xAxis: {
      type: "category",
      data: wf.factors.map((f) => f.label),
      axisLabel: { color: "#475569", fontSize: 11, fontWeight: 600 },
      axisLine: { lineStyle: { color: "#E2E8F0" } }
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#64748B", fontSize: 11, formatter: (v) => `¥${(v / 1000).toFixed(0)}k` },
      splitLine: { lineStyle: { color: "#F1F5F9" } }
    },
    series: [
      {
        name: "Base",
        type: "bar",
        stack: "wf",
        silent: true,
        itemStyle: { borderColor: "transparent", color: "transparent" },
        emphasis: { itemStyle: { borderColor: "transparent", color: "transparent" } },
        data: placeholders
      },
      {
        name: "Total",
        type: "bar",
        stack: "wf",
        itemStyle: { color: "#1E293B", borderRadius: [4, 4, 0, 0] },
        label: {
          show: true,
          position: "top",
          fontSize: 10.5,
          fontWeight: 700,
          color: "#0F172A",
          formatter: (p) => (p.value === "-" ? "" : `¥${(p.value / 1000).toFixed(1)}k`)
        },
        data: totalBars
      },
      {
        name: "Gain",
        type: "bar",
        stack: "wf",
        itemStyle: { color: "#059669", borderRadius: [4, 4, 0, 0] },
        label: {
          show: true,
          position: "top",
          fontSize: 10.5,
          fontWeight: 700,
          color: "#059669",
          formatter: (p) => (p.value === "-" ? "" : `+¥${Math.abs(p.value) >= 1000 ? (p.value / 1000).toFixed(1) + "k" : Math.round(p.value)}`)
        },
        data: positiveBars
      },
      {
        name: "Loss",
        type: "bar",
        stack: "wf",
        itemStyle: { color: "#DC2626", borderRadius: [4, 4, 0, 0] },
        label: {
          show: true,
          position: "top",
          fontSize: 10.5,
          fontWeight: 700,
          color: "#DC2626",
          formatter: (p) => (p.value === "-" ? "" : `-¥${Math.abs(p.value) >= 1000 ? (p.value / 1000).toFixed(1) + "k" : Math.round(p.value)}`)
        },
        data: negativeBars
      }
    ]
  }, true);

  return wf.note;
}

export function renderOnsetChangeChart(el, snapshot, lang, chartFocus) {
  if (!el || typeof window.echarts === "undefined") return null;
  const evMap = (snapshot && snapshot.evidences) || {};
  const onsetList = Object.values(evMap).filter((ev) => ev && ev.tool_name === "detect_onset_timeseries");

  let onsetEv = null;
  if (chartFocus?.evidence_id && evMap[chartFocus.evidence_id]?.tool_name === "detect_onset_timeseries") {
    onsetEv = evMap[chartFocus.evidence_id];
  } else if (chartFocus?.segment) {
    onsetEv = onsetList.findLast((ev) => ev.segment === chartFocus.segment) || onsetList[onsetList.length - 1];
  } else {
    onsetEv = onsetList[onsetList.length - 1] || null;
  }

  if (!onsetEv || !onsetEv.structured_facts || !Array.isArray(onsetEv.structured_facts.hours)) {
    const existing = window.echarts.getInstanceByDom(el);
    if (existing) existing.clear();
    return lang === "zh"
      ? "当前运行未触发小时级起病检测工具（如数据拦截或正常波动停止）。"
      : "No hourly onset trace recorded for this run (e.g., halted at L1 data gate or normal band).";
  }

  const sf = onsetEv.structured_facts;
  const hours = sf.hours.map((h) => `${String(h).padStart(2, "0")}:00`);
  const hasIpr = Array.isArray(sf.baseline_ipr) && sf.baseline_ipr.some((v) => v !== null) && Array.isArray(sf.current_ipr) && sf.current_ipr.some((v) => v !== null);
  const baseSeries = hasIpr ? sf.baseline_ipr : (sf.baseline_revenue_cny || []);
  const curSeries = hasIpr ? sf.current_ipr : (sf.current_revenue_cny || []);

  const changeList = Object.values(evMap).filter((ev) => ev && ev.tool_name === "search_change_logs");
  const changeEv = changeList.findLast((ev) => ev.segment === onsetEv.segment) || changeList[changeList.length - 1] || null;
  const comparisons = (changeEv && changeEv.structured_facts && changeEv.structured_facts.change_comparisons) || {};

  const events = [];
  if (sf.onset_bucket && String(sf.onset_bucket).length >= 16) {
    const onsetHhmm = String(sf.onset_bucket).slice(11, 16);
    const idx = hours.indexOf(onsetHhmm);
    if (idx !== -1) {
      events.push({
        isOnset: true,
        hourIdx: idx,
        xAxis: onsetHhmm,
        text: `${onsetHhmm} Onset`,
        color: "#1D4ED8",
        bg: "#EEF4FF",
        border: "#93C5FD",
        lineType: "dashed",
        width: 2
      });
    }
  }

  for (const chg of Object.values(comparisons)) {
    const bucket = String(chg.change_hour_bucket || chg.timestamp || "");
    const hhmm = bucket.length >= 16 ? `${bucket.slice(11, 13)}:00` : null;
    const idx = hhmm ? hours.indexOf(hhmm) : -1;
    if (idx === -1) continue;
    const exactTime = chg.timestamp ? String(chg.timestamp).slice(11, 16) : hhmm;
    const rel = chg.temporal_order;
    const color = rel === "BEFORE_ONSET" ? "#047857" : (rel === "AFTER_ONSET" ? "#DC2626" : "#B45309");
    const bg = rel === "BEFORE_ONSET" ? "#ECFDF5" : (rel === "AFTER_ONSET" ? "#FEF2F2" : "#FFFBEB");
    const border = rel === "BEFORE_ONSET" ? "#6EE7B7" : (rel === "AFTER_ONSET" ? "#FCA5A5" : "#FCD34D");
    const suffix = rel === "AFTER_ONSET" ? " · Refuted" : (rel === "BEFORE_ONSET" ? " · Before" : "");
    events.push({
      isOnset: false,
      hourIdx: idx,
      xAxis: hhmm,
      text: `${exactTime} ${chg.change_id}${suffix}`,
      color,
      bg,
      border,
      lineType: "dotted",
      width: 1.8
    });
  }

  // Place horizontal pill badges across non-overlapping vertical tiers above the plot area
  const tierIntervals = [[], [], []];
  const ordered = [
    ...events.filter((e) => !e.isOnset).sort((a, b) => a.hourIdx - b.hourIdx),
    ...events.filter((e) => e.isOnset)
  ];

  const markLineData = [];
  let maxTierUsed = 0;

  for (const ev of ordered) {
    const spanH = Math.max(3.4, ev.text.length * 0.29);
    const tierOrder = ev.isOnset ? [1, 0, 2] : [0, 1, 2];
    const alignOrder = ev.hourIdx <= 4
      ? ["left", "center"]
      : (ev.hourIdx >= 19 ? ["right", "center"] : (ev.hourIdx <= 9 ? ["right", "center", "left"] : ["center", "left", "right"]));

    let chosenTier = ev.isOnset ? 1 : 0;
    let chosenAlign = "center";
    let placed = false;

    for (const tier of tierOrder) {
      for (const align of alignOrder) {
        const leftH = align === "left" ? ev.hourIdx : (align === "right" ? ev.hourIdx - spanH : ev.hourIdx - spanH / 2);
        const rightH = leftH + spanH;
        if (leftH < -0.3 || rightH > 23.6) continue;
        const collides = tierIntervals[tier].some(([s, e]) => !(rightH + 0.7 <= s || leftH - 0.7 >= e));
        if (!collides) {
          chosenTier = tier;
          chosenAlign = align;
          tierIntervals[tier].push([leftH, rightH]);
          placed = true;
          break;
        }
      }
      if (placed) break;
    }

    if (!placed) {
      chosenTier = 2;
      chosenAlign = ev.hourIdx >= 15 ? "right" : "left";
    }
    maxTierUsed = Math.max(maxTierUsed, chosenTier);
    const yShift = -4 - chosenTier * 24;
    const xShift = chosenAlign === "right" ? -4 : (chosenAlign === "left" ? 4 : 0);

    markLineData.push({
      xAxis: ev.xAxis,
      lineStyle: { color: ev.color, type: ev.lineType, width: ev.width },
      label: {
        formatter: ev.text,
        position: "end",
        rotate: 0,
        align: chosenAlign,
        verticalAlign: "bottom",
        offset: [xShift, yShift],
        color: ev.color,
        backgroundColor: ev.bg,
        borderColor: ev.border,
        borderWidth: 1,
        borderRadius: 4,
        padding: [3, 6],
        fontSize: 10.5,
        fontWeight: 700
      }
    });
  }

  const maxVal = Math.max(
    0.01,
    ...baseSeries.filter((v) => v != null).map(Number),
    ...curSeries.filter((v) => v != null).map(Number)
  );

  const chart = getOrInitChart(el);
  if (!chart) return onsetEv.summary_text;

  const topPad = maxTierUsed >= 2 ? 118 : (maxTierUsed >= 1 ? 96 : 74);

  chart.setOption({
    animationDuration: 320,
    title: {
      text: `${onsetEv.segment} · ${hasIpr ? (lang === "zh" ? "24h IPR 起病与变更对照" : "24h Hourly IPR Onset & Changes") : (lang === "zh" ? "24h 收入起病与变更对照" : "24h Hourly Revenue Onset & Changes")}`,
      left: 4,
      top: 0,
      textStyle: { fontSize: 12.5, fontWeight: 700, color: "#0B192C" }
    },
    grid: { top: topPad, right: 18, bottom: 28, left: 52 },
    tooltip: {
      trigger: "axis",
      valueFormatter: (v) => (v == null ? "—" : (hasIpr ? `${(Number(v) * 100).toFixed(2)}%` : `¥${Number(v).toLocaleString("en-US")}`))
    },
    legend: { top: 21, right: 6, textStyle: { fontSize: 11, color: "#475569" } },
    xAxis: {
      type: "category",
      data: hours,
      axisLabel: { color: "#64748B", fontSize: 11, interval: 2 },
      axisLine: { lineStyle: { color: "#E2E8F0" } }
    },
    yAxis: {
      type: "value",
      min: 0,
      max: hasIpr ? Number(Math.min(1.0, Math.max(maxVal * 1.25, 0.7)).toFixed(2)) : undefined,
      axisLabel: {
        color: "#64748B",
        fontSize: 11,
        formatter: (v) => (hasIpr ? `${(v * 100).toFixed(0)}%` : `¥${(v / 1000).toFixed(0)}k`)
      },
      splitLine: { lineStyle: { color: "#F1F5F9" } }
    },
    series: [
      {
        name: hasIpr ? "Baseline IPR" : "Baseline Rev",
        type: "line",
        data: baseSeries,
        symbol: "none",
        lineStyle: { color: "#94A3B8", width: 2, type: "dashed" }
      },
      {
        name: hasIpr ? "Current IPR" : "Current Rev",
        type: "line",
        data: curSeries,
        symbolSize: 5,
        connectNulls: false,
        itemStyle: { color: "#1D4ED8" },
        lineStyle: { color: "#1D4ED8", width: 2.5 },
        markLine: markLineData.length ? { symbol: ["none", "circle"], symbolSize: 6, data: markLineData } : undefined
      }
    ]
  }, true);

  return [onsetEv.summary_text, changeEv?.summary_text].filter(Boolean).join(" ");
}

export function renderEvalChart(el, evalSummary, lang) {
  if (!el || !evalSummary || evalSummary.status === "pending" || !Array.isArray(evalSummary.systems)) return;
  const chart = getOrInitChart(el);
  if (!chart) return;

  // Plot only measured automated execution latency (mean & P95 sec).
  // Pending manual rows have execution_latency == null and must stay null (never coerced to 0).
  const automated = evalSummary.systems.filter((s) => s.execution_latency && typeof s.execution_latency.mean_sec === "number");
  if (!automated.length) return;

  chart.setOption({
    animationDuration: 320,
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (v) => (v == null ? "Pending" : `${Number(v).toFixed(3)}s`)
    },
    legend: { top: 4, textStyle: { fontSize: 12, color: "#334155" } },
    grid: { top: 40, right: 20, bottom: 32, left: 54 },
    xAxis: {
      type: "category",
      data: automated.map((s) => s.label || s.system),
      axisLabel: { color: "#334155", fontWeight: 600 }
    },
    yAxis: {
      type: "value",
      name: lang === "zh" ? "耗时 (秒)" : "Latency (sec)",
      nameTextStyle: { color: "#64748B", fontSize: 11 },
      axisLabel: { color: "#64748B", formatter: "{value}s" }
    },
    series: [
      {
        name: lang === "zh" ? "平均执行耗时 Mean (s)" : "Mean Execution Latency (s)",
        type: "bar",
        barMaxWidth: 44,
        data: automated.map((s) => s.execution_latency.mean_sec),
        itemStyle: { color: "#1D4ED8", borderRadius: [4, 4, 0, 0] },
        label: { show: true, position: "top", formatter: (p) => `${Number(p.value).toFixed(3)}s`, fontSize: 11, color: "#1e293b" }
      },
      {
        name: lang === "zh" ? "P95 执行耗时 (s)" : "P95 Execution Latency (s)",
        type: "bar",
        barMaxWidth: 44,
        data: automated.map((s) => s.execution_latency.p95_sec ?? null),
        itemStyle: { color: "#047857", borderRadius: [4, 4, 0, 0] },
        label: { show: true, position: "top", formatter: (p) => (p.value == null ? "" : `${Number(p.value).toFixed(3)}s`), fontSize: 11, color: "#065f46" }
      }
    ]
  }, true);
}
