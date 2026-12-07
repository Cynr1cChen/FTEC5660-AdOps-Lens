"""Generate the held-out hourly corpora after the diagnostic and scoring code is locked."""

import json
from dataclasses import dataclass, replace

from eval.freeze import verify_rules

from .generate_cases import IN_HOUSE, NATIVE, PARTNER, REWARDED, SPLASH, add_funnel, change, cohort_rows, write_case

FUNNEL_FIELDS = ["responses", "valid_responses", "wins", "timeout_count", "top_filter_reason_code"]
FUNNEL_TEAM = "Alliance Data Support / ADX Gateway"


@dataclass(frozen=True)
class Rates:
    response: int = 850
    valid: int = 900
    win: int = 800
    show: int = 750
    timeout: int = 60

    def counts(self, requests):
        responses = requests * self.response // 1000
        valid = responses * self.valid // 1000
        wins = valid * self.win // 1000
        return (wins, valid, responses, requests * self.timeout // 1000), wins * self.show // 1000


@dataclass(frozen=True)
class Cohort:
    placement: str
    dsp: str
    medium: str
    tier: str = "Standard"

    @property
    def scope(self):
        return {"placement_id": self.placement, "dsp_id": self.dsp}

    @property
    def filters(self):
        return {**self.scope, "media_type": self.medium, "campaign_tier": self.tier}

    @property
    def label(self):
        return " × ".join(self.scope.values())

    def control(self):
        return replace(self, dsp=IN_HOUSE if self.dsp == PARTNER else PARTNER)


@dataclass
class Observations:
    base: list
    current: list
    cohort: Cohort

    @property
    def rows(self):
        return self.base + self.current

    @property
    def delta(self):
        totals = [sum(row["revenue_cents"] for row in period) for period in (self.base, self.current)]
        return (totals[1] - totals[0]) / 100


def traffic(days, cohort, requests, ecpm, counts, onset=0, reason="OTHER"):
    periods = []
    for index, day in enumerate(days):
        count, impressions = counts[index].counts(requests)
        prefix = periods[0][:onset] if index else []
        rows = cohort_rows(day, cohort.filters, revenue_cents=impressions * ecpm // 1000,
                           requests=requests, impressions=impressions, stable_prefix=prefix)
        logs = add_funnel(rows, count, prefix=prefix, filter_codes=(reason,) if index else ())
        if index:
            for row in logs[onset:]:
                if reason.startswith("ERR_BID_"):
                    row["top_filter_count"] = (row["valid_responses"] - row["wins"]) // 2
                elif reason.startswith("ERR_BUDGET_"):
                    row["top_filter_count"] = max(0, row["requests"] - row["responses"] - row["timeout_count"]) // 2
        periods.append(logs)
    return Observations(*periods, cohort)


def stable(days, cohort, requests=2_000_000, price=2500):
    normal = Rates()
    return traffic(days, cohort, requests, price, (normal, normal))


def measured_rate(rows, numerator, denominator):
    return sum(row[numerator] for row in rows) / sum(row[denominator] for row in rows)


def stage(observation, stage_name, team, factor, change_id, **metric_columns):
    return {
        "segment": observation.cohort.label, "stage": stage_name, "team": team, "factor": factor,
        "support_change": change_id,
        "metrics": {key: measured_rate(observation.current if key.startswith("anomaly_") else observation.base, *columns)
                    for key, columns in metric_columns.items()},
    }


def funnel_truth(affected, onsets, requirements, refuted=(), extra_localizations=None):
    localizations = {item.cohort.label: item.delta for item in affected}
    return {
        "initial_status": "AWAITING_SUPPLEMENT", "assessment_status": "STAGE_UNRESOLVED",
        "total_delta_cny": round(sum(localizations.values()), 2),
        "localizations": {**localizations, **(extra_localizations or {})},
        "onsets": {item.cohort.label: f"{item.current[0]['date']} {hour:02d}:00"
                   for item, hour in zip(affected, onsets, strict=True)},
        "missing": {"scopes": [item.cohort.scope for item in affected], "fields": FUNNEL_FIELDS,
                    "team": FUNNEL_TEAM, "supports_csv_upload": True},
        "refuted_changes": list(refuted), "branches": {"sup_opt_1": requirements},
    }


def export_funnel(output, truth, case_id, days, groups, changes):
    rows = [row for group in groups for row in group.rows]
    return write_case(output, truth, case_id, *days, rows, changes=changes, uploads=(("sup_opt_1", rows),))


def write_005(output):
    days = ("2026-11-16", "2026-11-23")
    scope = Cohort(SPLASH, PARTNER, "Utility_App", "Perf_Finance")
    baseline = Rates()
    onset = 7
    affected = traffic(days, scope, 6_000_000, 3000, (baseline, replace(baseline, valid=450)),
                       onset, reason="ERR_POLICY_FINANCE_REVIEW")
    controls = [stable(days, replace(scope.control(), tier="Perf_General")),
                stable(days, Cohort(NATIVE, IN_HOUSE, "QuickApp"), 3_000_000, 2000)]
    primary, decoy = "CHG-1123-01", "CHG-1123-02"
    changes = [
        change(primary, f"{days[1]}T06:30:00+08:00", scope.placement, scope.dsp, "SAFETY_POLICY",
               "The scheduled review rules for finance creatives were released.", "Ad_Safety_Eng"),
        change(decoy, f"{days[1]}T13:00:00+08:00", scope.placement, scope.dsp, "BID_STRATEGY",
               "A reserve-price experiment began on the affected placement.", "Bid_Strategy_Eng"),
    ]
    result = stage(affected, "AD_VALIDATION", "Ad_Safety_Eng", "lmdi_valid_rate_cny", primary,
                   baseline_response_rate=("responses", "requests"), anomaly_response_rate=("responses", "requests"),
                   anomaly_valid_rate=("valid_responses", "responses"))
    truth = funnel_truth([affected], [onset], [result], [decoy], {scope.tier: affected.delta})
    return export_funnel(output, truth, "INC-005", days, [affected, *controls], changes)


def write_006(output, *, variant=False):
    if variant:
        days, hours = ("2026-11-20", "2026-11-27"), (12, 7)
        auction = Cohort(SPLASH, IN_HOUSE, "QuickApp")
        demand = Cohort(REWARDED, PARTNER, "Utility_App", "Brand_GD")
        auction_rate, demand_rate = 570, 460
    else:
        days, hours = ("2026-11-17", "2026-11-24"), (8, 13)
        auction = Cohort(SPLASH, PARTNER, "Utility_App")
        demand = Cohort(REWARDED, IN_HOUSE, "CasualGame", "Brand_GD")
        auction_rate, demand_rate = 500, 500
    normal_auction, normal_demand = Rates(), Rates(response=840, timeout=50)
    bid = traffic(days, auction, 7_000_000, 3200, (normal_auction, replace(normal_auction, win=auction_rate)),
                  hours[0], "ERR_BID_RESERVE_RULE")
    budget = traffic(days, demand, 5_000_000, 3600, (normal_demand, replace(normal_demand, response=demand_rate)),
                     hours[1], "ERR_BUDGET_EXHAUSTED")
    short_date = days[1][5:].replace("-", "")
    bid_log, budget_log = f"CHG-{short_date}-01", f"CHG-{short_date}-02"
    changes = [
        change(bid_log, f"{days[1]}T{hours[0] - 1:02d}:30:00+08:00", auction.placement, auction.dsp, "BID_STRATEGY",
               "An auction bidding experiment was rolled back to its previous reservation rules.", "Bid_Strategy_Eng"),
        change(budget_log, f"{days[1]}T{hours[1] - 1:02d}:30:00+08:00", demand.placement, demand.dsp, "BUDGET_EVENT",
               "A large guaranteed campaign allocation reached its scheduled end.", "Demand_Budget_Eng"),
    ]
    outcomes = [
        stage(bid, "AUCTION_WIN", "Bid_Strategy_Eng", "lmdi_win_rate_cny", bid_log,
              anomaly_win_rate=("wins", "valid_responses"), anomaly_valid_rate=("valid_responses", "responses")),
        stage(budget, "DSP_RESPONSE", "Demand_Budget_Eng", "lmdi_response_rate_cny", budget_log,
              anomaly_response_rate=("responses", "requests"), anomaly_timeout_rate=("timeout_count", "requests")),
    ]
    truth = funnel_truth([bid, budget], hours, outcomes)
    controls = [stable(days, auction.control()), stable(days, demand.control(), price=2800)]
    return export_funnel(output, truth, "INC-006", days, [bid, budget, *controls], changes)


def write_007(output):
    days, onset = ("2026-11-18", "2026-11-25"), 10
    cohort = Cohort(NATIVE, PARTNER, "QuickApp", "Perf_oCPC")
    volumes = {"requests": 6_000_000, "impressions": 2_800_000, "clicks": 56_000}
    before = cohort_rows(days[0], cohort.filters, revenue_cents=volumes["impressions"] * 3000 // 1000, **volumes)
    after = cohort_rows(days[1], cohort.filters, revenue_cents=volumes["impressions"] * 1500 // 1000,
                        stable_prefix=before[:onset], **volumes)
    observation = Observations(before, after, cohort)
    peers = [stable(days, replace(cohort, tier="Standard"), price=1800),
             stable(days, Cohort(REWARDED, IN_HOUSE, "CasualGame"), price=2800)]
    perf_label = f"{cohort.label} × {cohort.tier}"
    truth = {
        "assessment_status": "EXTERNAL_EVIDENCE_REQUIRED", "total_delta_cny": observation.delta,
        "localizations": {cohort.label: observation.delta, perf_label: observation.delta},
        "onsets": {cohort.label: f"{days[1]} {onset:02d}:00"},
        "external": {"segment": perf_label, "metrics": {"ecpm_delta_pct": -50, "clicks_delta_pct": 0, "current_conversions": None}},
        "missing": {"scopes": [{**cohort.scope, "campaign_tier": cohort.tier}],
                    "fields": ["conversions", "landing_page_probe_status"], "team": "Performance_Ads_Analytics / Landing_Page_Ops",
                    "supports_csv_upload": False},
    }
    return write_case(output, truth, "INC-007", *days, observation.rows + [row for peer in peers for row in peer.rows])


def generate_heldout(output, truth_dir):
    verify_rules()
    variant_cases = truth_dir.parent / "heldout" / "variant_01"
    variant_truth = truth_dir / "variant_01"
    canonical = [write_005(output), write_006(output), write_007(output)]
    variant = write_006(variant_cases, variant=True)
    for rows, path in ((canonical, truth_dir), ([variant], variant_truth)):
        path.mkdir(parents=True, exist_ok=True)
        for case_id, truth in rows:
            (path / f"{case_id}.json").write_text(json.dumps(truth, indent=2) + "\n", encoding="utf-8")
    return [case_id for case_id, _ in canonical] + [f"{variant[0]} (variant_01)"]
