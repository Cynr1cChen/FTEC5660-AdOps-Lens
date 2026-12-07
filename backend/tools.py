"""Deterministic checks and calculations backed by the hourly data."""

from collections import Counter
from datetime import date, datetime
from math import fsum, log, log1p

from data.schema import DIAGNOSTIC_DIMENSIONS, DIMENSIONS

from .datasets import BASE_TOTALS, scope_name
from .supplements import (
    coverage_report,
    control_rows,
    join_coarse,
    matched_pairs,
    paired_rates,
)


def ratio(value, baseline):
    return value / baseline if baseline else None


def pct_change(current, baseline):
    return (current - baseline) / baseline * 100 if baseline else None


def material(row, baseline_total, band):
    delta_pct = row["delta_pct"]
    return abs(row["delta_cny"]) >= max(5_000, .02 * baseline_total) and (
        (delta_pct is not None and abs(delta_pct) >= band)
        or (row["baseline_cny"] == 0 and row["current_cny"] >= 5_000)
    )


def rank_segments(dataset, dimension, scope=None):
    grouping = DIAGNOSTIC_DIMENSIONS[dimension]
    table = dataset.grouped(grouping, scope)
    data = {}
    for row in table:
        segment = tuple(row[field] for field in grouping)
        data.setdefault(segment, {})[row["date"]] = row["revenue_cny"]
    baseline_total = sum(pair.get(dataset.comparison.baseline, 0) for pair in data.values())
    current_total = sum(pair.get(dataset.comparison.current, 0) for pair in data.values())
    net = current_total - baseline_total
    band = dataset.metadata["normal_variance_band_pct"]
    project_baseline = dataset.totals()[0]["revenue_cny"] if scope else baseline_total
    rows = []
    for segment, pair in data.items():
        baseline, current = (pair.get(day, 0.0) for day in (dataset.comparison.baseline, dataset.comparison.current))
        delta = round(current - baseline, 2)
        row = {
            "segment": " × ".join(segment), "filters": dict(zip(grouping, segment, strict=True)),
            "baseline_cny": baseline, "current_cny": current, "delta_cny": delta,
            "delta_pct": pct_change(current, baseline),
            "net_delta_share_pct": delta / net * 100 if abs(net) >= 1e-6 else None,
        }
        row["status"] = "CHECKED_ANOMALY" if material(row, project_baseline, band) else "CHECKED_NORMAL"
        rows.append(row)
    gross = round(sum(abs(row["delta_cny"]) for row in rows), 2)
    for row in rows:
        row["gross_abs_share_pct"] = ratio(abs(row["delta_cny"]) * 100, gross)
        row["gross_abs_movement_share_pct"] = row["gross_abs_share_pct"]
    rows.sort(key=lambda row: (-abs(row["delta_cny"]), row["delta_cny"], row["segment"]))
    gains = sum(row["delta_cny"] for row in rows if row["delta_cny"] > 0)
    losses = sum(row["delta_cny"] for row in rows if row["delta_cny"] < 0)
    offsetting = any(row["status"] == "CHECKED_ANOMALY" and row["delta_cny"] > 0 for row in rows) and any(
        row["status"] == "CHECKED_ANOMALY" and row["delta_cny"] < 0 for row in rows
    )
    return {
        "dimension": dimension, "rows": rows,
        "segments": {row["segment"]: {key: row[key] for key in (
            "baseline_cny", "current_cny", "delta_cny", "delta_pct", "gross_abs_movement_share_pct"
        )} for row in rows},
        "baseline_cny": round(baseline_total, 2), "current_cny": round(current_total, 2),
        "net_delta_cny": round(net, 2), "gross_abs_movement_cny": gross, "offsetting_detected": offsetting,
        "positive_delta_cny": round(gains, 2), "negative_delta_cny": round(losses, 2),
        "positive_gain_share_of_losses_pct": ratio(gains * 100, abs(losses)),
        "reconciliation_residual_cny": round(sum(row["delta_cny"] for row in rows) - net, 2),
    }


