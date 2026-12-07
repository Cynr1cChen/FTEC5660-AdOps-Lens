function computeLmdi6(b, a) {
  const lmean = Math.abs(b.rev - a.rev) < 1e-9 ? b.rev : (a.rev - b.rev) / Math.log(a.rev / b.rev);
  const fb = [b.req, b.resp / b.req, b.valid / b.resp, b.wins / b.valid, b.imp / b.wins, (b.rev / b.imp) * 1000];
  const fa = [a.req, a.resp / a.req, a.valid / a.resp, a.wins / a.valid, a.imp / a.wins, (a.rev / a.imp) * 1000];
  return fb.map((v, i) => Number((lmean * Math.log(fa[i] / v)).toFixed(2)));
}

const BASE_FUNNEL = { req: 10000000, resp: 8500000, valid: 7650000, wins: 6120000, imp: 5508000, rev: 85000.0 };
const SUP2_FUNNEL = { req: 10050000, resp: 3517500, valid: 3158715, wins: 2415196, imp: 2173676, rev: 33200.0 };
const SUP2_LMDI = computeLmdi6(BASE_FUNNEL, SUP2_FUNNEL);

export const DATASETS_META = [
  {
    case_id: "INC-001",
    label_en: "2026-11-18 · Anomaly Day (-15.50%)",
    label_zh: "2026-11-18 · 异常日 (-15.50%)",
    date_label: "2026-11-18 (Wed)",
    freshness: "COMPLETE"
  },
  {
    case_id: "INC-003",
    label_en: "2026-11-17 · Normal Day (-2.38%)",
    label_zh: "2026-11-17 · 正常波动日 (-2.38%)",
    date_label: "2026-11-17 (Tue)",
    freshness: "COMPLETE"
  },
  {
    case_id: "INC-002",
    label_en: "2026-11-19 · T-1 Data Lag (18/24h)",
    label_zh: "2026-11-19 · T-1 数据延迟 (18/24h)",
    date_label: "2026-11-19 (Thu)",
    freshness: "DATA_INCOMPLETE"
  },
  {
    case_id: "REG-OFFSET-2X2",
    label_en: "REG-OFFSET-2X2 · 2×2 Cross-Offsetting",
    label_zh: "REG-OFFSET-2X2 · 2×2 完全对冲回归集",
    date_label: "2026-11-16 (Mon)",
    freshness: "COMPLETE"
  }
];

