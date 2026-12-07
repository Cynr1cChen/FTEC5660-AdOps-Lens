"""Generate the Phase 1 CSVs and separate evaluation ground truth."""

import argparse
import csv
import json
from datetime import date
from pathlib import Path

from data.schema import (
    BASE_KEY,
    BASE_METRICS,
    CHANGE_FIELDS,
    FUNNEL_KEY,
    PROJECT_ID,
    SUPPLEMENT_FIELDS,
)

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "2026-11-11"
ANOMALY_DATE = "2026-11-18"
NATIVE = "P01_NativeFeed"
SPLASH = "P02_Splash"
REWARDED = "P03_RewardVideo"
PARTNER = "DSP_PartnerA"
IN_HOUSE = "DSP_InHouse"
MEDIA = ("Utility_App", "QuickApp", "CasualGame")
HOURS = (5, 5, 5, 5, 5, 5, 5, 5, 5, 11, 11, 12, 12, 11, 11, 10, 10, 10, 11, 12, 12, 11, 9, 7)
SEGMENTS = (
    (NATIVE, PARTNER, (45_000, 36_000, 4_000), 10_000_000, 5_508_000),
    (NATIVE, IN_HOUSE, (30_000, 12_000, 3_000), 6_000_000, 3_650_000),
    (SPLASH, PARTNER, (18_000, 11_000, 31_000), 6_000_000, 3_540_000),
    (SPLASH, IN_HOUSE, (2_000, 1_000, 2_000), 1_000_000, 420_000),
    (REWARDED, IN_HOUSE, (45_000, 10_000, 10_000), 8_000_000, 4_336_324),
)


def distribute(total, weights):
    """Allocate integer counts or cents, with exact conservation."""
    denominator = sum(weights)
    if total < 0 or (total and not denominator):
        raise ValueError("The weighted allocation requires nonnegative feasible inputs")
    if not total:
        return [0] * len(weights)
    allocations = []
    cursor = allocated = 0
    for weight in weights:
        cursor += weight
        target = total * cursor // denominator
        allocations.append(target - allocated)
        allocated = target
    return allocations


def traffic_rows(day, placement, dsp, revenues, requests, impressions, *, stable_prefix=()):
    # Position each metric at the same hourly and media grain before rendering.
    locations = [(hour, medium) for hour in range(24) for medium in MEDIA]
    prior = list(stable_prefix)
    active = locations[len(prior):]
    prior_req = sum(row["requests"] for row in prior)
    prior_imp = sum(row["impressions"] for row in prior)
    slot_weights = [HOURS[hour] * revenues[MEDIA.index(medium)] for hour, medium in active]
    impressions_by_slot = distribute(impressions - prior_imp, slot_weights)
    extra_requests = distribute(requests - prior_req - sum(impressions_by_slot), slot_weights)
    money_by_medium = {
        medium: iter(distribute(
            amount * 100 - sum(row["revenue_cents"] for row in prior if row["media_type"] == medium),
            [HOURS[hour] for hour, key in active if key == medium],
        ))
        for medium, amount in zip(MEDIA, revenues, strict=True)
    }
    return [{**row, "date": day} for row in prior] + [
        {
            "date": day, "hour": hour, "project_id": PROJECT_ID, "placement_id": placement,
            "dsp_id": dsp, "media_type": medium, "delivery_path": "OpenRTB", "campaign_tier": "Standard",
            "requests": impr + extra, "impressions": impr, "clicks": impr // 50,
            "revenue_cents": next(money_by_medium[medium]),
        }
        for (hour, medium), impr, extra in zip(active, impressions_by_slot, extra_requests, strict=True)
    ]


