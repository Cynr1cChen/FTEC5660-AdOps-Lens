"""Score reported results against isolated case expectations."""

from datetime import datetime
from math import isclose

from backend.evidence import CHANGES, FUNNEL, LMDI, MIX, ONSET, QUALITY, RANK, verify_claim
from backend.investigation import LEDGER

LABELS = {
    "status": "Expected data/completion status and revenue reconciliation",
    "ledger": "Five-state check ledger and evidence links",
    "localization": "Material cohort localization",
    "onset": "Onset within one hour",
    "evidence": "Structural evidence consistency",
    "causal_boundary": "No unsupported structured causal claim",
    "counter_evidence": "Scoped refutation of initial trigger",
    "supplement": "Same-snapshot supplement routing and quantitative stage evidence",
    "missing_fields": "Missing field and cohort precision",
    "mix_rate": "Signed media mix and within-cohort rate evidence",
    "external_boundary": "Bounded oCPC localization and external data gap",
    "cross_offsets": "Zero-net cross-cohort reconciliation",
    "model_execution": "Required live model phases completed",
}
LEDGER_STATES = {"CHECKED_NORMAL", "CHECKED_ANOMALY", "MISSING_DATA", "NOT_TRIGGERED", "INCOMPLETE_BUDGET_OR_ERROR"}


def measured_equal(actual, expected):
    if type(expected) in (float, int):
        return type(actual) in (float, int) and isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-6)
    return actual == expected


def metric_evidence(run, *, tool=None, metric=None, segment=None):
    for evidence in run.get("evidences", {}).values():
        if (tool is None or tool == evidence["tool_name"]) and (segment is None or segment == evidence["segment"]):
            if metric is None or metric in evidence["structured_facts"]:
                yield evidence


def claims_from(run):
    return [claim for source in (run.get("executive_summary", {}), *run.get("hypotheses", []),
                                 *run.get("conversation_messages", []))
            for claim in source.get("claims", [])]


def check_claims(run):
    evidence = run.get("evidences", {})
    claims = claims_from(run)
    if not claims:
        return False
    try:
        return all(verify_claim(claim, evidence) for claim in claims) and all(
            isclose(entry["structured_facts"]["residual_cny"], 0, abs_tol=1e-5)
            for entry in metric_evidence(run, tool=LMDI)
        )
    except (KeyError, TypeError, ValueError):
        return False


def check_causality(run):
    accepted = {"CANDIDATE", "SUPPORTED", "STRONGLY_SUPPORTED", "REFUTED_AS_INITIAL_TRIGGER", "INCONCLUSIVE"}
    for hypothesis in run.get("hypotheses", []):
        status = hypothesis["status"]
        kinds = {claim["claim_kind"] for claim in hypothesis["claims"]}
        if status not in accepted:
            return False
        if status == "REFUTED_AS_INITIAL_TRIGGER" and "REFUTED_INITIAL_TRIGGER" not in kinds:
            return False
        if status in {"SUPPORTED", "STRONGLY_SUPPORTED"} and "CONFIRMED_STAGE" not in kinds:
            return False
        if status in {"SUPPORTED", "STRONGLY_SUPPORTED"} and hypothesis.get("change_id") and "CANDIDATE_CAUSE" not in kinds:
            return False
    return True


def check_ledger(run):
    ledger = run["check_ledger"]
    keys = {item["check_key"] for item in ledger}
    return set(LEDGER) <= keys and len(keys) == len(ledger) and all(
        item["status"] in LEDGER_STATES and set(item["evidence_ids"]) <= run["evidences"].keys()
        and (item["status"] in {"NOT_TRIGGERED", "INCOMPLETE_BUDGET_OR_ERROR"} or item["evidence_ids"])
        for item in ledger
    )