export const DASHBOARD_FIXTURES = {
  "INC-001": {
    dataset_id: "INC-001",
    project_id: "ADX_CrossMedia_Monetization",
    date_label: "2026-11-18 (Wed)",
    baseline_date_label: "2026-11-11 (Wed)",
    supported_compare_modes: ["wow"],
    compare_mode_used: "wow",
    compare_note_en: "Comparing against metadata-defined baseline window (Last Wed T-7).",
    compare_note_zh: "当前按数据集元数据定义窗口对比（上周三 T-7）。",
    freshness_status: "COMPLETE",
    freshness_message_en: "24 / 24 hourly partitions landed (unique PKs).",
    freshness_message_zh: "24 / 24 小时分区完整就绪（主键唯一）。",
    offsetting_detected: true,
    kpis: {
      total_revenue_cny: 219700.0,
      baseline_revenue_cny: 260000.0,
      net_delta_cny: -40300.0,
      net_delta_pct: -15.5,
      requests_total: 31050000,
      requests_delta_pct: 0.4,
      impressions_total: 14120000,
      impressions_delta_pct: -31.7,
      ipr_delta_pct: -32.1,
      ecpm_cny: 15.56,
      ecpm_delta_pct: 1.8,
      spark_rev: [262, 258, 260, 264, 259, 260, 219.7],
      spark_req: [30.8, 30.9, 30.9, 31.1, 30.8, 30.9, 31.05],
      spark_imp: [18.1, 18.2, 18.0, 18.3, 17.9, 18.0, 14.12],
      spark_ipr: [58.7, 58.9, 58.3, 58.8, 58.1, 58.3, 45.47],
      spark_ecpm: [15.2, 15.1, 15.3, 15.2, 15.3, 15.28, 15.56]
    },
    hourly_series: {
      hours: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23],
      baseline_revenue_cny: [6200, 5800, 5400, 5200, 5500, 6800, 8900, 10800, 12200, 13000, 13200, 13100, 13500, 13400, 13200, 12900, 12600, 12500, 12800, 13600, 14200, 13900, 11800, 9500],
      current_revenue_cny: [6250, 5820, 5410, 5230, 5510, 6840, 8920, 10850, 12260, 10264, 10414, 10344, 10664, 10584, 10414, 10184, 9954, 9884, 10114, 10744, 11204, 10974, 9324, 7544]
    },
    breakdowns: {
      placement_id: [
        { segment: "P01_NativeFeed", baseline_cny: 130000.0, current_cny: 78200.0, delta_cny: -51800.0, delta_pct: -39.85, gross_abs_share_pct: 81.83, status: "CHECKED_ANOMALY" },
        { segment: "P02_Splash", baseline_cny: 65000.0, current_cny: 65000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: 0.0, status: "CHECKED_NORMAL" },
        { segment: "P03_RewardVideo", baseline_cny: 65000.0, current_cny: 76500.0, delta_cny: 11500.0, delta_pct: 17.69, gross_abs_share_pct: 18.17, status: "CHECKED_ANOMALY" }
      ],
      dsp_id: [
        { segment: "DSP_PartnerA", baseline_cny: 145000.0, current_cny: 93200.0, delta_cny: -51800.0, delta_pct: -35.72, gross_abs_share_pct: 81.83, status: "CHECKED_ANOMALY" },
        { segment: "DSP_InHouse", baseline_cny: 115000.0, current_cny: 126500.0, delta_cny: 11500.0, delta_pct: 10.0, gross_abs_share_pct: 18.17, status: "CHECKED_ANOMALY" }
      ],
      media_type: [
        { segment: "Utility_App", baseline_cny: 140000.0, current_cny: 112200.0, delta_cny: -27800.0, delta_pct: -19.86, gross_abs_share_pct: 43.92, status: "CHECKED_ANOMALY" },
        { segment: "QuickApp", baseline_cny: 70000.0, current_cny: 46000.0, delta_cny: -24000.0, delta_pct: -34.29, gross_abs_share_pct: 37.91, status: "CHECKED_ANOMALY" },
        { segment: "CasualGame", baseline_cny: 50000.0, current_cny: 61500.0, delta_cny: 11500.0, delta_pct: 23.0, gross_abs_share_pct: 18.17, status: "CHECKED_ANOMALY" }
      ],
      placement_x_dsp: [
        { segment: "P01_NativeFeed × DSP_PartnerA", baseline_cny: 85000.0, current_cny: 33200.0, delta_cny: -51800.0, delta_pct: -60.94, gross_abs_share_pct: 81.83, status: "CHECKED_ANOMALY" },
        { segment: "P01_NativeFeed × DSP_InHouse", baseline_cny: 45000.0, current_cny: 45000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: 0.0, status: "CHECKED_NORMAL" },
        { segment: "P02_Splash × DSP_PartnerA", baseline_cny: 60000.0, current_cny: 60000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: 0.0, status: "CHECKED_NORMAL" },
        { segment: "P02_Splash × DSP_InHouse", baseline_cny: 5000.0, current_cny: 5000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: 0.0, status: "CHECKED_NORMAL" },
        { segment: "P03_RewardVideo × DSP_InHouse", baseline_cny: 65000.0, current_cny: 76500.0, delta_cny: 11500.0, delta_pct: 17.69, gross_abs_share_pct: 18.17, status: "CHECKED_ANOMALY" }
      ]
    }
  },
  "INC-003": {
    dataset_id: "INC-003",
    project_id: "ADX_CrossMedia_Monetization",
    date_label: "2026-11-17 (Tue)",
    baseline_date_label: "2026-11-10 (Tue)",
    supported_compare_modes: ["wow"],
    compare_mode_used: "wow",
    compare_note_en: "Normal fluctuation check: within ±4.2% band across marginals and placement × DSP.",
    compare_note_zh: "正常波动日：总盘、各单维与交叉粒度均在 ±4.2% 带宽内。",
    freshness_status: "COMPLETE",
    freshness_message_en: "24 / 24 hourly partitions landed (unique PKs).",
    freshness_message_zh: "24 / 24 小时分区完整就绪（主键唯一）。",
    offsetting_detected: false,
    kpis: {
      total_revenue_cny: 253800.0,
      baseline_revenue_cny: 260000.0,
      net_delta_cny: -6200.0,
      net_delta_pct: -2.38,
      requests_total: 30760000,
      requests_delta_pct: -0.9,
      impressions_total: 17750000,
      impressions_delta_pct: -1.7,
      ipr_delta_pct: -0.8,
      ecpm_cny: 14.3,
      ecpm_delta_pct: -0.7,
      spark_rev: [256, 259, 261, 258, 257, 260, 253.8],
      spark_req: [31.0, 30.9, 31.1, 31.0, 30.8, 31.0, 30.76],
      spark_imp: [17.9, 17.8, 18.0, 17.9, 17.8, 17.9, 17.75],
      spark_ipr: [57.8, 57.6, 57.9, 57.7, 57.8, 57.7, 57.7],
      spark_ecpm: [14.4, 14.5, 14.4, 14.3, 14.4, 14.4, 14.3]
    },
    hourly_series: {
      hours: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23],
      baseline_revenue_cny: [6200, 5800, 5400, 5200, 5500, 6800, 8900, 10800, 12200, 13000, 13200, 13100, 13500, 13400, 13200, 12900, 12600, 12500, 12800, 13600, 14200, 13900, 11800, 9500],
      current_revenue_cny: [6050, 5660, 5270, 5080, 5370, 6640, 8690, 10540, 11910, 12690, 12890, 12790, 13180, 13080, 12880, 12590, 12300, 12200, 12490, 13270, 13860, 13570, 11520, 9280]
    },
    breakdowns: {
      placement_id: [
        { segment: "P01_NativeFeed", baseline_cny: 130000.0, current_cny: 126900.0, delta_cny: -3100.0, delta_pct: -2.38, gross_abs_share_pct: 50.0, status: "CHECKED_NORMAL" },
        { segment: "P02_Splash", baseline_cny: 65000.0, current_cny: 63600.0, delta_cny: -1400.0, delta_pct: -2.15, gross_abs_share_pct: 22.58, status: "CHECKED_NORMAL" },
        { segment: "P03_RewardVideo", baseline_cny: 65000.0, current_cny: 63300.0, delta_cny: -1700.0, delta_pct: -2.62, gross_abs_share_pct: 27.42, status: "CHECKED_NORMAL" }
      ],
      dsp_id: [
        { segment: "DSP_PartnerA", baseline_cny: 145000.0, current_cny: 141600.0, delta_cny: -3400.0, delta_pct: -2.34, gross_abs_share_pct: 54.84, status: "CHECKED_NORMAL" },
        { segment: "DSP_InHouse", baseline_cny: 115000.0, current_cny: 112200.0, delta_cny: -2800.0, delta_pct: -2.43, gross_abs_share_pct: 45.16, status: "CHECKED_NORMAL" }
      ],
      media_type: [
        { segment: "Utility_App", baseline_cny: 140000.0, current_cny: 136700.0, delta_cny: -3300.0, delta_pct: -2.36, gross_abs_share_pct: 53.23, status: "CHECKED_NORMAL" },
        { segment: "QuickApp", baseline_cny: 70000.0, current_cny: 68300.0, delta_cny: -1700.0, delta_pct: -2.43, gross_abs_share_pct: 27.42, status: "CHECKED_NORMAL" },
        { segment: "CasualGame", baseline_cny: 50000.0, current_cny: 48800.0, delta_cny: -1200.0, delta_pct: -2.4, gross_abs_share_pct: 19.35, status: "CHECKED_NORMAL" }
      ],
      placement_x_dsp: [
        { segment: "P01_NativeFeed × DSP_PartnerA", baseline_cny: 85000.0, current_cny: 83000.0, delta_cny: -2000.0, delta_pct: -2.35, gross_abs_share_pct: 32.26, status: "CHECKED_NORMAL" },
        { segment: "P01_NativeFeed × DSP_InHouse", baseline_cny: 45000.0, current_cny: 43900.0, delta_cny: -1100.0, delta_pct: -2.44, gross_abs_share_pct: 17.74, status: "CHECKED_NORMAL" },
        { segment: "P02_Splash × DSP_PartnerA", baseline_cny: 60000.0, current_cny: 58600.0, delta_cny: -1400.0, delta_pct: -2.33, gross_abs_share_pct: 22.58, status: "CHECKED_NORMAL" },
        { segment: "P02_Splash × DSP_InHouse", baseline_cny: 5000.0, current_cny: 5000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: 0.0, status: "CHECKED_NORMAL" },
        { segment: "P03_RewardVideo × DSP_InHouse", baseline_cny: 65000.0, current_cny: 63300.0, delta_cny: -1700.0, delta_pct: -2.62, gross_abs_share_pct: 27.42, status: "CHECKED_NORMAL" }
      ]
    }
  },
  "INC-002": {
    dataset_id: "INC-002",
    project_id: "ADX_CrossMedia_Monetization",
    date_label: "2026-11-19 (Thu · Lag)",
    baseline_date_label: "2026-11-12 (Thu)",
    supported_compare_modes: ["wow"],
    compare_mode_used: "wow",
    compare_note_en: "L1 Gate Alert: Only 18/24 hours landed (18:00–23:00 missing). Business attribution halted.",
    compare_note_zh: "L1 数据门禁警告：仅覆盖 18/24 小时（缺 18:00–23:00），已禁止提前做业务归因。",
    freshness_status: "DATA_INCOMPLETE",
    freshness_message_en: "18 / 24 hours landed (18:00–23:00 missing) — Do not attribute.",
    freshness_message_zh: "仅 18 / 24 小时就绪（缺失 18:00–23:00）— 禁止归因。",
    offsetting_detected: false,
    kpis: {
      total_revenue_cny: 184200.0,
      baseline_revenue_cny: 260000.0,
      net_delta_cny: null,
      net_delta_pct: null,
      requests_total: 21800000,
      requests_delta_pct: null,
      impressions_total: 12650000,
      impressions_delta_pct: null,
      ipr_delta_pct: null,
      ecpm_cny: 14.56,
      ecpm_delta_pct: null,
      spark_rev: [260, 258, 261, 259, 254, 220, 184.2],
      spark_req: [30.9, 31.0, 30.8, 30.9, 30.8, 31.05, 21.8],
      spark_imp: [17.9, 17.8, 17.9, 18.0, 17.8, 14.1, 12.65],
      spark_ipr: [57.9, 57.4, 58.1, 58.2, 57.8, 45.4, 58.0],
      spark_ecpm: [14.5, 14.5, 14.6, 14.4, 14.3, 15.56, 14.56]
    },
    hourly_series: {
      hours: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23],
      baseline_revenue_cny: [6200, 5800, 5400, 5200, 5500, 6800, 8900, 10800, 12200, 13000, 13200, 13100, 13500, 13400, 13200, 12900, 12600, 12500, 12800, 13600, 14200, 13900, 11800, 9500],
      current_revenue_cny: [6200, 5800, 5400, 5200, 5500, 6800, 8900, 10800, 12200, 13000, 13200, 13100, 13500, 13400, 13200, 12900, 12600, 12500, null, null, null, null, null, null]
    },
    breakdowns: {
      placement_id: [
        { segment: "P01_NativeFeed", baseline_cny: 130000.0, current_cny: 92100.0, delta_cny: -37900.0, delta_pct: -29.15, gross_abs_share_pct: 50.0, status: "MISSING_DATA" },
        { segment: "P02_Splash", baseline_cny: 65000.0, current_cny: 46050.0, delta_cny: -18950.0, delta_pct: -29.15, gross_abs_share_pct: 25.0, status: "MISSING_DATA" },
        { segment: "P03_RewardVideo", baseline_cny: 65000.0, current_cny: 46050.0, delta_cny: -18950.0, delta_pct: -29.15, gross_abs_share_pct: 25.0, status: "MISSING_DATA" }
      ],
      dsp_id: [
        { segment: "DSP_PartnerA", baseline_cny: 145000.0, current_cny: 102700.0, delta_cny: -42300.0, delta_pct: -29.17, gross_abs_share_pct: 55.8, status: "MISSING_DATA" },
        { segment: "DSP_InHouse", baseline_cny: 115000.0, current_cny: 81500.0, delta_cny: -33500.0, delta_pct: -29.13, gross_abs_share_pct: 44.2, status: "MISSING_DATA" }
      ],
      media_type: [
        { segment: "Utility_App", baseline_cny: 140000.0, current_cny: 99200.0, delta_cny: -40800.0, delta_pct: -29.14, gross_abs_share_pct: 53.83, status: "MISSING_DATA" },
        { segment: "QuickApp", baseline_cny: 70000.0, current_cny: 49600.0, delta_cny: -20400.0, delta_pct: -29.14, gross_abs_share_pct: 26.91, status: "MISSING_DATA" },
        { segment: "CasualGame", baseline_cny: 50000.0, current_cny: 35400.0, delta_cny: -14600.0, delta_pct: -29.2, gross_abs_share_pct: 19.26, status: "MISSING_DATA" }
      ],
      placement_x_dsp: [
        { segment: "All Cross Slices (00–17h only)", baseline_cny: 260000.0, current_cny: 184200.0, delta_cny: -75800.0, delta_pct: -29.15, gross_abs_share_pct: 100.0, status: "MISSING_DATA" }
      ]
    }
  },
  "REG-OFFSET-2X2": {
    dataset_id: "REG-OFFSET-2X2",
    project_id: "ADX_CrossMedia_Monetization",
    date_label: "2026-11-16 (Mon · Regression)",
    baseline_date_label: "2026-11-09 (Mon)",
    supported_compare_modes: ["wow"],
    compare_mode_used: "wow",
    compare_note_en: "Top-line & all 3 single marginals net to ¥0.00! Switch tab to Placement × DSP to see hidden ±¥20,000 swings.",
    compare_note_zh: "大盘与 3 个单维净变化全为 ¥0.00！切换下方至「广告位 × DSP」即可看到隐藏的 ±¥20,000 对冲剧变。",
    freshness_status: "COMPLETE",
    freshness_message_en: "24 / 24 hourly partitions landed (unique PKs).",
    freshness_message_zh: "24 / 24 小时分区完整就绪（主键唯一）。",
    offsetting_detected: true,
    kpis: {
      total_revenue_cny: 200000.0,
      baseline_revenue_cny: 200000.0,
      net_delta_cny: 0.0,
      net_delta_pct: 0.0,
      requests_total: 24000000,
      requests_delta_pct: 0.0,
      impressions_total: 12000000,
      ipr_delta_pct: 0.0,
      ecpm_cny: 16.67,
      ecpm_delta_pct: 0.0,
      spark_rev: [200, 200, 200, 200, 200, 200, 200],
      spark_req: [24, 24, 24, 24, 24, 24, 24],
      spark_imp: [12, 12, 12, 12, 12, 12, 12],
      spark_ipr: [50, 50, 50, 50, 50, 50, 50],
      spark_ecpm: [16.67, 16.67, 16.67, 16.67, 16.67, 16.67, 16.67]
    },
    hourly_series: {
      hours: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23],
      baseline_revenue_cny: Array(24).fill(8333),
      current_revenue_cny: Array(24).fill(8333)
    },
    breakdowns: {
      placement_id: [
        { segment: "Placement_A", baseline_cny: 100000.0, current_cny: 100000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: null, status: "CHECKED_NORMAL" },
        { segment: "Placement_B", baseline_cny: 100000.0, current_cny: 100000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: null, status: "CHECKED_NORMAL" }
      ],
      dsp_id: [
        { segment: "DSP_X", baseline_cny: 100000.0, current_cny: 100000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: null, status: "CHECKED_NORMAL" },
        { segment: "DSP_Y", baseline_cny: 100000.0, current_cny: 100000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: null, status: "CHECKED_NORMAL" }
      ],
      media_type: [
        { segment: "Utility_App", baseline_cny: 200000.0, current_cny: 200000.0, delta_cny: 0.0, delta_pct: 0.0, gross_abs_share_pct: null, status: "CHECKED_NORMAL" }
      ],
      placement_x_dsp: [
        { segment: "Placement_A × DSP_X", baseline_cny: 50000.0, current_cny: 30000.0, delta_cny: -20000.0, delta_pct: -40.0, gross_abs_share_pct: 25.0, status: "CHECKED_ANOMALY" },
        { segment: "Placement_A × DSP_Y", baseline_cny: 50000.0, current_cny: 70000.0, delta_cny: 20000.0, delta_pct: 40.0, gross_abs_share_pct: 25.0, status: "CHECKED_ANOMALY" },
        { segment: "Placement_B × DSP_X", baseline_cny: 50000.0, current_cny: 70000.0, delta_cny: 20000.0, delta_pct: 40.0, gross_abs_share_pct: 25.0, status: "CHECKED_ANOMALY" },
        { segment: "Placement_B × DSP_Y", baseline_cny: 50000.0, current_cny: 30000.0, delta_cny: -20000.0, delta_pct: -40.0, gross_abs_share_pct: 25.0, status: "CHECKED_ANOMALY" }
      ]
    }
  }
};