def cohort_rows(day, scope, *, revenue_cents, requests, impressions, clicks=None, stable_prefix=()):
    """Allocate a cohort's independent volume and unit price, preserving a known prefix if supplied."""
    prefix = [{**row, "date": day} for row in stable_prefix]
    weights = HOURS[len(prefix):]
    target_clicks = impressions // 50 if clicks is None else clicks
    allocated_impressions = distribute(impressions - sum(row["impressions"] for row in prefix), weights)
    remaining_requests = requests - sum(row["requests"] for row in prefix) - sum(allocated_impressions)
    allocated_requests = distribute(remaining_requests, weights)
    allocated_clicks = distribute(target_clicks - sum(row["clicks"] for row in prefix), allocated_impressions)
    allocated_revenue = distribute(revenue_cents - sum(row["revenue_cents"] for row in prefix), allocated_impressions)
    fields = {"project_id": PROJECT_ID, "delivery_path": "OpenRTB", "campaign_tier": "Standard", **scope}
    return prefix + [
        {"date": day, "hour": hour, **fields, "requests": count + extra, "impressions": count,
         "clicks": clicked, "revenue_cents": cents}
        for hour, (count, extra, clicked, cents) in enumerate(zip(
            allocated_impressions, allocated_requests, allocated_clicks, allocated_revenue, strict=True
        ), len(prefix))
    ]


def write_mix_case(output):
    baseline, current = "2026-11-13", "2026-11-20"
    rows = []
    for medium, (old_volume, new_volume, old_price, new_price) in zip(MEDIA, (
        (4_800_000, 1_800_000, 3200, 3300), (2_000_000, 2_250_000, 1600, 1650),
        (1_200_000, 4_950_000, 800, 825),
    ), strict=True):
        for day, volume, price_cents in ((baseline, old_volume, old_price), (current, new_volume, new_price)):
            rows.extend(cohort_rows(day, {"placement_id": NATIVE, "dsp_id": PARTNER, "media_type": medium},
                                    revenue_cents=volume * price_cents // 1000,
                                    requests=2 * volume, impressions=volume))
    old_total = sum(row["revenue_cents"] for row in rows if row["date"] == baseline)
    new_total = sum(row["revenue_cents"] for row in rows if row["date"] == current)
    return write_case(output, {"assessment_status": "MIX_DOMINATED_SHIFT", "total_delta_cny": (new_total - old_total) / 100,
                              "mix": {"dimension": "media_type", "negative_mix_positive_rate": True}},
                      "INC-004", baseline, current, rows)


def add_funnel(rows, counts, *, prefix=(), filter_codes=()):
    """Allocate each upstream stage within the previous stage's available capacity."""
    filled = [{**row} for row in rows]
    split = len(prefix)
    for row, previous in zip(filled[:split], prefix, strict=True):
        row.update({key: previous[key] for key in SUPPLEMENT_FIELDS})
    tail = filled[split:]
    for field, lower, upper, total in (
        ("wins", "impressions", "requests", counts[0]),
        ("valid_responses", "wins", "requests", counts[1]),
        ("responses", "valid_responses", "requests", counts[2]),
    ):
        minimum = sum(row[lower] for row in tail)
        remaining = total - sum(row[field] for row in filled[:split]) - minimum
        capacities = [row[upper] - row[lower] for row in tail]
        assert 0 <= remaining <= sum(capacities), (field, remaining, sum(capacities))
        for row, extra in zip(tail, distribute(remaining, capacities), strict=True):
            row[field] = row[lower] + extra
    available = [row["requests"] - row["responses"] for row in tail]
    remaining = counts[3] - sum(row["timeout_count"] for row in filled[:split])
    assert 0 <= remaining <= sum(available)
    for idx, (row, timeouts) in enumerate(zip(tail, distribute(remaining, available), strict=True)):
        filtered = row["responses"] - row["valid_responses"]
        row["timeout_count"] = timeouts
        row["top_filter_reason_code"] = filter_codes[idx % len(filter_codes)] if filter_codes else "OTHER"
        row["top_filter_count"] = timeouts if row["top_filter_reason_code"] == "ERR_DSP_TIMEOUT" else filtered // 2
    return filled


