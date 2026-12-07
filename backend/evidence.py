"""Turn scoped tool results into evidence and bind public claims to that evidence."""

from math import isclose

from data.schema import DIAGNOSTIC_DIMENSIONS, FUNNEL_KEY, PROJECT_ID

from . import tools
from .datasets import scope_grain, scope_name
from .supplements import coverage_report, missing_request

QUALITY = "check_data_quality"
LMDI = "decompose_revenue_lmdi"
RANK = "slice_and_rank_segments"
MIX = "decompose_mix_rate"
ONSET = "detect_onset_timeseries"
CHANGES = "search_change_logs"
FUNNEL = "inspect_funnel_diagnostics"
REQUEST = "emit_missing_data_request"
FILTERS = ("placement_id", "dsp_id", "media_type", "delivery_path", "campaign_tier")
MAX_TOOL_QUERIES = 24


def tool_spec(name, description, properties=None, required=()):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False,
    }}}


SCOPE = {"type": "object", "description": "Exact cohort filters. Omit for the active slice or use {} for the project.",
         "properties": {field: {"type": "string"} for field in FILTERS}, "additionalProperties": False}
DIMENSION = {"type": "string", "enum": list(DIAGNOSTIC_DIMENSIONS)}
QUALITY_SPEC = tool_spec(QUALITY, "Check completeness, comparability and significant slices before interpreting changes.")
MODEL_TOOLS = [
    QUALITY_SPEC,
    tool_spec(LMDI, "Reconcile revenue factors in CNY. A breakdown keeps newly appearing or disappearing cohorts separate.",
              {"scope": SCOPE, "dimension": DIMENSION}),
    tool_spec(RANK, "Compare mutually exclusive segments for offsets, changes and shares of gross movement.",
              {"scope": SCOPE, "dimension": DIMENSION}, ("dimension",)),
    tool_spec(MIX, "Separate mix and within-segment rate effects on eCPM or impressions per request.",
              {"scope": SCOPE, "dimension": DIMENSION, "metric": {"type": "string", "enum": ["ecpm", "ipr"]}},
              ("dimension", "metric")),
    tool_spec(ONSET, "Find the first anomalous hour and retrieve the underlying hourly series.", {"scope": SCOPE}),
    tool_spec(CHANGES, "Search matching changes and compare their hour to the observed onset.", {"scope": SCOPE}),
    tool_spec(FUNNEL, "Measure matched-window funnel rates, counts, logging coverage and comparison-cohort rates.",
              {"scope": SCOPE}),
]


def money(value):
    return f"{'+' if value > 0 else '-' if value < 0 else ''}¥{abs(value):,.2f}"


def summarize(name, facts, segment):
    if name == QUALITY:
        return (f"{facts['gate_status']}: {facts['actual_hours']}/{facts['expected_hours']} current hours, "
                f"{facts['duplicate_keys']} duplicate keys, {facts['invalid_metric_rows']} invalid metric rows.")
    if name == RANK:
        rows = facts["rows"]
        deltas = ", ".join(f"{row['segment']} {money(row['delta_cny'])}" for row in rows[:4])
        text = f"{segment}, by {facts['dimension']}: {deltas or 'no matching rows'}. Net {money(facts['net_delta_cny'])}."
        if facts["offsetting_detected"]:
            text += (f" Gains of {money(facts['positive_delta_cny'])} offset "
                     f"{facts['positive_gain_share_of_losses_pct']:.2f}% of combined losses. "
                     f"Gross absolute movement: {money(facts['gross_abs_movement_cny'])}.")
        return text
    if name == LMDI:
        contributions = [f"{key[5:-4].replace('_', ' ')} {money(value)}" for key, value in facts.items()
                         if key.startswith("lmdi_")]
        leading = (f"{segment}: revenue from {money(facts['baseline_rev_cny']).lstrip('+')} to "
                   f"{money(facts['anomaly_rev_cny']).lstrip('+')}, change {money(facts['exact_total_delta_cny'])}.")
        if contributions:
            leading += f" {facts['factor_count']}-factor LMDI: {', '.join(contributions)}. Display amounts are rounded."
        if facts["boundary_segments_exact_delta"]:
            leading += " The zero/reappearing/disappearing cohort difference is reconciled separately."
        return leading
    if name == MIX:
        if "delta_metric" not in facts:
            return f"{segment}: individual cohort rates could not be compared across both periods."
        suffix = " CNY" if facts["metric"] == "ecpm" else " pp"
        scale = 1 if facts["metric"] == "ecpm" else 100
        return (f"{segment}: {facts['metric']} mix effect {facts['mix_effect'] * scale:+.2f}{suffix}, "
                f"within-cohort rate effect {facts['rate_effect'] * scale:+.2f}{suffix}.")
    if name == ONSET:
        onset = facts["onset_bucket"]
        return f"{segment}: first anomalous hourly bucket {onset}." if onset else (
            f"{segment}: no hourly bucket meets the onset rule.")
    if name == CHANGES:
        items = []
        for key, row in facts["change_comparisons"].items():
            relation = row["temporal_order"]
            timing = {"AFTER_ONSET": "after onset, ruling it out as the initial trigger",
                      "BEFORE_ONSET": "before onset, a candidate based on timing",
                      "AMBIGUOUS_SAME_HOUR_OR_UNKNOWN": "timing is inconclusive"}[relation]
            items.append(f"{key} ({row['timestamp'][11:16]}): {row['summary']} {timing.capitalize()}.")
        return " ".join(items) if items else f"{segment}: no matching logged changes in this window."
    if name == FUNNEL:
        if facts["granularity_mismatch"]:
            return ("Request and impression counts use different counting units. Funnel rates are unavailable."
                    if facts.get("status") == "INCOMPARABLE_REQUEST_UNITS"
                    else "The funnel logs cannot be joined at the requested finer grain.")
        rates = []
        for metric in ("response_rate", "valid_rate", "timeout_rate", "win_rate", "show_rate"):
            prior, current = (facts[f"{phase}_{metric}"] for phase in ("baseline", "anomaly"))
            if prior is not None and current is not None:
                rates.append(f"{metric.replace('_', ' ')} {prior:.2%} → {current:.2%}")
        text = f"{segment}: {', '.join(rates) if rates else 'no matched rates available'}."
        if facts["coverage_report"]["coverage_status"] != "COMPLETE":
            text += " Rates cover matching supplied rows only."
        return text
    return f"Waiting for {', '.join(facts['required_fields'])} for {segment} across both dates."