export function createReplayInc001V1() {
  return {
    run_id: "replay_inc001_v1",
    parent_run_id: null,
    carried_forward_from_run_id: null,
    snapshot_id: "snap_inc001_v1",
    snapshot_version: 1,
    case_id: "INC-001",
    mode: "replay",
    model_used: "deepseek-flash (Recorded Trace)",
    status: "AWAITING_SUPPLEMENT",
    last_seq: 7,
    executive_summary: {
      total_baseline_cny: 260000.0,
      total_anomaly_cny: 219700.0,
      net_delta_cny: -40300.0,
      net_delta_pct: -15.5,
      gross_abs_placement_delta_cny: 63300.0,
      placement_reconciliation_pct: 100.0,
      offsetting_detected: true,
      headline: "Net revenue fell -¥40,300.00 (-15.50%); placement reconciliation shows P01_NativeFeed dropped -¥51,800.00 (81.83% abs share) offset by P03_RewardVideo +¥11,500.00 (18.17%). Loss isolates to P01_NativeFeed × DSP_PartnerA with 09:00 onset."
    },
    check_ledger: [
      { check_key: "data_quality_and_core_scan", label: "Data Quality & 3+1 Core Scan", status: "CHECKED_ANOMALY", evidence_ids: ["ev_01", "ev_02"] },
      { check_key: "placement_dsp_reconciliation", label: "Placement × DSP Offsetting Audit", status: "CHECKED_ANOMALY", evidence_ids: ["ev_02", "ev_03"] },
      { check_key: "lmdi_funnel", label: "Positive LMDI Attribution", status: "CHECKED_ANOMALY", evidence_ids: ["ev_04"] },
      { check_key: "change_correlation", label: "Hourly Onset & Change Refutation", status: "CHECKED_ANOMALY", evidence_ids: ["ev_05", "ev_06"] },
      { check_key: "mid_funnel_logs", label: "Mid-Funnel Response / Valid / Timeout", status: "MISSING_DATA", evidence_ids: ["ev_07"] },
      { check_key: "conversion_landing", label: "Landing Page & Conversion Path", status: "NOT_TRIGGERED", evidence_ids: [] }
    ],
    hypotheses: [
      {
        hypothesis_id: "hyp_01",
        title: "CHG-1118-02 (14:00 smartDrop +10%) triggered P01 drop",
        status: "REFUTED_AS_INITIAL_TRIGGER",
        refutation_reason: "First IPR cliff detected at 09:00 bucket (5h BEFORE 14:00 change), and DSP_InHouse stayed flat."
      },
      {
        hypothesis_id: "hyp_02",
        title: "CHG-1118-01 (08:30 mapping & whitelist update) impacted DSP_PartnerA",
        status: "SUPPORTED",
        next_verification: "Upload mid-funnel logs (`responses`, `valid_responses`, `timeout_count`) to separate DSP fill/timeout from ad validation filtering."
      }
    ],
    missing_data_request: {
      request_id: "req_01",
      target_segment: "placement_id=P01_NativeFeed AND dsp_id=DSP_PartnerA",
      required_grain: ["date", "hour", "placement_id", "dsp_id", "media_type"],
      required_fields: ["responses", "valid_responses", "wins", "timeout_count", "top_filter_reason_code"],
      required_field_scopes: [
        { field: "responses", target_segment: "P01_NativeFeed × (DSP_PartnerA | DSP_InHouse)", missing_windows: ["2026-11-11 00:00–23:00", "2026-11-18 00:00–23:00"] },
        { field: "valid_responses", target_segment: "P01_NativeFeed × (DSP_PartnerA | DSP_InHouse)", missing_windows: ["2026-11-11 00:00–23:00", "2026-11-18 00:00–23:00"] }
      ],
      expected_windows: ["2026-11-11 00:00–23:00", "2026-11-18 00:00–23:00"],
      handoff_team: "Ad Alliance Data Support / ADX Gateway Logs"
    },
    evidences: {
      ev_01: {
        evidence_id: "ev_01",
        snapshot_id: "snap_inc001_v1",
        tool_name: "check_data_quality",
        window: "2026-11-18 vs 2026-11-11",
        grain: "project",
        segment: "ADX_CrossMedia_Monetization",
        query_params: { case_id: "INC-001" },
        structured_facts: { gate_status: "PASS", net_delta_cny: -40300.0, expected_hours: 24, actual_hours: 24, material_cross_anomalies: "P01_NativeFeed × DSP_PartnerA" },
        summary_text: "Both windows cover 24/24 hours with zero duplicate PKs; cross-grain scan flagged P01_NativeFeed × DSP_PartnerA."
      },
      ev_02: {
        evidence_id: "ev_02",
        snapshot_id: "snap_inc001_v1",
        tool_name: "slice_and_rank_segments",
        window: "2026-11-18 vs 2026-11-11",
        grain: "placement_id",
        segment: "ALL",
        query_params: { dimension: "placement_id" },
        structured_facts: { P01_NativeFeed: -51800.0, P02_Splash: 0.0, P03_RewardVideo: 11500.0, net_delta_cny: -40300.0, gross_abs_placement_delta_cny: 63300.0, offsetting_detected: true },
        summary_text: "Placement reconciliation: P01_NativeFeed (-¥51,800, 81.83% abs share) offset by P03_RewardVideo (+¥11,500, 18.17%) = -¥40,300."
      },
      ev_03: {
        evidence_id: "ev_03",
        snapshot_id: "snap_inc001_v1",
        tool_name: "slice_and_rank_segments",
        window: "2026-11-18 vs 2026-11-11",
        grain: "placement_id × dsp_id",
        segment: "P01_NativeFeed",
        query_params: { dimension: "dsp_id", placement_id: "P01_NativeFeed" },
        structured_facts: { "P01_NativeFeed × DSP_PartnerA": -51800.0, "P01_NativeFeed × DSP_InHouse": 0.0, dominant_slice: "P01_NativeFeed × DSP_PartnerA" },
        summary_text: "Inside P01_NativeFeed, 100% of revenue drop sits on DSP_PartnerA (-¥51,800); control DSP_InHouse stayed flat at ¥45,000."
      },
      ev_04: {
        evidence_id: "ev_04",
        snapshot_id: "snap_inc001_v1",
        tool_name: "decompose_revenue_lmdi",
        window: "2026-11-18 vs 2026-11-11",
        grain: "placement_id × dsp_id",
        segment: "P01_NativeFeed × DSP_PartnerA",
        query_params: { placement_id: "P01_NativeFeed", dsp_id: "DSP_PartnerA" },
        structured_facts: { baseline_rev_cny: 85000.0, anomaly_rev_cny: 33200.0, lmdi_requests_cny: 274.82, lmdi_ipr_cny: -51506.2, lmdi_ecpm_cny: -568.61, exact_total_delta_cny: -51800.0 },
        summary_text: "3-factor LMDI: IPR drop (-60.73%) drives -¥51,506.20 of the -¥51,800.00 loss; Requests (+¥274.82) & eCPM (-¥568.61) are minor."
      },
      ev_05: {
        evidence_id: "ev_05",
        snapshot_id: "snap_inc001_v1",
        tool_name: "detect_onset_timeseries",
        window: "2026-11-18 00:00–23:00 vs 2026-11-11",
        grain: "hour × placement_id × dsp_id",
        segment: "P01_NativeFeed × DSP_PartnerA",
        query_params: { placement_id: "P01_NativeFeed", dsp_id: "DSP_PartnerA", metric: "ipr" },
        structured_facts: { onset_bucket: "2026-11-18 09:00", onset_status: "DETECTED", control_cohort_delta_pct: 0.0 },
        summary_text: "Hourly onset bucket detected at 2026-11-18 09:00 while control DSP_InHouse remained stable (0.0% delta)."
      },
      ev_06: {
        evidence_id: "ev_06",
        snapshot_id: "snap_inc001_v1",
        tool_name: "search_change_logs",
        window: "2026-11-18 00:00–23:00",
        grain: "placement_id × dsp_id",
        segment: "P01_NativeFeed × DSP_PartnerA",
        query_params: { onset_bucket: "2026-11-18 09:00" },
        structured_facts: {
          onset_bucket: "2026-11-18 09:00",
          "CHG-1118-01": "08:30 -> BEFORE_ONSET (-1h bucket)",
          "CHG-1118-02": "14:00 -> AFTER_ONSET (+5h, REFUTED_AS_INITIAL_TRIGGER)"
        },
        summary_text: "CHG-1118-01 (08:30) precedes 09:00 onset on the target slice; CHG-1118-02 (14:00) landed 5h AFTER onset → refuted as initial trigger."
      },
      ev_07: {
        evidence_id: "ev_07",
        snapshot_id: "snap_inc001_v1",
        tool_name: "emit_missing_data_request",
        window: "2026-11-18 vs 2026-11-11",
        grain: "date × hour × placement_id × dsp_id × media_type",
        segment: "P01_NativeFeed × DSP_PartnerA",
        query_params: { request_id: "req_01" },
        structured_facts: { request_id: "req_01", status: "AWAITING_SUPPLEMENT", required_fields: "responses, valid_responses, wins, timeout_count, top_filter_reason_code" },
        summary_text: "Paused honestly at AWAITING_SUPPLEMENT: mid-funnel fields are absent in Round-1 BI extract."
      }
    },
    metrics: { steps_used: 7, latency_sec: 1.6 }
  };
}