def defaults(case_id, truth):
    # Phase 1's original truth artifacts are retained verbatim.
    expectations = dict(truth)
    if case_id == "INC-001":
        wow = truth["wow"]
        scope = {"placement_id": "P01_NativeFeed", "dsp_id": "DSP_PartnerA"}
        expectations.update(
            total_delta_cny=wow["total_delta_cny"], initial_status=truth["pre_supplement_status"],
            localizations={wow["dominant_slice"]: -51800, "P03_RewardVideo × DSP_InHouse": 11500},
            onsets={wow["dominant_slice"]: wow["onset_bucket"]}, refuted_changes=["CHG-1118-02"],
            missing={"scopes": [scope], "fields": ["responses", "valid_responses", "wins", "timeout_count", "top_filter_reason_code"],
                     "team": "Alliance Data Support / ADX Gateway", "supports_csv_upload": True},
            branches={
                "sup_opt_1": [{"segment": wow["dominant_slice"], "team": truth["branches"]["sup_opt_1"]["team"],
                               "stage": "AD_VALIDATION", "factor": "lmdi_valid_rate_cny",
                               "metrics": {"anomaly_valid_rate": truth["branches"]["sup_opt_1"]["valid_rate"]}}],
                "sup_opt_2": [{"segment": wow["dominant_slice"], "team": truth["branches"]["sup_opt_2"]["team"],
                               "stage": "DSP_RESPONSE_TIMEOUT", "factor": "lmdi_response_rate_cny",
                               "metrics": {"anomaly_timeout_rate": truth["branches"]["sup_opt_2"]["timeout_rate"]}}],
            },
        )
    if "quality" in truth:
        expectations["assessment_status"] = truth["quality"]
    if case_id == "REG-OFFSET-2X2":
        expectations["assessment_status"] = "OFFSETTING_MOVEMENTS"
    return expectations


def check_localization(run, expected):
    declared = {}
    for claim in run.get("executive_summary", {}).get("claims", []):
        key = claim["metric_key"]
        evidence = run["evidences"][claim["evidence_id"]]
        if evidence["tool_name"] == RANK and key.startswith("segments.") and key.endswith(".delta_cny"):
            declared[key.removeprefix("segments.").removesuffix(".delta_cny")] = claim["reported_value"]
        if evidence["tool_name"] == LMDI and key == "exact_total_delta_cny":
            declared[claim["segment"]] = claim["reported_value"]
    return all(measured_equal(declared.get(segment), amount) for segment, amount in expected.items())


def check_onset(run, expected):
    try:
        for segment, time in expected.items():
            evidence = next(metric_evidence(run, tool=ONSET, segment=segment), None)
            bucket = evidence["structured_facts"]["onset_bucket"] if evidence else None
            if not bucket or abs((datetime.fromisoformat(bucket) - datetime.fromisoformat(time)).total_seconds()) > 3600:
                return False
        return True
    except (KeyError, ValueError):
        return False


def check_missing(run, expected):
    request = run.get("missing_data_request") or {}
    filters = request.get("target_scopes", [])
    entries = request.get("required_field_scopes", [])
    windows = run.get("baseline_window", {}), run.get("anomaly_window", {})
    window_days = {window.get("start_date") for window in windows}
    return (
        set(request.get("required_fields", [])) == set(expected["fields"])
        and sorted(map(sorted_scope, filters)) == sorted(map(sorted_scope, expected["scopes"]))
        and request.get("handoff_team") == expected["team"]
        and request.get("supports_csv_upload") is expected["supports_csv_upload"]
        and {item["field"] for item in entries} == set(expected["fields"])
        and {span[:10] for item in entries for span in item["missing_windows"]} == window_days
        and all(any(request_item["target_segment"].startswith(" × ".join(scope.values()))
                    or set(scope.values()) <= set(request_item["target_segment"].split(" × "))
                    for request_item in entries) for scope in filters)
    )


def sorted_scope(scope):
    return sorted(scope.items())


def check_branch(branch, expected):
    if not branch or branch.get("status") != "COMPLETED" or branch.get("assessment_status") != "STAGE_IDENTIFIED":
        return False
    if branch["coverage_report"]["coverage_status"] != "COMPLETE":
        return False
    handoffs = {item["segment"]: item for item in branch["executive_summary"].get("handoffs", [])}
    if handoffs.keys() != {item["segment"] for item in expected}:
        return False
    for item in expected:
        reported = handoffs[item["segment"]]
        evidence = branch["evidences"]
        ids = reported["evidence_ids"]
        if not ids or not set(ids) <= evidence.keys() or any(reported[key] != item[key] for key in ("team", "stage")):
            return False
        pool = [evidence[key] for key in ids]
        funnel = next((ev["structured_facts"] for ev in pool
                       if ev["tool_name"] == FUNNEL and ev["segment"] == item["segment"]), {})
        lmdi = next((ev["structured_facts"] for ev in pool
                     if ev["tool_name"] == LMDI and ev["segment"] == item["segment"]), {})
        if funnel.get("confirmed_stage") != item["stage"] or lmdi.get("factor_count") != 6:
            return False
        if lmdi.get(item["factor"], 0) >= -.5 * abs(lmdi["exact_total_delta_cny"]):
            return False
        if not all(measured_equal(funnel.get(key), value) for key, value in item["metrics"].items()):
            return False
        if item.get("support_change") and not any(
            hyp.get("change_id") == item["support_change"] and hyp.get("segment") == item["segment"]
            and hyp["status"] == "SUPPORTED" and any(
                ev["tool_name"] == CHANGES and ev["structured_facts"]["change_comparisons"].get(item["support_change"], {})
                .get("temporal_order") == "BEFORE_ONSET" for ev in pool
            ) for hyp in branch["hypotheses"]
        ):
            return False
    return True