def data_quality(dataset):
    checks = dataset.data_checks()
    comparison = dataset.comparison
    elapsed = (date.fromisoformat(comparison.current) - date.fromisoformat(comparison.baseline)).days
    if elapsed != {"wow": 7, "dod": 1}[comparison.mode] or any(
        window["start_date"] != window["end_date"]
        for window in (comparison.current_window, comparison.baseline_window)
    ):
        return {**checks, "gate_status": "INCOMPARABLE_WINDOW"}
    if (dataset.metadata["table_freshness_status"] != "COMPLETE" or checks["duplicate_keys"]
            or checks["invalid_metric_rows"] or any(checks["missing_hours_by_date"].values())):
        return {**checks, "gate_status": "DATA_INCOMPLETE"}
    baseline, current = dataset.totals()
    base, now = baseline["revenue_cny"], current["revenue_cny"]
    change = pct_change(now, base)
    scans = {name: rank_segments(dataset, name) for name in DIMENSIONS}
    material_slices = {
        name: [row["segment"] for row in scan["rows"] if row["status"] == "CHECKED_ANOMALY"]
        for name, scan in scans.items()
    }
    normal = abs(change or 0) <= dataset.metadata["normal_variance_band_pct"] and not any(material_slices.values())
    if base == 0 and now != 0:
        normal = False
    return {
        **checks, "gate_status": "WITHIN_NORMAL_BAND" if normal else "PASS",
        "net_delta_cny": round(now - base, 2), "net_delta_pct": change, "material_slices": material_slices,
        "scanned_dimensions": list(DIMENSIONS),
        "offsetting_detected": any(scan["offsetting_detected"] for scan in scans.values()),
    }


def hourly_series(dataset, scope=None):
    rows = dataset.grouped(("hour",), scope)
    indexed = {(row["date"], row["hour"]): row for row in rows}
    output = {"hours": list(range(24))}
    for period, day in (("baseline", dataset.comparison.baseline), ("current", dataset.comparison.current)):
        values = [indexed.get((day, hour)) for hour in range(24)]
        output[f"{period}_revenue_cny"] = [row["revenue_cny"] if row else None for row in values]
        output[f"{period}_ipr"] = [ratio(row["impressions"], row["requests"]) if row else None for row in values]
    return output


def dashboard(dataset):
    baseline, current = dataset.totals()
    comparison = dataset.comparison
    base_rev, now_rev = (row["revenue_cny"] for row in (baseline, current))
    base_ipr, now_ipr = (ratio(row["impressions"], row["requests"]) if dataset.aligned_requests else None
                         for row in (baseline, current))
    base_ecpm, now_ecpm = (ratio(row["revenue_cny"] * 1000, row["impressions"]) for row in (baseline, current))
    gate = data_quality(dataset)
    complete = gate["gate_status"] in {"PASS", "WITHIN_NORMAL_BAND"}
    breakdowns = {}
    offsetting = False
    for dimension in DIMENSIONS:
        scan = rank_segments(dataset, dimension)
        rows = scan["rows"]
        offsetting |= scan["offsetting_detected"]
        if not complete:
            rows = [{**row, "status": "MISSING_DATA", "delta_cny": None, "delta_pct": None,
                     "gross_abs_share_pct": None, "gross_abs_movement_share_pct": None,
                     "net_delta_share_pct": None} for row in rows]
        breakdowns[dimension] = rows
    note = comparison.fallback_note or f"Comparing {comparison.current} with {comparison.baseline} ({comparison.mode.upper()})."
    note_zh = f"比较 {comparison.current} 与 {comparison.baseline}（{comparison.mode.upper()}）"
    if comparison.fallback_note:
        note_zh += "，已切换到可用的对照窗口"
    if not complete:
        note += " Current totals are provisional."
        note_zh += "。当前数值为未到齐的暂估。"
    kpis = {
        "total_revenue_cny": now_rev, "baseline_revenue_cny": base_rev,
        "net_delta_cny": round(now_rev - base_rev, 2) if complete else None,
        "net_delta_pct": pct_change(now_rev, base_rev) if complete else None,
        "requests_total": current["requests"],
        "requests_delta_pct": pct_change(current["requests"], baseline["requests"]) if complete else None,
        "impressions_total": current["impressions"],
        "impressions_delta_pct": pct_change(current["impressions"], baseline["impressions"]) if complete else None,
        "ipr_delta_pct": pct_change(now_ipr, base_ipr) if complete and now_ipr is not None else None,
        "ecpm_cny": round(now_ecpm, 2) if now_ecpm is not None else None,
        "ecpm_delta_pct": pct_change(now_ecpm, base_ecpm) if complete and now_ecpm is not None else None,
        "spark_rev": [base_rev / 1000, now_rev / 1000],
        "spark_req": [row["requests"] / 1e6 for row in (baseline, current)],
        "spark_imp": [row["impressions"] / 1e6 for row in (baseline, current)],
        "spark_ipr": [(value or 0) * 100 for value in (base_ipr, now_ipr)],
        "spark_ecpm": [base_ecpm or 0, now_ecpm or 0],
    }
    freshness = f"{gate['actual_hours']}/{gate['expected_hours']} hourly partitions"
    freshness_zh = f"{gate['actual_hours']}/{gate['expected_hours']} 个小时分区"
    if not complete:
        freshness += f" · {gate['duplicate_keys']} duplicate keys · investigation gated"
        freshness_zh += f" · {gate['duplicate_keys']} 个重复键 · 暂缓归因"
    metadata = dataset.metadata
    return {
        "dataset_id": metadata["case_id"], "project_id": metadata["project_id"],
        "date_label": comparison.current_window["label"], "baseline_date_label": comparison.baseline_window["label"],
        "supported_compare_modes": list(metadata.get("comparison_windows", {comparison.mode: {}})),
        "compare_mode_used": comparison.mode, "compare_note": note, "compare_note_en": note, "compare_note_zh": note_zh,
        "freshness_status": "COMPLETE" if complete else gate["gate_status"],
        "freshness_message": freshness, "freshness_message_en": freshness, "freshness_message_zh": freshness_zh,
        "kpis": kpis, "hourly_series": hourly_series(dataset), "breakdowns": breakdowns,
        "offsetting_detected": complete and offsetting,
    }