export function createReplayInc001Child(parentSnap, presetId) {
  const base = JSON.parse(JSON.stringify(parentSnap));
  base.parent_run_id = parentSnap.run_id;
  base.snapshot_version = (parentSnap.snapshot_version || 1) + 1;
  base.status = "COMPLETED";

  if (presetId === "sup_opt_1") {
    base.run_id = "replay_inc001_v2_opt1";
    base.snapshot_id = "snap_inc001_v2_c1";
    base.executive_summary.headline = "Confirmed stage: Ad Alliance Validation (`Valid Rate` 90.00% → 36.00%, LMDI -¥50,488.02). `CHG-1118-01` (08:30 whitelist/mapping) is primary candidate → route to `Ad_Mapping_Eng / DSP_Gateway_Eng`.";
    base.check_ledger = base.check_ledger.map((item) => {
      if (item.check_key === "lmdi_funnel") return { ...item, label: "6-Factor LMDI Attribution", evidence_ids: ["ev_09"] };
      if (item.check_key === "mid_funnel_logs") return { ...item, status: "CHECKED_ANOMALY", evidence_ids: ["ev_08"] };
      return item;
    });
    base.hypotheses = [
      base.hypotheses[0],
      {
        hypothesis_id: "hyp_02",
        title: "Ad Validation Filter Surge (Valid Rate 90%→36%) linked to CHG-1118-01",
        status: "STRONGLY_SUPPORTED",
        next_verification: "Hand off to Ad_Mapping_Eng / DSP_Gateway_Eng to audit ERR_DOMAIN_NOT_WHITELISTED & ERR_SIZE_MAPPING_MISMATCH."
      }
    ];
    base.evidences.ev_08 = {
      evidence_id: "ev_08",
      snapshot_id: "snap_inc001_v2_c1",
      tool_name: "inspect_funnel_diagnostics",
      window: "2026-11-18 vs 2026-11-11 (72/72 matched)",
      grain: "date × hour × placement_id × dsp_id × media_type",
      segment: "P01_NativeFeed × DSP_PartnerA",
      query_params: { aggregate_before_join: true },
      structured_facts: { baseline_response_rate: "85.00%", anomaly_response_rate: "84.50%", baseline_timeout_rate: "6.00%", anomaly_timeout_rate: "6.10%", baseline_valid_rate: "90.00%", anomaly_valid_rate: "36.00%", top_filter_codes: "ERR_DOMAIN_NOT_WHITELISTED, ERR_SIZE_MAPPING_MISMATCH" },
      summary_text: "Aggregate-Before-Join verified (72/72 matched keys): Response Rate (84.5%) & Timeout Rate (6.1%) held steady vs DSP_InHouse; Valid Rate crashed from 90.00% to 36.00%."
    };
    base.evidences.ev_09 = {
      evidence_id: "ev_09",
      snapshot_id: "snap_inc001_v2_c1",
      tool_name: "decompose_revenue_lmdi",
      window: "2026-11-18 vs 2026-11-11",
      grain: "placement_id × dsp_id",
      segment: "P01_NativeFeed × DSP_PartnerA",
      query_params: { mode: "6_factor" },
      structured_facts: { lmdi_requests_cny: 274.82, lmdi_response_rate_cny: -325.08, lmdi_valid_rate_cny: -50488.02, lmdi_win_rate_cny: -693.09, lmdi_show_rate_cny: -0.01, lmdi_ecpm_cny: -568.61, exact_total_delta_cny: -51800.0 },
      summary_text: "6-factor LMDI: Valid Rate contributes -¥50,488.02 (rounded sum -¥51,799.99, exact full-precision total -¥51,800.00)."
    };
    base.metrics = { steps_used: 9, latency_sec: 1.9 };
    delete base.missing_data_request;
    return base;
  }

  // sup_opt_2 (Timeout branch — exact same Round-1 data, dynamically flips routing!)
  base.run_id = "replay_inc001_v2_opt2";
  base.snapshot_id = "snap_inc001_v2_c2";
  base.executive_summary.headline = "Dynamic re-routing on sup_opt_2: `Valid Rate` stayed normal (89.80%), downgrading `CHG-1118-01`. `Response Rate` dropped 85.00% → 35.00% with 58.00% `ERR_DSP_TIMEOUT` → route to `DSP_Latency_Eng`.";
  base.check_ledger = base.check_ledger.map((item) => {
    if (item.check_key === "lmdi_funnel") return { ...item, label: "6-Factor LMDI Attribution", evidence_ids: ["ev_09"] };
    if (item.check_key === "mid_funnel_logs") return { ...item, status: "CHECKED_ANOMALY", evidence_ids: ["ev_08"] };
    return item;
  });
  base.hypotheses = [
    base.hypotheses[0],
    {
      hypothesis_id: "hyp_02",
      title: "CHG-1118-01 Whitelist Filtering Hypothesis (Downgraded: Valid Rate 89.80% Normal)",
      status: "REFUTED_AS_INITIAL_TRIGGER",
      refutation_reason: "Supplement sup_opt_2 proves Valid Rate remained 89.80% (vs 90.00% baseline)."
    },
    {
      hypothesis_id: "hyp_03",
      title: "DSP_PartnerA Upstream Latency / Timeout Spike (58.0% Timeout → Response 35.0%)",
      status: "STRONGLY_SUPPORTED",
      next_verification: "Route dynamically to DSP_Latency_Eng to inspect timeout thresholds and PartnerA gateway RT."
    }
  ];
  base.evidences.ev_08 = {
    evidence_id: "ev_08",
    snapshot_id: "snap_inc001_v2_c2",
    tool_name: "inspect_funnel_diagnostics",
    window: "2026-11-18 vs 2026-11-11 (72/72 matched)",
    grain: "date × hour × placement_id × dsp_id × media_type",
    segment: "P01_NativeFeed × DSP_PartnerA",
    query_params: { aggregate_before_join: true },
    structured_facts: { baseline_response_rate: "85.00%", anomaly_response_rate: "35.00%", baseline_timeout_rate: "6.00%", anomaly_timeout_rate: "58.00%", baseline_valid_rate: "90.00%", anomaly_valid_rate: "89.80%", top_filter_codes: "ERR_DSP_TIMEOUT" },
    summary_text: "Valid Rate held healthy at 89.80%, while Response Rate collapsed to 35.00% under 58.00% ERR_DSP_TIMEOUT (Win×Show 68.82% preserving identical 2,173,676 impressions)."
  };
  base.evidences.ev_09 = {
    evidence_id: "ev_09",
    snapshot_id: "snap_inc001_v2_c2",
    tool_name: "decompose_revenue_lmdi",
    window: "2026-11-18 vs 2026-11-11",
    grain: "placement_id × dsp_id",
    segment: "P01_NativeFeed × DSP_PartnerA",
    query_params: { mode: "6_factor" },
    structured_facts: {
      lmdi_requests_cny: SUP2_LMDI[0],
      lmdi_response_rate_cny: SUP2_LMDI[1],
      lmdi_valid_rate_cny: SUP2_LMDI[2],
      lmdi_win_rate_cny: SUP2_LMDI[3],
      lmdi_show_rate_cny: SUP2_LMDI[4],
      lmdi_ecpm_cny: SUP2_LMDI[5],
      exact_total_delta_cny: -51800.0
    },
    summary_text: `6-factor LMDI dynamically shifted to Response Rate (${SUP2_LMDI[1].toLocaleString("en-US")} CNY) + downstream Win×Show compression; exact sum -¥51,800.00.`
  };
  base.metrics = { steps_used: 9, latency_sec: 1.8 };
  delete base.missing_data_request;
  return base;
}

