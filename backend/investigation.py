"""Run the mandatory investigation, immutable supplement branches and follow-up turns."""

import hashlib
import logging
import re
from copy import deepcopy
from time import monotonic
from uuid import uuid4

from data.schema import DIMENSIONS

from .agent import ModelResult, ask_model, grounded_reply
from .datasets import Dataset, case_directory
from .diagnostics import stage_result
from .evidence import (
    CHANGES, FUNNEL, LMDI, MAX_TOOL_QUERIES, MIX, ONSET, QUALITY, RANK, REQUEST,
    ToolSession, bind_claim, money, validate_snapshot_claims,
)
from .store import TERMINAL
from .supplements import SupplementError, combined_coverage, merge_supplements, missing_request, read_supplement
from .tools import pct_change, ratio

LOG = logging.getLogger(__name__)
LEDGER = {
    "data_quality_and_core_scan": "Data quality and 3+1 core scan",
    "placement_dsp_reconciliation": "Placement and DSP reconciliation",
    "lmdi_funnel": "Revenue factor decomposition",
    "mix_rate": "Mix and within-cohort rate effects",
    "change_correlation": "Hourly onset and logged changes",
    "mid_funnel_logs": "Mid-funnel logs",
    "conversion_landing": "Landing page and conversion path",
}
BLOCKING_GATES = {"DATA_INCOMPLETE", "INCOMPARABLE_WINDOW"}


class InvestigationConflict(ValueError):
    pass


def initial_ledger():
    return [{"check_key": key, "label": label, "status": "NOT_TRIGGERED", "evidence_ids": []}
            for key, label in LEDGER.items()]


def ledger_item(run, key, status, evidences=()):
    item = next(item for item in run["check_ledger"] if item["check_key"] == key)
    item.update(status=status, evidence_ids=[evidence["evidence_id"] for evidence in evidences])
    return item


def run_summary(run, text, bindings, **numbers):
    claims = [bind_claim(evidence, key, f"summary_{i:02d}", **options)
              for i, (evidence, key, options) in enumerate(bindings, 1)]
    run["executive_summary"] = {"headline": text, "claims": claims, **numbers}


def observed(evidence, key):
    return evidence, key, {}


def change_hypotheses(evidence):
    facts = evidence["structured_facts"]
    hypotheses = []
    for number, (change_id, item) in enumerate(facts["change_comparisons"].items(), 1):
        relation = item["temporal_order"]
        status, field, detail = {
            "AFTER_ONSET": ("REFUTED_AS_INITIAL_TRIGGER", "refutation_reason",
                            f"The change was logged after the anomalous {facts['onset_bucket']} hourly bucket."),
            "BEFORE_ONSET": ("CANDIDATE", "next_verification",
                             "Compare the affected stage and a matching control cohort. Timing alone leaves the cause open."),
            "AMBIGUOUS_SAME_HOUR_OR_UNKNOWN": ("INCONCLUSIVE", "next_verification",
                                               "Use more precise onset and rollout times to establish ordering."),
        }[relation]
        kind = {"AFTER_ONSET": "REFUTED_INITIAL_TRIGGER", "BEFORE_ONSET": "CANDIDATE_CAUSE"}.get(relation)
        anchor = f"{evidence['evidence_id']}_{number:02d}"
        claim = bind_claim(evidence, f"change_comparisons.{change_id}.temporal_order", f"change_{anchor}",
                           kind=kind or "OBSERVED_METRIC", change_id=change_id if kind else None)
        hypotheses.append({"hypothesis_id": f"hyp_{anchor}", "change_id": change_id,
                           "segment": evidence["segment"], "owner_team": item["owner_team"],
                           "category": item["category"], "title": f"{change_id} · {item['summary']}",
                           "status": status, field: detail, "claims": [claim]})
    return hypotheses


def public_ack(run, *, supplements=False, deduplicated=False):
    keys = ("run_id", "parent_run_id", "snapshot_version", "status")
    if supplements:
        keys += ("carried_forward_from_run_id", "coverage_report", "supplement_sha256")
    result = {key: run[key] for key in keys}
    if supplements:
        result["deduplicated"] = deduplicated
    return result


def funnel_scopes(run):
    return run.get("_funnel_scopes") or [run["_stage_scope"]]