FACTORS = {
    "requests": ("requests", None),
    "impressions": ("impressions", None),
    "ipr": ("impressions", "requests"),
    "ecpm": ("revenue_cny", "impressions"),
    "response_rate": ("responses", "requests"),
    "valid_rate": ("valid_responses", "responses"),
    "win_rate": ("wins", "valid_responses"),
    "show_rate": ("impressions", "wins"),
}


def factor_value(row, factor):
    numerator, denominator = FACTORS[factor]
    return ratio(row[numerator], row[denominator]) if denominator else row[numerator]


def log_ratio(current, baseline):
    change = (current - baseline) / baseline
    return log1p(change) if abs(change) < .5 else log(current) - log(baseline)


def decompose_pair(dataset, scope, supplements, allow_full=True):
    baseline, current = dataset.totals(scope)
    baseline_rev, current_rev = (row["revenue_cny"] for row in (baseline, current))
    delta = round(current_rev - baseline_rev, 2)
    result = {
        "baseline_rev_cny": baseline_rev, "anomaly_rev_cny": current_rev, "exact_total_delta_cny": delta,
        "baseline_requests": baseline["requests"], "current_requests": current["requests"],
        "baseline_impressions": baseline["impressions"], "current_impressions": current["impressions"],
        "baseline_clicks": baseline["clicks"], "current_clicks": current["clicks"],
        "clicks_delta_pct": pct_change(current["clicks"], baseline["clicks"]),
        "baseline_conversions": baseline.get("conversions"), "current_conversions": current.get("conversions"),
        "ecpm_delta_pct": pct_change(factor_value(current, "ecpm"), factor_value(baseline, "ecpm"))
        if current["impressions"] else None,
    }
    if baseline_rev <= 0 or current_rev <= 0:
        return {**result, "factor_count": 0, "boundary_segments_exact_delta": [
            {"segment": scope_name(scope), "delta_cny": delta}
        ], "residual_cny": 0.0}
    rows = {} if scope.keys() & {"delivery_path", "campaign_tier"} else join_coarse(dataset, supplements, scope)
    pairs = matched_pairs(rows, dataset.comparison, ("responses", "valid_responses", "wins"))
    full = dataset.aligned_requests and allow_full and pairs and len(pairs) * 2 == len(rows)
    if full:
        baseline.update({field: sum(pair[0][field] for pair in pairs)
                         for field in ("responses", "valid_responses", "wins")})
        current.update({field: sum(pair[1][field] for pair in pairs)
                        for field in ("responses", "valid_responses", "wins")})
    if full:
        factors = ["requests", "response_rate", "valid_rate", "win_rate", "show_rate", "ecpm"]
    elif dataset.aligned_requests:
        factors = ["requests", "ipr", "ecpm"]
    else:
        factors = ["impressions", "ecpm"]
    log_mean = baseline_rev if current_rev == baseline_rev else (current_rev - baseline_rev) / log_ratio(current_rev, baseline_rev)
    contributions = {}
    for name in factors:
        old = factor_value(baseline, name)
        new = factor_value(current, name)
        contributions[f"lmdi_{name}_cny"] = log_mean * log_ratio(new, old)
    return {
        **result, **contributions, "factor_count": len(factors), "boundary_segments_exact_delta": [],
        "residual_cny": round(delta - fsum(contributions.values()), 8),
    }