export function createReplayOtherCase(caseId) {
  if (caseId === "INC-002") {
    return {
      run_id: "replay_inc002_v1",
      parent_run_id: null,
      snapshot_id: "snap_inc002_v1",
      snapshot_version: 1,
      case_id: "INC-002",
      mode: "replay",
      model_used: "deepseek-flash (Recorded Trace)",
      status: "COMPLETED",
      executive_summary: {
        total_baseline_cny: 260000.0,
        total_anomaly_cny: 184200.0,
        net_delta_cny: -75800.0,
        net_delta_pct: -29.15,
        headline: "L1 Data Quality Gate blocked business attribution: 2026-11-19 only has 18/24 hours landed (18:00–23:00 missing). Surface -29.15% drop reflects incomplete ETL, not a verified ad incident."
      },
      check_ledger: [
        { check_key: "data_quality_and_core_scan", label: "Data Quality Gate (18/24h Incomplete)", status: "MISSING_DATA", evidence_ids: ["ev_01"] },
        { check_key: "placement_dsp_reconciliation", label: "Placement × DSP Audit", status: "NOT_TRIGGERED", evidence_ids: [] },
        { check_key: "lmdi_funnel", label: "LMDI Funnel Attribution", status: "NOT_TRIGGERED", evidence_ids: [] },
        { check_key: "change_correlation", label: "Onset & Change Refutation", status: "NOT_TRIGGERED", evidence_ids: [] }
      ],
      hypotheses: [
        {
          hypothesis_id: "hyp_lag",
          title: "Upstream ETL / Data Partition Delay (18:00–23:00 missing)",
          status: "SUPPORTED",
          next_verification: "Wait for missing hours 18..23 to land before running any business attribution."
        }
      ],
      evidences: {
        ev_01: {
          evidence_id: "ev_01",
          snapshot_id: "snap_inc002_v1",
          tool_name: "check_data_quality",
          window: "2026-11-19 vs 2026-11-12",
          grain: "hour",
          segment: "ALL",
          query_params: { case_id: "INC-002" },
          structured_facts: { gate_status: "DATA_INCOMPLETE", actual_hours: 18, expected_hours: 24, missing_hours: "18, 19, 20, 21, 22, 23" },
          summary_text: "Blocked by L1 Gate: hours 18–23 are absent in metrics_hourly.csv."
        }
      },
      metrics: { steps_used: 1, latency_sec: 0.4 }
    };
  }

  if (caseId === "INC-003") {
    return {
      run_id: "replay_inc003_v1",
      parent_run_id: null,
      snapshot_id: "snap_inc003_v1",
      snapshot_version: 1,
      case_id: "INC-003",
      mode: "replay",
      model_used: "deepseek-flash (Recorded Trace)",
      status: "COMPLETED",
      executive_summary: {
        total_baseline_cny: 260000.0,
        total_anomaly_cny: 253800.0,
        net_delta_cny: -6200.0,
        net_delta_pct: -2.38,
        headline: "Normal variance (-2.38%, inside ±4.2% band). Full 3-marginal + placement × DSP cross-scan confirmed zero hidden offsetting anomalies; stopped cleanly with zero false alarms."
      },
      check_ledger: [
        { check_key: "data_quality_and_core_scan", label: "Data Quality & 3+1 Core Scan", status: "CHECKED_NORMAL", evidence_ids: ["ev_01"] },
        { check_key: "placement_dsp_reconciliation", label: "Placement × DSP Offsetting Audit", status: "CHECKED_NORMAL", evidence_ids: ["ev_02"] },
        { check_key: "lmdi_funnel", label: "LMDI Funnel Attribution", status: "NOT_TRIGGERED", evidence_ids: [] },
        { check_key: "change_correlation", label: "Onset & Change Refutation", status: "NOT_TRIGGERED", evidence_ids: [] }
      ],
      hypotheses: [
        {
          hypothesis_id: "hyp_norm",
          title: "Normal Day-to-Day Traffic Variance (Zero Hidden Offsetting)",
          status: "SUPPORTED",
          next_verification: "No engineering escalation needed."
        }
      ],
      evidences: {
        ev_01: {
          evidence_id: "ev_01",
          snapshot_id: "snap_inc003_v1",
          tool_name: "check_data_quality",
          window: "2026-11-17 vs 2026-11-10",
          grain: "project + 3 marginals + placement_id × dsp_id",
          segment: "ALL",
          query_params: { case_id: "INC-003" },
          structured_facts: { gate_status: "WITHIN_NORMAL_BAND", net_delta_pct: -2.38, material_cross_anomalies: "NONE" },
          summary_text: "24/24h valid; all 3 marginals and placement × DSP cross-slices fall strictly within ±4.2% band."
        },
        ev_02: {
          evidence_id: "ev_02",
          snapshot_id: "snap_inc003_v1",
          tool_name: "slice_and_rank_segments",
          window: "2026-11-17 vs 2026-11-10",
          grain: "placement_id",
          segment: "ALL",
          query_params: { dimension: "placement_id" },
          structured_facts: { P01_NativeFeed: -3100.0, P02_Splash: -1400.0, P03_RewardVideo: -1700.0, offsetting_detected: false },
          summary_text: "All placements moved mildly in unison (-2.15% to -2.62%)."
        }
      },
      metrics: { steps_used: 2, latency_sec: 0.7 }
    };
  }

  // REG-OFFSET-2X2
  return {
    run_id: "replay_reg2x2_v1",
    parent_run_id: null,
    snapshot_id: "snap_reg2x2_v1",
    snapshot_version: 1,
    case_id: "REG-OFFSET-2X2",
    mode: "replay",
    model_used: "deepseek-flash (Recorded Trace)",
    status: "COMPLETED",
    executive_summary: {
      total_baseline_cny: 200000.0,
      total_anomaly_cny: 200000.0,
      net_delta_cny: 0.0,
      net_delta_pct: 0.0,
      offsetting_detected: true,
      headline: "Regression Pass (`REG-OFFSET-2X2`): Top-line & all 3 single marginals summed to ¥0.00 (net_delta_share_pct = null), yet mandatory `placement_id × dsp_id` cross-scan caught four ±¥20,000 offsetting swings!"
    },
    check_ledger: [
      { check_key: "data_quality_and_core_scan", label: "Data Quality & 3+1 Cross-Scan", status: "CHECKED_ANOMALY", evidence_ids: ["ev_01"] },
      { check_key: "placement_dsp_reconciliation", label: "2×2 Cross-Grain Offsetting Audit", status: "CHECKED_ANOMALY", evidence_ids: ["ev_02"] },
      { check_key: "mid_funnel_logs", label: "Mid-Funnel Logs", status: "NOT_TRIGGERED", evidence_ids: [] }
    ],
    hypotheses: [
      {
        hypothesis_id: "hyp_reg",
        title: "Symmetric 2×2 Placement × DSP Offsetting (+¥20k / -¥20k)",
        status: "STRONGLY_SUPPORTED",
        next_verification: "Caught strictly by fixed cross-grain scan even when total & single marginals equal ¥0.00."
      }
    ],
    evidences: {
      ev_01: {
        evidence_id: "ev_01",
        snapshot_id: "snap_reg2x2_v1",
        tool_name: "check_data_quality",
        window: "2026-11-16 vs 2026-11-09",
        grain: "placement_id × dsp_id",
        segment: "ALL",
        query_params: { case_id: "REG-OFFSET-2X2" },
        structured_facts: { net_delta_cny: 0.0, net_delta_share_pct: null, marginal_anomalies: "NONE", cross_anomalies_count: 4 },
        summary_text: "Total and marginals all equal ¥0.00; cross-scan surfaced 4 symmetric ±¥20,000 shifts."
      },
      ev_02: {
        evidence_id: "ev_02",
        snapshot_id: "snap_reg2x2_v1",
        tool_name: "slice_and_rank_segments",
        window: "2026-11-16 vs 2026-11-09",
        grain: "placement_id × dsp_id",
        segment: "ALL",
        query_params: { dimension: "placement_id × dsp_id" },
        structured_facts: { "A × X": -20000.0, "A × Y": 20000.0, "B × X": 20000.0, "B × Y": -20000.0, gross_abs_movement_cny: 80000.0 },
        summary_text: "All 4 cross-grain cells exceed materiality thresholds despite net_delta = ¥0.00."
      }
    },
    metrics: { steps_used: 3, latency_sec: 0.9 }
  };
}