def missing_funnel(run, session, update, scope_count):
    scopes = funnel_scopes(run)
    coverage = run["coverage_report"]
    reports = coverage.get("per_scope", [coverage])
    evidences = [session.execute(REQUEST, scope) for scope, report in zip(scopes, reports, strict=True)
                 if report["coverage_status"] != "COMPLETE"]
    run["missing_data_request"] = (evidences[0]["structured_facts"] if scope_count == 1 else
                                   missing_request(session.dataset, [ev["query_params"]["scope"] for ev in evidences], coverage))
    update("mid_funnel_logs", "MISSING_DATA", *evidences)
    return [observed(ev, "required_fields") for ev in evidences]


class Investigations:
    def __init__(self, cases, store, router):
        self.cases = cases
        self.store = store
        self.router = router

    def dataset(self, case_id, compare=None):
        return Dataset(case_directory(self.cases, case_id), compare)

    def create(self, request):
        with self.dataset(request["case_id"], request.get("compare")) as dataset:
            focus = dataset.resolve_focus(request.get("focus_slice"))
            comparison = dataset.comparison
        run_id = "run_" + uuid4().hex
        run = {
            **request, "run_id": run_id, "parent_run_id": None, "carried_forward_from_run_id": None,
            "snapshot_id": "snap_" + run_id[4:], "snapshot_version": 1, "status": "CREATED", "last_seq": 0,
            "compare_mode_used": comparison.mode, "baseline_window": comparison.baseline_window,
            "anomaly_window": comparison.current_window, "compare_fallback_note": comparison.fallback_note,
            "data_gate": None, "assessment_status": None, "model_used": None, "model_call_status": "PENDING",
            "executive_summary": {"headline": "", "claims": []}, "check_ledger": initial_ledger(), "hypotheses": [],
            "missing_data_request": None, "coverage_report": None, "supplement_sha256": None,
            "evidences": {}, "conversation_messages": [], "metrics": {},
            "_scope": focus, "_stage_scope": focus, "_supplement": [], "_events": [],
        }
        if request["mode"] == "replay":
            recorded = self.store.recorded(lambda item: item["parent_run_id"] is None
                                           and item["case_id"] == run["case_id"]
                                           and item["compare_mode_used"] == comparison.mode
                                           and item["focus_slice"] == run["focus_slice"])
            if recorded is None:
                raise InvestigationConflict("No verified recording is available for this case, comparison and selected slice.")
            run["_recorded"] = recorded["run_id"]
        self.store.save(run)
        return run

    def accept_supplement(self, parent_id, data):
        parent = self.store.get(parent_id)
        if parent["status"] != "AWAITING_SUPPLEMENT":
            raise InvestigationConflict("This snapshot is not waiting for supplement data.")
        digest = hashlib.sha256(data).hexdigest()
        child_id = "run_" + hashlib.sha256(f"{parent_id}:{digest}".encode()).hexdigest()[:32]
        with self.store.lock(child_id):
            try:
                return self.store.get(child_id), True
            except FileNotFoundError:
                pass
            child = deepcopy(parent)
            child.update(run_id=child_id, parent_run_id=parent_id, carried_forward_from_run_id=parent_id,
                         snapshot_id="snap_" + child_id[4:], snapshot_version=parent["snapshot_version"] + 1,
                         status="CREATED", last_seq=0, model_used=None, model_call_status="PENDING",
                         supplement_sha256=digest, _events=[])
            if child["mode"] == "replay":
                recorded = self.store.recorded(lambda item: item["parent_run_id"] == parent["_recorded"]
                                               and item["supplement_sha256"] == digest)
                if recorded is None:
                    raise InvestigationConflict("A verified recording of this supplement is unavailable.")
                child["_recorded"] = recorded["run_id"]
                child["coverage_report"] = deepcopy(recorded["coverage_report"])
            else:
                with self.dataset(parent["case_id"], parent["compare_mode_used"]) as dataset:
                    scopes = funnel_scopes(parent)
                    cumulative = merge_supplements(dataset, scopes, parent["_supplement"], read_supplement(data))
                    child["_supplement"] = cumulative
                    child["coverage_report"] = combined_coverage(dataset, cumulative, scopes)
            self.store.save(child)
            return child, False

    def work(self, run_id):
        with self.store.lock(run_id):
            run = self.store.get(run_id)
            if run["status"] != "CREATED":
                return
            run["status"] = "RUNNING"
            started = monotonic()

            def emit(event, payload):
                self.store.event(run, event, payload)

            def update(key, status, *evidences):
                emit("ledger_updated", ledger_item(run, key, status, evidences))

            try:
                if run["mode"] == "replay":
                    self.replay(run, emit)
                    return
                emit("step_started", {"step": "supplement" if run["parent_run_id"] else "initial_checks",
                                      "summary": "Checking supplement coverage" if run["parent_run_id"] else "Checking data quality and completeness"})
                with self.dataset(run["case_id"], run["compare_mode_used"]) as dataset:
                    session = ToolSession(dataset, run, emit)
                    if run["parent_run_id"]:
                        status, needs_model = self.resume(run, session, update)
                    else:
                        status, needs_model = self.first_pass(run, session, update)
                    if needs_model and run["mode"] == "agent":
                        emit("step_started", {"step": "model_investigation", "summary": "Selecting further evidence for this question"})
                        question = run["query"]
                        if run["parent_run_id"]:
                            question = (f"{question}\nNew funnel fields have been uploaded. Select evidence for the observed stage, "
                                        "the comparison cohort and any updated investigation direction.")
                        result = ask_model(self.router, session, run["_stage_scope"], question, run["model_profile"])
                    else:
                        result = ModelResult("NOT_REQUIRED" if run["mode"] == "agent" else "NOT_APPLICABLE")
                for hypothesis in run["hypotheses"]:
                    emit("hypothesis_updated", hypothesis)
                if result.claims:
                    run["executive_summary"]["agent_findings"] = grounded_reply(result.claims, run["evidences"])[0]
                    run["executive_summary"]["claims"].extend(result.claims)
                if result.status in {"DEGRADED", "NOT_CONFIGURED"}:
                    run["check_ledger"] = [item for item in run["check_ledger"] if item["check_key"] != "agent_enrichment"]
                    run["check_ledger"].append({"check_key": "agent_enrichment", "label": "Model-guided checks",
                                               "status": "INCOMPLETE_BUDGET_OR_ERROR", "evidence_ids": []})
                    emit("ledger_updated", run["check_ledger"][-1])
                elif result.status == "SUCCEEDED":
                    run["check_ledger"] = [item for item in run["check_ledger"] if item["check_key"] != "agent_enrichment"]
                run.update(model_used=result.provider, model_call_status=result.status)
                run["metrics"] = {**result.metrics(), "steps_used": len(session.cache), "tool_query_budget": MAX_TOOL_QUERIES,
                                  "latency_sec": round(monotonic() - started, 3)}
                validate_snapshot_claims(run)
                run["status"] = status
                emit("awaiting_supplement" if status == "AWAITING_SUPPLEMENT" else "completed", {
                    "status": status, "assessment_status": run["assessment_status"],
                    "model_call_status": result.status, "summary": run["executive_summary"]["headline"],
                })
            except Exception:
                LOG.exception("Investigation failed (%s)", run_id)
                run["status"] = "FAILED"
                emit("error", {"message": "Investigation could not complete. See the local server log.", "status": "FAILED"})

    def first_pass(self, run, session, update):
        quality = session.execute(QUALITY)
        facts = quality["structured_facts"]
        gate = facts["gate_status"]
        run["data_gate"] = run["assessment_status"] = gate
        if gate in BLOCKING_GATES:
            update("data_quality_and_core_scan", "MISSING_DATA", quality)
            run_summary(run, quality["summary_text"] + " Attribution is paused until the comparison is usable.",
                        [observed(quality, key) for key in ("gate_status", "actual_hours", "duplicate_keys")])
            return "COMPLETED", False

        okay = gate == "WITHIN_NORMAL_BAND"
        update("data_quality_and_core_scan", "CHECKED_NORMAL" if okay else "CHECKED_ANOMALY", quality)
        placements = session.execute(RANK, dimension="placement_id")
        cross = session.execute(RANK, dimension="placement_x_dsp")
        cross_anomalies = [row for row in cross["structured_facts"]["rows"] if row["status"] == "CHECKED_ANOMALY"]
        update("placement_dsp_reconciliation", "CHECKED_ANOMALY" if cross_anomalies else "CHECKED_NORMAL", placements, cross)
        gross = placements["structured_facts"]
        nums = {"total_baseline_cny": gross["baseline_cny"], "total_anomaly_cny": gross["current_cny"],
                "net_delta_cny": gross["net_delta_cny"], "net_delta_pct": facts["net_delta_pct"],
                "gross_abs_placement_delta_cny": gross["gross_abs_movement_cny"],
                "placement_reconciliation_pct": 100.0 if gross["reconciliation_residual_cny"] == 0 else None,
                "offsetting_detected": facts["offsetting_detected"]}
        bindings = [observed(quality, "net_delta_pct"), observed(placements, "net_delta_cny")]
        if facts["offsetting_detected"]:
            partition = cross if cross["structured_facts"]["offsetting_detected"] else placements
            bindings.extend(observed(partition, key) for key in ("positive_delta_cny", "negative_delta_cny", "gross_abs_movement_cny",
                                                                 "positive_gain_share_of_losses_pct"))
        if okay:
            run_summary(run, "The total move is within the reference band. No material anomaly appeared in the four surveyed breakdowns.",
                        bindings, **nums)
            return "COMPLETED", False

        focus = run["_scope"]
        narrowed = focus.keys() - set(DIMENSIONS["placement_x_dsp"])
        partition = session.execute(RANK, focus, dimension="placement_x_dsp") if narrowed else cross
        anomalies = [
            row for row in partition["structured_facts"]["rows"]
            if row["status"] == "CHECKED_ANOMALY" and all(row["filters"].get(key, value) == value for key, value in focus.items())
        ]
        for row in anomalies:
            bindings.append(observed(partition, f"segments.{row['segment']}.delta_cny"))
        losses = [row for row in anomalies if row["delta_cny"] < 0]
        priority = (losses if losses and (gross["net_delta_cny"] <= 0 or focus) else anomalies)[:2]
        primary_scope = {**focus, **priority[0]["filters"]} if priority else focus
        run["_stage_scope"] = primary_scope
        targets = [{**focus, **row["filters"]} for row in priority] or [primary_scope]
        factors = [session.execute(LMDI, scope) for scope in targets]
        update("lmdi_funnel", "CHECKED_ANOMALY" if anomalies or not focus else "CHECKED_NORMAL", *factors)
        grouping = cross if cross_anomalies and not placements["structured_facts"]["offsetting_detected"] else placements
        headline = f"{grouping['summary_text']} " + " ".join(ev["summary_text"] for ev in factors)
        bindings.extend(observed(ev, "exact_total_delta_cny") for ev in factors)
        for scope, factor in zip(targets, factors, strict=True):
            if priority and factor["structured_facts"]["exact_total_delta_cny"] < 0:
                campaigns = session.execute(RANK, scope, dimension="campaign_tier")
                bindings.extend(observed(campaigns, f"segments.{row['segment']}.delta_cny")
                                for row in campaigns["structured_facts"]["rows"] if row["status"] == "CHECKED_ANOMALY")
        if anomalies or not focus:
            timeline = []
            has_onset = False
            for scope in targets:
                onset = session.execute(ONSET, scope)
                change = session.execute(CHANGES, scope)
                has_onset |= bool(onset["structured_facts"]["onset_bucket"])
                timeline.extend((onset, change))
                run["hypotheses"].extend(change_hypotheses(change))
                bindings.append(observed(onset, "onset_bucket"))
                headline += f" {onset['summary_text']}"
            update("change_correlation", "CHECKED_ANOMALY" if has_onset else "CHECKED_NORMAL", *timeline)

        mix_dominated = False
        if any(abs(ev["structured_facts"].get("lmdi_ecpm_cny", 0)) > abs(ev["structured_facts"].get("lmdi_ipr_cny", 0))
               for ev in factors):
            first, second = session.dataset.totals(focus)
            previous, current = (ratio(row["revenue_cny"], row["impressions"]) for row in (first, second))
            if current is not None and abs(pct_change(current, previous) or 0) >= session.dataset.metadata["normal_variance_band_pct"]:
                mix = session.execute(MIX, focus, dimension="media_type", metric="ecpm")
                facts_mix = mix["structured_facts"]
                mix_dominated = facts_mix.get("mix_dominated_shift", False)
                status = "CHECKED_ANOMALY" if mix_dominated else (
                    "CHECKED_NORMAL" if "delta_metric" in facts_mix else "MISSING_DATA"
                )
                update("mix_rate", status, mix)
                bindings.append(observed(mix, "status"))
                if "delta_metric" in facts_mix:
                    bindings.extend(observed(mix, key) for key in ("delta_metric", "mix_effect", "rate_effect"))
                headline += f" {mix['summary_text']}"

        run["_funnel_scopes"] = [
            scope for scope, ev in zip(targets, factors, strict=True)
            if priority and ev["structured_facts"]["exact_total_delta_cny"] < 0 and
            -ev["structured_facts"].get("lmdi_ipr_cny", 0) >= .5 * abs(ev["structured_facts"]["exact_total_delta_cny"])
        ]
        if run["_funnel_scopes"]:
            scopes = funnel_scopes(run)
            run["coverage_report"] = combined_coverage(session.dataset, run["_supplement"], scopes)
            if run["coverage_report"]["coverage_status"] != "COMPLETE":
                bindings.extend(missing_funnel(run, session, update, len(scopes)))
                run["assessment_status"] = "STAGE_UNRESOLVED"
                bindings.extend(observed(ev, "lmdi_ipr_cny") for ev in factors if ev["query_params"]["scope"] in scopes)
                headline += " Matched mid-funnel logs are needed to distinguish the stages driving the loss."
                run_summary(run, headline, bindings, **nums)
                return "AWAITING_SUPPLEMENT", True
        if any(ev["structured_facts"]["factor_count"] == 6 for ev in factors):
            run_summary(run, headline, bindings, **nums)
            return self.resume(run, session, update)

        external = None if mix_dominated else self.conversion_gap(session, factors)
        if external:
            cohort, request = external
            run["missing_data_request"] = request["structured_facts"]
            update("conversion_landing", "MISSING_DATA", cohort, request)
            bindings.extend(observed(cohort, key) for key in (
                "exact_total_delta_cny", "ecpm_delta_pct", "clicks_delta_pct", "current_conversions",
            ))
            bindings.append(observed(request, "required_fields"))
            headline += f" {cohort['segment']} shows lower eCPM with stable clicks. External conversion and landing-page evidence is needed."
            run["assessment_status"] = "EXTERNAL_EVIDENCE_REQUIRED"
        elif mix_dominated:
            run["assessment_status"] = "MIX_DOMINATED_SHIFT"
        elif facts["offsetting_detected"] and not gross["net_delta_cny"]:
            run["assessment_status"] = "OFFSETTING_MOVEMENTS"
        else:
            run["assessment_status"] = "ANOMALY_LOCALIZED"
        run_summary(run, headline, bindings, **nums)
        return "COMPLETED", True

    @staticmethod
    def conversion_gap(session, factors):
        for candidate in factors:
            facts = candidate["structured_facts"]
            loss, ecpm = facts["exact_total_delta_cny"], facts.get("lmdi_ecpm_cny", 0)
            if loss >= 0 or -ecpm < .5 * -loss or facts["current_conversions"] is not None:
                continue
            placement_scope = candidate["query_params"]["scope"]
            tiers = session.execute(RANK, placement_scope, dimension="campaign_tier")
            for row in tiers["structured_facts"]["rows"]:
                if row["status"] != "CHECKED_ANOMALY" or row["delta_cny"] >= 0 or not row["segment"].lower().endswith("_ocpc"):
                    continue
                scope = {**placement_scope, **row["filters"]}
                profile = session.execute(LMDI, scope)
                metrics = profile["structured_facts"]
                if (metrics["ecpm_delta_pct"] is not None and metrics["ecpm_delta_pct"] < -5
                    and metrics["clicks_delta_pct"] is not None and abs(metrics["clicks_delta_pct"]) <= 5
                    and metrics["current_conversions"] is None):
                    return profile, session.execute(REQUEST, scope, metric="conversion")
        return None

    def resume(self, run, session, update):
        scopes = funnel_scopes(run)
        inspections = [session.execute(FUNNEL, scope) for scope in scopes]
        cover = combined_coverage(session.dataset, run["_supplement"], scopes)
        run["coverage_report"] = cover
        previous = run["executive_summary"]
        nums = {key: value for key, value in previous.items() if key not in {"claims", "headline", "agent_findings", "handoff", "handoffs"}}
        run["hypotheses"] = [item for item in run["hypotheses"] if not item["hypothesis_id"].startswith("hyp_stage")]
        run["missing_data_request"] = None
        factors, handoffs, bindings, descriptions = [], [], [], []
        for ordinal, (scope, funnel) in enumerate(zip(scopes, inspections, strict=True), 1):
            facts = funnel["structured_facts"]
            if facts["coverage_report"]["coverage_status"] != "COMPLETE":
                bindings.append(observed(funnel, "coverage_report.matched_both_windows_keys_count"))
                continue
            decomposition = session.execute(LMDI, scope)
            factors.append(decomposition)
            bindings.append(observed(decomposition, "exact_total_delta_cny"))
            resolved = stage_result(run, funnel, decomposition, ordinal)
            if resolved:
                handoffs.append(resolved["handoff"])
                bindings.extend(
                    (funnel, key, {"kind": "CONFIRMED_STAGE"} if key == "confirmed_stage" else {})
                    for key in resolved["fields"]
                )
                descriptions.append(resolved["headline"])
        if factors:
            update("lmdi_funnel", "CHECKED_ANOMALY", *factors)
        summary = " ".join(descriptions) if descriptions else "The available matched rates leave the underlying mechanism unresolved."
        nums.update(handoff=handoffs[0] if handoffs else None, handoffs=handoffs)
        if cover["coverage_status"] != "COMPLETE":
            bindings.extend(missing_funnel(run, session, update, len(scopes)))
            run_summary(run, f"{summary} Coverage gaps remain in the requested windows.", bindings, **nums)
            run["assessment_status"] = "STAGE_UNRESOLVED"
            return "AWAITING_SUPPLEMENT", bool(handoffs)
        update("mid_funnel_logs", "CHECKED_ANOMALY" if handoffs else "CHECKED_NORMAL", *inspections)
        run["assessment_status"] = "STAGE_IDENTIFIED" if handoffs else "STAGE_UNRESOLVED"
        run_summary(run, summary, bindings, **nums)
        return "COMPLETED", True

    def replay(self, run, emit):
        source = self.store.get(run["_recorded"])
        for field in ("data_gate", "assessment_status", "executive_summary", "check_ledger", "hypotheses",
                      "missing_data_request", "coverage_report", "evidences", "_stage_scope", "_supplement"):
            run[field] = deepcopy(source[field])
        if run["parent_run_id"]:
            replay_ancestor = self.store.get(run["parent_run_id"])
            while replay_ancestor:
                source_ancestor = self.store.get(replay_ancestor["_recorded"])
                for evidence in run["evidences"].values():
                    if evidence["snapshot_id"] == source_ancestor["snapshot_id"]:
                        evidence["snapshot_id"] = replay_ancestor["snapshot_id"]
                parent_id = replay_ancestor["parent_run_id"]
                replay_ancestor = self.store.get(parent_id) if parent_id else None
        for evidence in run["evidences"].values():
            if evidence["snapshot_id"] == source["snapshot_id"]:
                evidence["snapshot_id"] = run["snapshot_id"]
        run.update(recorded_from_run_id=source["run_id"], recorded_query=source["query"],
                   model_used=source["model_used"], model_call_status="REPLAYED",
                   metrics={**source["metrics"], "model_call_status": "REPLAYED", "recorded_metrics": True})
        validate_snapshot_claims(run)
        for event in source["_events"]:
            if event["event_type"] not in {"awaiting_supplement", "completed", "error"}:
                emit(event["event_type"], event["payload"])
        run["status"] = source["status"]
        emit("awaiting_supplement" if run["status"] == "AWAITING_SUPPLEMENT" else "completed",
             {"status": run["status"], "model_call_status": "REPLAYED", "summary": run["executive_summary"]["headline"]})

    def message(self, run_id, question, profile):
        current = self.store.get(run_id)
        if current["status"] not in TERMINAL - {"FAILED"}:
            raise InvestigationConflict("Follow-ups require a completed or paused investigation.")
        with self.store.lock(run_id):
            run = self.store.get(run_id)
            turn = "turn_" + uuid4().hex[:12]
            prior_ids = set(run["evidences"])
            started = monotonic()
            with self.dataset(run["case_id"], run["compare_mode_used"]) as dataset:
                session = ToolSession(dataset, run, turn=turn)
                mode = run["mode"]
                if mode == "agent":
                    result = ask_model(self.router, session, run["_stage_scope"], question,
                                       profile or run["model_profile"], turn=turn, followup=True)
                else:
                    result = ModelResult("LOCAL_REPLAY_FOLLOWUP" if mode == "replay" else "NOT_APPLICABLE")
                claims = result.claims
                if result.status != "SUCCEEDED":
                    claims = self.local_message(session, question, turn)
            text, chart = grounded_reply(claims, run["evidences"], chinese=bool(re.search(r"[\u4e00-\u9fff]", question)))
            if result.status in {"NOT_CONFIGURED", "DEGRADED"}:
                text = "Live model unavailable. Local evidence only.\n\n" + text
            added = {key: value for key, value in run["evidences"].items() if key not in prior_ids}
            metrics = {**result.metrics(), "steps_used": len(session.cache), "followup_steps_used": result.steps,
                       "latency_sec": round(monotonic() - started, 3)}
            run["conversation_messages"].extend([
                {"role": "user", "turn_id": turn, "text": question},
                {"role": "assistant", "turn_id": turn, "text": text, "assistant_message": text, "claims": claims},
            ])
            validate_snapshot_claims(run)
            self.store.save(run)
            return {"run_id": run_id, "turn_id": turn, "assistant_message": text, "claims": claims,
                    "new_evidences": added, "chart_focus": chart, "metrics": metrics}

    @staticmethod
    def local_message(session, question, turn):
        run = session.run
        lowered = question.lower()
        if run["data_gate"] in BLOCKING_GATES or any(term in lowered for term in ("freshness", "duplicate", "重复", "完整性")):
            choices = [observed(session.execute(QUALITY, origin="local_followup"), "gate_status")]
        else:
            scope = run["_stage_scope"]
            rank = session.execute(RANK, dimension="placement_id", origin="local_followup")
            names = [row["segment"] for row in rank["structured_facts"]["rows"]]
            placement = next((name for name in names if name.lower() in lowered), None)
            if placement:
                scope = {"placement_id": placement}
            if any(term in lowered for term in ("onset", "trigger", "change log", "chg-", "几点", "触发", "反证", "变更")):
                method = CHANGES if not any(term in lowered for term in ("onset", "几点")) else ONSET
                key = "onset_bucket"
                choices = [observed(session.execute(method, scope, origin="local_followup"), key)]
            elif placement or any(term in lowered for term in ("offset", "hedge", "对冲", "抵消", "waterfall", "ecpm", "lmdi")):
                decomposition = session.execute(LMDI, scope, origin="local_followup")
                choices = [observed(decomposition, "exact_total_delta_cny"), observed(rank, "net_delta_cny")]
            elif any(term in lowered for term in ("missing", "response", "timeout", "funnel", "补数", "漏斗", "超时")):
                request = run["missing_data_request"]
                evidence = session.execute(REQUEST if request else FUNNEL, scope, origin="local_followup")
                choices = [observed(evidence, "required_fields" if request else "confirmed_stage")]
            else:
                choices = []
        return [bind_claim(evidence, key, f"{turn}_{i:02d}") for i, (evidence, key, _) in enumerate(choices, 1)]


def preset_bytes(service, parent_id, preset):
    run = service.store.get(parent_id)
    case = case_directory(service.cases, run["case_id"])
    if preset not in {"sup_opt_1", "sup_opt_2"} or not (case / f"{preset}.csv").is_file():
        raise SupplementError("UNKNOWN_SUPPLEMENT_PRESET", "This preset is unavailable for the selected dataset.")
    return (case / f"{preset}.csv").read_bytes()