def decompose_revenue(dataset, scope, supplements, dimension=None):
    if dimension is None:
        return decompose_pair(dataset, scope, supplements)
    groups = DIAGNOSTIC_DIMENSIONS[dimension]
    cohorts = {tuple(row[key] for key in groups) for row in dataset.grouped(groups, scope)}
    parts = [{**scope, **dict(zip(groups, values, strict=True))} for values in sorted(cohorts)]
    decompositions = [decompose_pair(dataset, part, supplements) for part in parts]
    factor_counts = {row["factor_count"] for row in decompositions} - {0}
    if len(factor_counts) > 1:
        decompositions = [decompose_pair(dataset, part, supplements, allow_full=False) for part in parts]
    result = {key: value for key, value in decompose_pair(dataset, scope, supplements).items()
              if not key.startswith("lmdi_")}
    keys = dict.fromkeys(key for row in decompositions for key in row if key.startswith("lmdi_"))
    contributions = {key: fsum(row.get(key, 0) for row in decompositions) for key in keys}
    boundary = [segment for row in decompositions for segment in row["boundary_segments_exact_delta"]]
    residual = result["exact_total_delta_cny"] - fsum((*contributions.values(), *(row["delta_cny"] for row in boundary)))
    return {**result, **contributions, "factor_count": len(contributions), "decomposition_dimension": dimension,
            "boundary_segments_exact_delta": boundary, "residual_cny": round(residual, 8)}


def decompose_mix_rate(dataset, dimension, metric, scope):
    if metric == "ipr" and not dataset.aligned_requests:
        return {"status": "INCOMPARABLE_REQUEST_UNITS", "metric": metric, "dimension": dimension}
    grouping = DIAGNOSTIC_DIMENSIONS[dimension]
    records = dataset.grouped(grouping, scope)
    groups = {}
    denominator = "impressions" if metric == "ecpm" else "requests"
    numerator = "revenue_cny" if metric == "ecpm" else "impressions"
    scale = 1000 if metric == "ecpm" else 1
    days = (dataset.comparison.baseline, dataset.comparison.current)
    for row in records:
        key = tuple(row[column] for column in grouping)
        groups.setdefault(key, {})[row["date"]] = row
    total = [sum(row[denominator] for row in records if row["date"] == day) for day in days]
    groups = {key: years for key, years in groups.items() if any(years.get(day, {}).get(denominator) for day in days)}
    if not all(total) or any(not years.get(day, {}).get(denominator) for years in groups.values() for day in days):
        return {"status": "INCOMPARABLE_SEGMENT_RATES", "metric": metric, "dimension": dimension}
    breakdown = {}
    for key, group in groups.items():
        weights = [group[day][denominator] / total[index] for index, day in enumerate(days)]
        rates = [group[day][numerator] * scale / group[day][denominator] for day in days]
        breakdown[" × ".join(key)] = {
            "baseline_rate": rates[0], "current_rate": rates[1], "baseline_weight": weights[0], "current_weight": weights[1],
            "rate_effect": (weights[0] + weights[1]) / 2 * (rates[1] - rates[0]),
            "mix_effect": (rates[0] + rates[1]) / 2 * (weights[1] - weights[0]),
        }
    rate, mix = (fsum(row[key] for row in breakdown.values()) for key in ("rate_effect", "mix_effect"))
    aggregate = [fsum(row[numerator] for row in records if row["date"] == day) * scale / total[index]
                 for index, day in enumerate(days)]
    delta = aggregate[1] - aggregate[0]
    dominated = abs(delta) >= 1e-9 and mix / delta > .6
    return {"metric": metric, "dimension": dimension, "delta_metric": delta,
            "baseline_metric": aggregate[0], "current_metric": aggregate[1],
            "cohorts": breakdown, "rate_effect_share": ratio(rate, delta) if abs(delta) >= 1e-9 else None,
            "mix_effect_share": ratio(mix, delta) if abs(delta) >= 1e-9 else None,
            "rate_effect": rate, "mix_effect": mix, "residual": delta - rate - mix, "mix_dominated_shift": dominated,
            "status": "MIX_DOMINATED_SHIFT" if dominated else "DECOMPOSED"}


