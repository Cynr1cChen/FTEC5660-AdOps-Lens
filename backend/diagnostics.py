"""Shared deterministic evidence rules for the Agent and the fixed pipeline."""

from .evidence import CHANGES, bind_claim

STAGE_PLAYBOOK = {
    "AD_VALIDATION": ("Loss is concentrated at ad validation", "Ad_Mapping_Eng", ("valid_rate", "response_rate")),
    "DSP_RESPONSE_TIMEOUT": ("Response fell as DSP timeouts increased", "DSP_Latency_Eng", ("response_rate", "timeout_rate")),
    "DSP_RESPONSE": ("Loss is concentrated at the DSP response step", "DSP_Gateway_Eng", ("response_rate", "timeout_rate")),
    "AUCTION_WIN": ("Loss is concentrated at the auction win step", "Bid_Strategy_Eng", ("win_rate", "valid_rate")),
    "AD_RENDER": ("Loss is concentrated after the auction win", "Alliance_Rendering_Eng", ("show_rate", "win_rate")),
}

CAUSE_SIGNALS = {
    "AD_VALIDATION": {"MAPPING_CONFIG": ("ERR_SIZE_MAPPING", "ERR_DOMAIN_"), "SAFETY_POLICY": ("ERR_POLICY_",)},
    "DSP_RESPONSE": {"BUDGET_EVENT": ("ERR_BUDGET_",)},
    "AUCTION_WIN": {"BID_STRATEGY": ("ERR_BID_", "ERR_AUCTION_")},
}


def stage_result(run, funnel, factors, ordinal):
    facts = funnel["structured_facts"]
    stage = facts["confirmed_stage"]
    if stage is None:
        return None
    title, default_team, metrics = STAGE_PLAYBOOK[stage]
    confirmed = bind_claim(funnel, "confirmed_stage", f"stage_{ordinal:02d}", kind="CONFIRMED_STAGE")
    controls = facts["control_rates"]
    stable = all(controls[f"{period}_{metric}"] is not None
                 for period in ("baseline", "anomaly") for metric in metrics) and all(
        abs(controls[f"anomaly_{metric}"] - controls[f"baseline_{metric}"]) <= .05 for metric in metrics
    )
    run["hypotheses"].append({"hypothesis_id": f"hyp_stage_{ordinal}", "title": f"{title} · {funnel['segment']}",
                              "segment": funnel["segment"], "status": "STRONGLY_SUPPORTED" if stable else "SUPPORTED",
                              "next_verification": "Review the stage and affected cohorts with the handoff team.",
                              "claims": [confirmed]})
    codes = facts["top_filter_codes"]
    compatible = []
    for hypothesis in run["hypotheses"]:
        if hypothesis.get("segment") != funnel["segment"] or hypothesis["status"] != "CANDIDATE":
            continue
        category = hypothesis["category"]
        prefixes = CAUSE_SIGNALS.get(stage, {}).get(category, ())
        if prefixes and any(code.startswith(prefixes) for code in codes):
            hypothesis["status"] = "SUPPORTED"
            hypothesis["claims"].append(confirmed)
            hypothesis["next_verification"] = "The recorded change and stage evidence agree. Validate the underlying mechanism with the owner."
            compatible.append(hypothesis)
        elif category == "MAPPING_CONFIG" and stage == "DSP_RESPONSE_TIMEOUT":
            hypothesis["status"] = "INCONCLUSIVE"
            hypothesis["next_verification"] = "The observed response loss and timeout rise point upstream of validation."
    team = compatible[0]["owner_team"] if len(compatible) == 1 else default_team
    fields = ["confirmed_stage", *(f"{period}_{metric}" for metric in metrics for period in ("baseline", "anomaly"))]
    fields += [f"control_rates.anomaly_{metric}" for metric in metrics if controls[f"anomaly_{metric}"] is not None]
    ids = [funnel["evidence_id"], factors["evidence_id"]]
    ids += [claim["evidence_id"] for hypothesis in compatible for claim in hypothesis["claims"]
            if run["evidences"][claim["evidence_id"]]["tool_name"] == CHANGES]
    return {"handoff": {"team": team, "stage": stage, "segment": funnel["segment"],
                        "scope": funnel["query_params"]["scope"], "evidence_ids": list(dict.fromkeys(ids))},
            "fields": fields, "headline": f"{title}. {funnel['summary_text']} Route to {team} for verification."}