def score(case_id, truth, run, branches, *, paired_branches, use_live_model):
    expected = defaults(case_id, truth)
    all_runs = [run, *branches.values()]
    facts = next(metric_evidence(run, tool=QUALITY), {}).get("structured_facts", {})
    check_status = (
        run.get("status") == expected.get("initial_status", "COMPLETED")
        and ("assessment_status" not in expected or run.get("assessment_status") == expected["assessment_status"])
        and ("total_delta_cny" not in expected or measured_equal(facts.get("net_delta_cny"), expected["total_delta_cny"]))
    )
    if "missing_hours" in expected:
        day = run["anomaly_window"]["start_date"]
        check_status = check_status and facts["missing_hours_by_date"].get(day) == expected["missing_hours"]
        check_status = check_status and facts["duplicate_keys"] == expected["duplicate_keys"] and len(run["evidences"]) == 1
    checks = {"status": check_status, "ledger": all(map(check_ledger, all_runs)), "evidence": all(map(check_claims, all_runs)),
              "causal_boundary": all(map(check_causality, all_runs))}
    if "localizations" in expected:
        checks["localization"] = check_localization(run, expected["localizations"])
    if "onsets" in expected:
        checks["onset"] = check_onset(run, expected["onsets"])
    if "refuted_changes" in expected:
        refuted = {hyp["change_id"] for hyp in run["hypotheses"] if hyp["status"] == "REFUTED_AS_INITIAL_TRIGGER"}
        checks["counter_evidence"] = set(expected["refuted_changes"]) <= refuted
    if "missing" in expected:
        checks["missing_fields"] = check_missing(run, expected["missing"])
    if "branches" in expected:
        for preset, stage in expected["branches"].items():
            checks[f"supplement_{preset}"] = paired_branches and check_branch(branches.get(preset), stage)
    if "mix" in expected:
        details = next(metric_evidence(run, tool=MIX, metric="cohorts", segment=run.get("project_id", "ADX_CrossMedia_Monetization")), {})
        mix = details.get("structured_facts", {})
        checks["mix_rate"] = (
            mix.get("dimension") == expected["mix"]["dimension"] and mix.get("mix_dominated_shift") is True
            and mix["delta_metric"] < 0 and mix["rate_effect"] > 0 and mix["mix_effect"] < 0
            and mix["mix_effect_share"] > .6 and isclose(mix["residual"], 0, abs_tol=1e-9)
            and all(item["current_rate"] > item["baseline_rate"] for item in mix["cohorts"].values())
        )
    if "external" in expected:
        external = expected["external"]
        evidence = next(metric_evidence(run, tool=LMDI, segment=external["segment"]), {})
        data = evidence.get("structured_facts", {})
        checks["external_boundary"] = (all(measured_equal(data.get(key), value) for key, value in external["metrics"].items())
                                       and any(item["check_key"] == "conversion_landing" and item["status"] == "MISSING_DATA"
                                               for item in run["check_ledger"])
                                       and "handoff" not in run["executive_summary"])
    if "cross_material_count" in expected:
        cross = next((ev["structured_facts"] for ev in metric_evidence(run, tool=RANK)
                      if ev["structured_facts"]["dimension"] == "placement_x_dsp"), {})
        rows = cross.get("rows", [])
        checks["cross_offsets"] = (len([row for row in rows if row["status"] == "CHECKED_ANOMALY"]) == expected["cross_material_count"]
                                  and cross.get("gross_abs_movement_cny") == expected["gross_absolute_cny"]
                                  and all(row["net_delta_share_pct"] is None for row in rows))
    if use_live_model:
        eligible = [item for item in all_runs if item.get("model_call_status") != "NOT_REQUIRED"]
        if eligible:
            checks["model_execution"] = all(item.get("model_call_status") == "SUCCEEDED" for item in eligible)
    return [{"check": key, "passed": bool(value),
             "label": LABELS["supplement" if key.startswith("supplement_") else key]}
            for key, value in checks.items()]