def detect_onset(dataset, scope):
    series = hourly_series(dataset, scope)
    baseline, current = (series[f"{key}_revenue_cny"] for key in ("baseline", "current"))
    band = max(15.0, 2 * dataset.metadata["normal_variance_band_pct"])
    deltas = [None if first is None or second is None else second - first
              for first, second in zip(baseline, current, strict=True)]
    threshold = max(500, .02 * abs(sum(delta or 0 for delta in deltas)))
    matching = [value is not None and abs(value) >= threshold and abs(pct_change(current[i], baseline[i]) or 0) >= band
                for i, value in enumerate(deltas)]
    onset = next((i for i, flag in enumerate(matching)
                  if flag and (i == 23 or matching[i + 1])), None)
    return {**series, "onset_bucket": f"{dataset.comparison.current} {onset:02d}:00" if onset is not None else None,
            "onset_status": "DETECTED" if onset is not None else "UNKNOWN_OR_GRADUAL",
            "threshold_cny": threshold, "threshold_pct": band}


def compare_changes(dataset, scope, onset):
    from zoneinfo import ZoneInfo

    changes = {}
    for row in dataset.read_changes():
        when = datetime.fromisoformat(row["timestamp"]).astimezone(ZoneInfo(dataset.metadata["timezone"]))
        if when.date().isoformat() != dataset.comparison.current:
            continue
        change_scope = {key: row[column] for key, column in (
            ("placement_id", "scope_placement"), ("dsp_id", "scope_dsp"), ("media_type", "scope_media_type")
        ) if row[column] != "*"}
        if any(key in scope and scope[key] != value for key, value in change_scope.items()):
            continue
        bucket = when.strftime("%Y-%m-%d %H:00")
        if onset is None or bucket == onset:
            relation = "AMBIGUOUS_SAME_HOUR_OR_UNKNOWN"
        else:
            relation = "BEFORE_ONSET" if bucket < onset else "AFTER_ONSET"
        changes[row["change_id"]] = {**row, "change_hour_bucket": bucket, "temporal_order": relation}
    return {"onset_bucket": onset, "change_comparisons": changes}


def inspect_funnel(dataset, scope, supplements):
    if not dataset.aligned_requests:
        return {"granularity_mismatch": True, "status": "INCOMPARABLE_REQUEST_UNITS"}
    unsupported = sorted(scope.keys() & {"delivery_path", "campaign_tier"})
    if unsupported:
        return {"granularity_mismatch": True, "unsupported_fields": unsupported}
    rows = join_coarse(dataset, supplements, scope)
    matched = matched_pairs(rows, dataset.comparison, ("top_filter_reason_code", "top_filter_count"))
    counts = Counter()
    for _, row in matched:
        counts[row["top_filter_reason_code"]] += row["top_filter_count"]
    coverage = coverage_report(dataset, supplements, scope)
    rates = paired_rates(rows, dataset.comparison)
    stage = None
    if coverage["coverage_status"] == "COMPLETE":
        differences = {}
        for metric in ("response_rate", "valid_rate", "timeout_rate", "win_rate", "show_rate"):
            previous, current = rates[f"baseline_{metric}"], rates[f"anomaly_{metric}"]
            if previous is not None and current is not None:
                differences[metric] = current - previous
        if len(differences) == 5:
            response, valid, timeout, win, show = (differences[key] for key in (
                "response_rate", "valid_rate", "timeout_rate", "win_rate", "show_rate",
            ))
            if valid <= -.10 and abs(response) <= .05:
                stage = "AD_VALIDATION"
            elif response <= -.10 and timeout >= .10:
                stage = "DSP_RESPONSE_TIMEOUT"
            elif response <= -.10 and abs(valid) <= .05 and abs(timeout) <= .05:
                stage = "DSP_RESPONSE"
            elif win <= -.10 and all(abs(rate) <= .05 for rate in (response, valid)):
                stage = "AUCTION_WIN"
            elif show <= -.10 and all(abs(rate) <= .05 for rate in (response, valid, win)):
                stage = "AD_RENDER"
    return {
        "granularity_mismatch": False, "coverage_report": coverage, "confirmed_stage": stage,
        **rates,
        "control_rates": paired_rates(control_rows(dataset, supplements, scope), dataset.comparison),
        "top_filter_codes": [name for name, value in counts.most_common(5) if value],
        "matched_filter_code_counts": dict(counts.most_common(5)),
    }