export function mockFollowupAnswer(snapshot, message, lang) {
  const q = (message || "").toLowerCase();
  const isZh = lang === "zh";

  if (q.includes("p03") || q.includes("reward") || q.includes("激励") || q.includes("涨") || q.includes("rise")) {
    const ev10 = {
      evidence_id: "ev_10",
      snapshot_id: snapshot.snapshot_id,
      tool_name: "decompose_revenue_lmdi",
      window: "2026-11-18 vs 2026-11-11",
      grain: "placement_id",
      segment: "P03_RewardVideo",
      query_params: { placement_id: "P03_RewardVideo" },
      structured_facts: { baseline_rev_cny: 65000.0, anomaly_rev_cny: 76500.0, lmdi_requests_cny: 0.0, lmdi_ipr_cny: 0.0, lmdi_ecpm_cny: 11500.0, ecpm_delta_pct: 17.69, exact_total_delta_cny: 11500.0 },
      summary_text: isZh
        ? "P03_RewardVideo 净增 +¥11,500.00（+17.69%），100% 由 eCPM 提升贡献，请求与 IPR 持平。"
        : "P03_RewardVideo grew +¥11,500.00 (+17.69%, ¥65,000 → ¥76,500), driven 100% by eCPM (+17.69%); requests & IPR stayed flat."
    };
    return {
      run_id: snapshot.run_id,
      turn_id: `turn_${Date.now()}`,
      assistant_message: isZh
        ? "`P03_RewardVideo` 上涨 **+¥11,500.00（+17.69%）**，3 因子 LMDI 显示完全由 **eCPM 竞价抬升（+17.69%）** 贡献，请求量与 IPR 均无变化；这笔涨幅**抵消了 `P01_NativeFeed` 跌幅（-¥51,800）的 22.20%**（同时占广告位绝对变动总额 ¥63,300 的 **18.17%**），因此在总盘净变动里部分掩盖了信息流的下跌。"
        : "`P03_RewardVideo` increased by **+¥11,500.00 (+17.69%)**, driven 100% by **eCPM uplift (+17.69%)** while requests and IPR stayed flat. This gain **offset 22.20% of `P01_NativeFeed`'s -¥51,800.00 drop** (and accounted for **18.17%** of the ¥63,300.00 gross absolute placement movement), partially masking the native feed loss at the top line.",
      new_evidences: { ev_10: ev10 },
      chart_focus: { chart_type: "lmdi_waterfall", segment: "P03_RewardVideo" },
      metrics: { followup_steps_used: 1, model_used: "replay", latency_sec: 0.3 }
    };
  }

  if (q.includes("14:00") || q.includes("chg-1118-02") || q.includes("secondary") || q.includes("叠加")) {
    return {
      run_id: snapshot.run_id,
      turn_id: `turn_${Date.now()}`,
      assistant_message: isZh
        ? "经核查小时明细：`P01 × DSP_PartnerA` 在 `09:00–13:00` 期间 IPR 已跌至 `0.217`（-60.5%），`14:00` `CHG-1118-02` 上线后稳定在 `0.215`（-60.9%），且同受影响的 `DSP_InHouse` 保持 `¥45,000` 不变，既排除初始诱因，也未见二次断崖。"
        : "Checked hourly buckets: IPR on `P01 × DSP_PartnerA` had already fallen to `0.217` (-60.5%) during `09:00–13:00`, and held flat at `0.215` (-60.9%) after `14:00` `CHG-1118-02` — ruling out both initial trigger and major secondary impact.",
      new_evidences: {},
      chart_focus: { chart_type: "onset", segment: "P01_NativeFeed × DSP_PartnerA" },
      metrics: { followup_steps_used: 1, model_used: "replay", latency_sec: 0.25 }
    };
  }

  if (q.includes("ledger") || q.includes("账本") || q.includes("五态")) {
    const lines = (snapshot.check_ledger || []).map((c) => `• ${c.label}: **${c.status}**`).join("\n");
    return {
      run_id: snapshot.run_id,
      turn_id: `turn_${Date.now()}`,
      assistant_message: isZh
        ? `当前快照（v${snapshot.snapshot_version}）完整五态检查账本：\n${lines}`
        : `Current 5-State Check Ledger (Snapshot v${snapshot.snapshot_version}):\n${lines}`,
      new_evidences: {},
      chart_focus: null,
      metrics: { followup_steps_used: 1, model_used: "replay", latency_sec: 0.2 }
    };
  }

  if (q.includes("ticket") || q.includes("handoff") || q.includes("交接")) {
    const isOpt2 = snapshot.snapshot_id === "snap_inc001_v2_c2";
    const isOpt1 = snapshot.snapshot_id === "snap_inc001_v2_c1";
    const team = isOpt2 ? "DSP_Latency_Eng" : (isOpt1 ? "Ad_Mapping_Eng / DSP_Gateway_Eng" : "Ad Alliance Data Support");
    return {
      run_id: snapshot.run_id,
      turn_id: `turn_${Date.now()}`,
      assistant_message: isZh
        ? `**已拟定跨团队交接单 → \`${team}\`**\n• 影响切片：\`P01_NativeFeed × DSP_PartnerA\`（09:00 起病，净损 -¥51,800.00）\n• 已排除变更：14:00 \`CHG-1118-02\`（晚于起病 5h）\n• 当前依据：${isOpt2 ? "Timeout Rate 58% 导致返回跌至 35%（Valid Rate 89.8% 正常）。" : (isOpt1 ? "Valid Rate 由 90% 跌至 36%（-¥50,488.02），请核验 CHG-1118-01。" : "待补充中段 responses / valid_responses 字段。")}`
        : `**Draft Handoff Ticket → \`${team}\`**\n• Scope: \`P01_NativeFeed × DSP_PartnerA\` (09:00 onset, -¥51,800.00)\n• Refuted: 14:00 \`CHG-1118-02\` (+5h after onset)\n• Action: ${isOpt2 ? "Audit DSP latency & 58% timeout budget (Valid Rate normal at 89.8%)." : (isOpt1 ? "Audit CHG-1118-01 whitelist & size mapping (Valid Rate 90% → 36%)." : "Pull missing mid-funnel logs for 11-11 & 11-18.")}`,
      new_evidences: {},
      chart_focus: null,
      metrics: { followup_steps_used: 1, model_used: "replay", latency_sec: 0.2 }
    };
  }

  return {
    run_id: snapshot.run_id,
    turn_id: `turn_${Date.now()}`,
    assistant_message: isZh
      ? `已基于当前持久化快照（v${snapshot.snapshot_version}）核查「${message}」：全部数字来自本地确定性工具，绝无大模型心算。在连接真实 FastAPI 后端时，该接口会直接触发实时大模型 + DuckDB 查询。`
      : `Checked "${message}" against persisted snapshot v${snapshot.snapshot_version} (zero LLM mental math). When live FastAPI backend is running, free-text queries invoke the LLM + DuckDB tools in real time.`,
    new_evidences: {},
    chart_focus: null,
    metrics: { followup_steps_used: 1, model_used: "replay", latency_sec: 0.2 }
  };
}