class ToolSession:
    def __init__(self, dataset, run, emit=None, *, turn=None):
        self.dataset = dataset
        self.run = run
        self.emit = emit
        self.turn = turn
        self.cache = {}

    def execute(self, name, scope=None, *, dimension=None, metric=None, origin="policy"):
        scope = scope or {}
        scope = {field: scope[field] for field in FILTERS if field in scope}
        key = (name, tuple(sorted(scope.items())), dimension, metric)
        if key in self.cache:
            return self.cache[key]
        onset_key = (ONSET, key[1], None, None)
        queries = 2 if name == CHANGES and onset_key not in self.cache else 1
        if len(self.cache) + queries > MAX_TOOL_QUERIES:
            raise ValueError("Snapshot tool budget reached")
        params = {"case_id": self.run["case_id"], "compare": self.dataset.comparison.mode,
                  "scope": scope, "origin": origin}
        if dimension:
            params["dimension"] = dimension
        if metric:
            params["metric"] = metric
        if self.emit:
            self.emit("tool_called", {"tool_name": name, "query_params": params})
        info = self.run["_supplement"]
        if name == QUALITY:
            facts = tools.data_quality(self.dataset)
        elif name == LMDI:
            facts = tools.decompose_revenue(self.dataset, scope, info, dimension)
        elif name == RANK:
            facts = tools.rank_segments(self.dataset, dimension, scope)
        elif name == MIX:
            facts = tools.decompose_mix_rate(self.dataset, dimension, metric, scope)
        elif name == ONSET:
            facts = tools.detect_onset(self.dataset, scope)
        elif name == CHANGES:
            onset = self.execute(ONSET, scope, origin=origin)["structured_facts"]["onset_bucket"]
            params["onset_bucket"] = onset
            facts = tools.compare_changes(self.dataset, scope, onset)
        elif name == FUNNEL:
            facts = tools.inspect_funnel(self.dataset, scope, info)
        elif name == REQUEST:
            coverage = coverage_report(self.dataset, info, scope) if metric != "conversion" else None
            facts = missing_request(self.dataset, scope, coverage)
        else:
            raise ValueError("Unknown tool")
        grain = scope_grain(scope)
        if name == ONSET:
            grain = "hour × " + grain
        elif dimension:
            grain = " × ".join(dict.fromkeys((*scope, *DIAGNOSTIC_DIMENSIONS[dimension])))
        elif name in (FUNNEL, REQUEST):
            grain = " × ".join(FUNNEL_KEY)
        segment = scope_name(scope) if scope else PROJECT_ID
        evidence_id = (f"ev_{self.turn}_{len(self.cache) + 1:02d}" if self.turn
                       else f"ev_{len(self.run['evidences']) + 1:02d}")
        evidence = {
            "evidence_id": evidence_id, "snapshot_id": self.run["snapshot_id"], "tool_name": name,
            "window": self.dataset.comparison.label, "grain": grain, "segment": segment,
            "query_params": params, "structured_facts": facts, "summary_text": summarize(name, facts, segment),
        }
        self.cache[key] = self.run["evidences"][evidence_id] = evidence
        if self.emit:
            self.emit("tool_result", {"evidence_id": evidence_id, "tool_name": name, "summary": evidence["summary_text"]})
        return evidence

    def dispatch(self, name, args, default_scope):
        specs = MODEL_TOOLS if self.run.get("data_gate") not in {"DATA_INCOMPLETE", "INCOMPARABLE_WINDOW"} else [QUALITY_SPEC]
        spec = next((item["function"]["parameters"] for item in specs if item["function"]["name"] == name), None)
        if not spec or not isinstance(args, dict) or args.keys() - spec["properties"].keys() or set(spec["required"]) - args.keys():
            raise ValueError("Unsupported tool or arguments for this snapshot")
        scope = args.get("scope", default_scope) if name != QUALITY else {}
        if not isinstance(scope, dict) or scope.keys() - set(FILTERS) or any(
            not isinstance(value, str) or not value or len(value) > 120 for value in scope.values()
        ):
            raise ValueError("Use exact cohort filter values from the current data")
        dimension, metric = args.get("dimension"), args.get("metric")
        if (name in (RANK, MIX) or "dimension" in args) and (not isinstance(dimension, str) or dimension not in DIAGNOSTIC_DIMENSIONS):
            raise ValueError("Unsupported breakdown dimension")
        if name == MIX and metric not in ("ecpm", "ipr"):
            raise ValueError("Use ecpm or ipr")
        if scope and not self.dataset.grouped(scope=scope):
            raise ValueError("No cohort with those filters exists in this comparison")
        return self.execute(name, scope, dimension=dimension, metric=metric, origin="model")