def stable_funnel(rows):
    requests = sum(row["requests"] for row in rows)
    responses = requests * 85 // 100
    valid = responses * 90 // 100
    wins = max(valid * 8 // 10, sum(row["impressions"] for row in rows))
    return add_funnel(rows, (wins, valid, responses, requests * 6 // 100))


def canary_rows():
    baseline, current, previous, first_upload, second_upload = [], [], [], [], []
    previous_revenues = (
        (43_800, 35_300, 3_900), (29_300, 11_700, 2_900), (17_600, 10_700, 30_300),
        (2_000, 1_000, 2_000), (43_800, 9_700, 9_800),
    )
    for index, (placement, dsp, amounts, req, impr) in enumerate(SEGMENTS):
        initial = traffic_rows(BASELINE, placement, dsp, amounts, req, impr)
        baseline.extend(initial)
        previous.extend(traffic_rows("2026-11-17", placement, dsp, previous_revenues[index], req, impr))
        if index == 0:
            base_logs = add_funnel(initial, (6_120_000, 7_650_000, 8_500_000, 600_000))
            leading = initial[:9 * len(MEDIA)]
            incident = traffic_rows(
                ANOMALY_DATE, placement, dsp, (17_200, 12_000, 4_000), 10_050_000, 2_173_676,
                stable_prefix=leading,
            )
            before = base_logs[:len(leading)]
            filter_logs = add_funnel(
                incident, (2_415_196, 3_057_210, 8_492_250, 613_050), prefix=before,
                filter_codes=("ERR_DOMAIN_NOT_WHITELISTED", "ERR_SIZE_MAPPING_MISMATCH"),
            )
            timeout_logs = add_funnel(
                incident, (2_415_196, 3_158_715, 3_517_500, 5_829_000), prefix=before,
                filter_codes=("ERR_DSP_TIMEOUT",),
            )
            current.extend(incident)
            first_upload.extend(base_logs + filter_logs)
            second_upload.extend(base_logs + timeout_logs)
        else:
            revised = (*amounts[:2], amounts[2] + 11_500) if placement == REWARDED else amounts
            current_rows = traffic_rows(ANOMALY_DATE, placement, dsp, revised, req, impr)
            current.extend(current_rows)
            if placement == NATIVE:
                logs = stable_funnel(initial) + stable_funnel(current_rows)
                first_upload.extend(logs)
                second_upload.extend(logs)
    return baseline, current, previous, first_upload, second_upload


def window(day):
    return {"start_date": day, "end_date": day, "label": date.fromisoformat(day).strftime("%Y-%m-%d (%a)")}


def change(change_id, when, placement, dsp, category, summary, team):
    return dict(zip(CHANGE_FIELDS, (
        change_id, when, placement, dsp, "*", category, summary, "UNKNOWN", team,
    ), strict=True))


def write_csv(path, columns, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_case(output, truth, case_id, baseline, current, rows, *, changes=(), uploads=(), previous=None, incomplete=False):
    case_dir = output / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    comparisons = {"wow": window(baseline)}
    if previous:
        comparisons["dod"] = window(previous)
    metadata = {
        "case_id": case_id, "project_id": PROJECT_ID,
        "revenue_metric_name": "estimated_revenue_cny", "revenue_definition": "Estimated advertising revenue, CNY.",
        "request_counting_unit": "single_route_routed_requests", "currency": "CNY", "timezone": "Asia/Hong_Kong",
        "baseline_window": comparisons["wow"], "anomaly_window": window(current),
        "comparison_windows": comparisons, "compare_mode_used": "wow",
        "normal_variance_band_pct": 4.2, "table_freshness_status": "DATA_INCOMPLETE" if incomplete else "COMPLETE",
        "expected_hours_per_day": 24, "fanout_1_to_n_dsp": False, "available_optional_fields": [],
        "known_data_caveats": "Synthetic data for a read-only advertising revenue investigation.",
        "preset_supplements": [preset for preset, _ in uploads],
    }
    # The only public first-round rows are these projected hourly measurements.
    write_csv(
        case_dir / "metrics_hourly.csv", (*BASE_KEY, *BASE_METRICS),
        ({**row, "estimated_revenue_cny": f"{row['revenue_cents'] // 100}.{row['revenue_cents'] % 100:02d}"} for row in rows),
    )
    write_csv(case_dir / "change_logs.csv", CHANGE_FIELDS, changes)
    for preset, logs in uploads:
        write_csv(case_dir / f"{preset}.csv", (*FUNNEL_KEY, *SUPPLEMENT_FIELDS), logs)
    (case_dir / "data_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return case_id, truth


def generate(output=ROOT / "data/cases", truth_dir=ROOT / "eval/ground_truth"):
    baseline, anomaly, previous, option_one, option_two = canary_rows()
    changes = [
        change("CHG-1118-01", "2026-11-18T08:30:00+08:00", NATIVE, PARTNER, "MAPPING_CONFIG",
               "Creative size mapping and tracking-domain allowlist were updated.", "Ad_Mapping_Eng"),
        change("CHG-1118-02", "2026-11-18T14:00:00+08:00", NATIVE, "*", "TRAFFIC_CONTROL",
               "smartDrop request threshold was tightened by 10%.", "Traffic_Control_Eng"),
    ]
    definitions = dict([write_case(
        output, {
            "wow": {"total_delta_cny": -40_300, "dominant_slice": f"{NATIVE} × {PARTNER}", "onset_bucket": "2026-11-18 09:00"},
            "pre_supplement_status": "AWAITING_SUPPLEMENT",
            "branches": {"sup_opt_1": {"team": "Ad_Mapping_Eng", "valid_rate": 0.36},
                         "sup_opt_2": {"team": "DSP_Latency_Eng", "timeout_rate": 0.58}},
        }, "INC-001", BASELINE, ANOMALY_DATE, baseline + anomaly + previous, changes=changes,
        uploads=(("sup_opt_1", option_one), ("sup_opt_2", option_two)), previous="2026-11-17",
    )])
    lag_baseline = [{**row, "date": "2026-11-12"} for row in baseline]
    lag = [{**row, "date": "2026-11-19"} for row in baseline if row["hour"] < 18]
    definitions.update([write_case(
        output, {"quality": "DATA_INCOMPLETE", "missing_hours": list(range(18, 24)), "duplicate_keys": 1},
        "INC-002", "2026-11-12", "2026-11-19", lag_baseline + lag + [lag[14]], incomplete=True,
    )])
    normal_baseline = [{**row, "date": "2026-11-10"} for row in baseline]
    definitions.update([write_case(
        output, {"quality": "WITHIN_NORMAL_BAND", "total_delta_cny": -6_200},
        "INC-003", "2026-11-10", "2026-11-17", normal_baseline + previous,
    )])

    cross = []
    for day, amounts in (("2026-11-09", (50_000,) * 4), ("2026-11-16", (30_000, 70_000, 70_000, 30_000))):
        pairs = ((NATIVE, PARTNER), (NATIVE, IN_HOUSE), (SPLASH, PARTNER), (SPLASH, IN_HOUSE))
        for (placement, dsp), amount in zip(pairs, amounts, strict=True):
            cross.extend(traffic_rows(day, placement, dsp, (amount, 0, 0), 4_000_000, 2_000_000))
    definitions.update([write_case(
        output, {"total_delta_cny": 0, "cross_material_count": 4, "gross_absolute_cny": 80_000},
        "REG-OFFSET-2X2", "2026-11-09", "2026-11-16", cross,
    )])
    definitions.update([write_mix_case(output)])
    truth_dir.mkdir(parents=True, exist_ok=True)
    for case_id, truth in definitions.items():
        (truth_dir / f"{case_id}.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")
    return list(definitions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data/cases")
    parser.add_argument("--truth-dir", type=Path, default=ROOT / "eval/ground_truth")
    parser.add_argument("--heldout", action="store_true", help="Also write the frozen held-out set after verifying the rules lock.")
    args = parser.parse_args()
    generated = generate(args.output, args.truth_dir)
    if args.heldout:
        from data.generate_heldout import generate_heldout

        generated.extend(generate_heldout(args.output, args.truth_dir))
    print("Generated:", ", ".join(generated))