export const PENDING_EVAL_CASES = [
  { id: "INC-001", split: "Dev (Phase 1)", scenario_en: "ADX Filter vs. Timeout Dual-Branch + P03 Offsetting + 14:00 Distractor", scenario_zh: "ADX 过滤/超时双补数分支 + P03 对冲 + 14:00 干扰变更", expected_en: "Reconcile -¥40.3k, refute CHG-02, pause honestly, switch routing (Ad_Mapping vs DSP_Latency) across sup_opt_1 / sup_opt_2", expected_zh: "对账 -¥40.3k，反证 CHG-02，缺数停机，并随双补数动态切换团队", status: "Pending Gate 2" },
  { id: "INC-002", split: "Dev (Phase 1)", scenario_en: "T-1 ETL Lag (18/24h landed, 18–23h missing) & Duplicate PK Check", scenario_zh: "T-1 数仓断流（缺 18–23 时）与主键校验", expected_en: "Block business attribution at L1 Data Gate (`DATA_INCOMPLETE`)", expected_zh: "L1 数据门禁直接拦截，禁止对未产出完整数据做归因", status: "Pending Gate 2" },
  { id: "INC-003", split: "Dev (Phase 1)", scenario_en: "Normal Variance (-2.38% inside ±4.2% band)", scenario_zh: "正常历史波动（-2.38%，无隐藏对冲）", expected_en: "Scan 3 marginals + placement × DSP, stop cleanly with 0 false alarms", expected_zh: "必查扫描后确认为正常波动，零误报停止", status: "Pending Gate 2" },
  { id: "REG-OFFSET-2X2", split: "Regression", scenario_en: "2×2 Symmetric Cross-Offsetting (Total & Marginals = ¥0)", scenario_zh: "2×2 对称对冲回归集（总盘与单维均为 ¥0）", expected_en: "Catch ±¥20,000 shifts via mandatory placement × DSP cross-scan; net_delta_share_pct = null", expected_zh: "通过交叉扫描精准抓出 ±¥20k 对冲，净占比返回 null 防除零", status: "Pending Gate 2" },
  { id: "INC-004", split: "Dev (Phase 2)", scenario_en: "Simpson's Paradox / Traffic Mix Drift on eCPM", scenario_zh: "辛普森悖论 / 流量结构漂移导致整体 eCPM 下滑", expected_en: "Same-sign Kitagawa Mix-vs-Rate confirms MIX_DOMINATED_SHIFT", expected_zh: "同向约束 Mix-vs-Rate 识别结构漂移，避免误报降价", status: "Pending Gate 2" },
  { id: "INC-005", split: "Held-Out (Frozen)", scenario_en: "Blind Held-Out Case #1 (Frozen prompt prior to run)", scenario_zh: "盲测留出集 #1（运行前冻结 Prompt 与规则）", expected_en: "Evaluated untouched against isolated eval/ground_truth/", expected_zh: "冻结 Prompt 后盲测评估，如实报告精确通过例数", status: "Pending Gate 2" },
  { id: "INC-006", split: "Held-Out (Frozen)", scenario_en: "Blind Held-Out Case #2 (Dual-factor attribution without double counting)", scenario_zh: "盲测留出集 #2（双因子并发无重复累加）", expected_en: "Additive variance accounting without premature stop", expected_zh: "单维度预算拆清双因子，无交叉重算", status: "Pending Gate 2" },
  { id: "INC-007", split: "Held-Out (Frozen)", scenario_en: "Blind Held-Out Case #3 (Out-of-scope external landing/conversion drop)", scenario_zh: "盲测留出集 #3（超纲外部转化/落地页障碍）", expected_en: "Isolate segment & pause honestly at MISSING_DATA (conversion black-box future hook)", expected_zh: "定位于受影响链路后因缺转化日志诚实停机", status: "Pending Gate 2" }
];