def lookup_metric(evidence, metric_key):
    facts = evidence["structured_facts"]
    if metric_key in facts:
        return facts[metric_key]
    for field in metric_key.split("."):
        if not isinstance(facts, dict) or field not in facts:
            raise KeyError(metric_key)
        facts = facts[field]
    return facts


def bind_claim(evidence, key, prefix, kind="OBSERVED_METRIC", change_id=None):
    claim = {field: evidence[field] for field in ("evidence_id", "window", "grain", "segment")}
    claim.update(claim_id=prefix, claim_kind=kind, metric_key=key, reported_value=lookup_metric(evidence, key))
    if change_id:
        claim.update(change_id=change_id, compared_against_onset_bucket=evidence["structured_facts"]["onset_bucket"])
    return claim


def verify_claim(claim, evidences):
    evidence = evidences[claim["evidence_id"]]
    for field in ("window", "grain", "segment"):
        if claim[field] != evidence[field]:
            return False
    if claim["reported_value"] != lookup_metric(evidence, claim["metric_key"]):
        return False
    kind = claim["claim_kind"]
    if kind == "CONFIRMED_STAGE":
        return (evidence["tool_name"] == FUNNEL and
                evidence["structured_facts"]["coverage_report"]["coverage_status"] == "COMPLETE"
                and claim["metric_key"] == "confirmed_stage" and claim["reported_value"] is not None)
    if kind in {"CANDIDATE_CAUSE", "REFUTED_INITIAL_TRIGGER"} and "change_id" in claim:
        relation = "AFTER_ONSET" if kind == "REFUTED_INITIAL_TRIGGER" else "BEFORE_ONSET"
        expected_key = f"change_comparisons.{claim['change_id']}.temporal_order"
        return (evidence["tool_name"] == CHANGES and claim["metric_key"] == expected_key
                and claim["reported_value"] == relation and claim["compared_against_onset_bucket"] is not None
                and claim["compared_against_onset_bucket"] == evidence["structured_facts"]["onset_bucket"])
    return kind == "OBSERVED_METRIC"


def validate_snapshot_claims(run):
    groups = [run["executive_summary"], *run["hypotheses"], *run["conversation_messages"]]
    if any(not verify_claim(claim, run["evidences"]) for item in groups for claim in item.get("claims", [])):
        raise ValueError("Unbound or invalid claim in investigation snapshot")
    for evidence in run["evidences"].values():
        facts = evidence["structured_facts"]
        if evidence["tool_name"] == LMDI and not isclose(facts["residual_cny"], 0, abs_tol=1e-5):
            raise ValueError("LMDI does not reconcile")
