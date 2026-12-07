"""Run the monitor workflow using the frozen diagnostics and the v2 agent."""

import hashlib
import logging
from copy import deepcopy
from time import monotonic
from uuid import uuid4

from backend.datasets import case_directory
from backend.evidence import MAX_TOOL_QUERIES, QUALITY, validate_snapshot_claims
from backend.investigation import InvestigationConflict, Investigations, ledger_item, preset_bytes
from backend.supplements import SupplementError
from backend.store import TERMINAL, RunStore

from .agent import ask_model, local_result
from .answers import (
    Answer, chart_focus, guard_missing_records, is_chinese, local_summary,
    meta_answer, unavailable_answer, unloaded_date_answer,
)
from .calendar_guard import calendar_warning
from .datasets import CALENDAR, CASES, MonitorDataset
from .query import QUERY, Query, QuerySession, change_rows, metric_rows

LOG = logging.getLogger(__name__)


class MonitorStore(RunStore):
    def __init__(self, directory, legacy_directory=None, demo_recordings=None):
        super().__init__(directory)
        self.demo = RunStore(demo_recordings) if demo_recordings and demo_recordings.is_dir() else None
        self.legacy = RunStore(legacy_directory) if legacy_directory and legacy_directory.is_dir() else None

    def get(self, run_id):
        try:
            return super().get(run_id)
        except FileNotFoundError:
            if self.demo and self.demo.path(run_id).is_file():
                return self.demo.get(run_id)
            if self.legacy is None:
                raise
            return self.legacy.get(run_id)

    @staticmethod
    def public(run):
        # Derive this read-only annotation for old recordings as well as live snapshots.
        public = RunStore.public(run)
        current = run["anomaly_window"]["start_date"]
        baseline = run["baseline_window"]["start_date"]
        warning = calendar_warning(current, baseline)
        public["calendar_warning"] = warning
        eid = "ev_calendar"
        public["evidences"] = {**run["evidences"], eid: {
            "evidence_id": eid, "snapshot_id": run["snapshot_id"], "tool_name": "calendar_comparability",
            "window": f"{baseline}, {current}", "grain": "date", "segment": "Project total",
            "query_params": {"dates": [baseline, current]}, "structured_facts": {"warning": warning},
            "summary_text": warning["message_en"] if warning else "No configured calendar boundary detected."}}
        public["check_ledger"] = [*run["check_ledger"], {
            "check_key": "calendar_comparability", "label": "Calendar Comparability Guard",
            "status": "CHECKED_ANOMALY" if warning else "CHECKED_NORMAL", "evidence_ids": [eid]}]
        return public

    def recorded(self, predicate):
        recordings = {}
        for store in filter(None, (self, self.demo, self.legacy)):
            for path in store.directory.glob("run_*.json"):
                if path.stem in recordings:
                    continue
                try:
                    stamp = path.stat().st_mtime
                    run = store.get(path.stem)
                except FileNotFoundError:
                    continue
                if (run["status"] in TERMINAL - {"FAILED"} and run["mode"] == "agent" and not run.get("conversation_only")
                        and run.get("model_call_status") in {"SUCCEEDED", "NOT_REQUIRED"}):
                    recordings[run["run_id"]] = (run, store is self, stamp)
        completed_children = {}
        for run, _, _ in recordings.values():
            if run["status"] == "COMPLETED" and (run.get("coverage_report") or {}).get("coverage_status") == "COMPLETE":
                completed_children.setdefault(run["parent_run_id"], set()).add(run["supplement_sha256"])

        def preference(entry):
            run, current_store, stamp = entry
            branches = len(completed_children.get(run["run_id"], ()))
            sql_ids = {eid for eid, item in run["evidences"].items() if item["tool_name"] == QUERY}
            recorded_queries = sum(
                msg.get("metrics", {}).get("model_call_status") == "SUCCEEDED"
                and any(c["evidence_id"] in sql_ids for c in msg.get("claims", []))
                for msg in run["conversation_messages"])
            packaged = self.demo is not None and self.demo.path(run["run_id"]).is_file()
            return branches, packaged, current_store, recorded_queries, stamp

        best = max((entry for entry in recordings.values() if predicate(entry[0])), key=preference, default=None)
        return best[0] if best else None


class MonitorInvestigations(Investigations):
    def __init__(self, cases, store, router, dod):
        super().__init__(cases, store, router)
        self.dod = dod
        self.calendar = CALENDAR if cases.resolve() == CASES else None

    def dataset(self, case_id, compare=None):
        try:
            path = case_directory(self.cases, case_id)
        except FileNotFoundError:
            if not self.calendar:
                raise
            return MonitorDataset(case_directory(self.calendar, case_id), None, compare)
        return MonitorDataset(path, self.dod / case_id if self.dod else None, compare)

    def open_conversation(self, request):
        run = self.create({**request, "conversation_only": True, "mode": "agent", "focus_slice": None})
        with self.dataset(run["case_id"], run["compare_mode_used"]) as dataset:
            session = QuerySession(dataset, run)
            quality = session.execute(QUALITY)
            gate = quality["structured_facts"]["gate_status"]
            ledger_item(run, "data_quality_and_core_scan", "MISSING_DATA" if gate in {
                "DATA_INCOMPLETE", "INCOMPARABLE_WINDOW",
            } else ("CHECKED_NORMAL" if gate == "WITHIN_NORMAL_BAND" else "CHECKED_ANOMALY"), [quality])
        run.update(status="COMPLETED", data_gate=gate, assessment_status=gate, runtime_version="2",
                   model_call_status="NOT_REQUIRED")
        self.store.save(run)
        return run

    def preset(self, run_id, preset):
        run = self.store.get(run_id)
        if self.calendar and not (self.cases / run["case_id"]).is_dir():
            case = case_directory(self.calendar, run["case_id"])
            if preset not in {"sup_opt_1", "sup_opt_2"} or not (case / f"{preset}.csv").is_file():
                raise SupplementError("UNKNOWN_SUPPLEMENT_PRESET", "This preset is unavailable for the selected dataset.")
            return (case / f"{preset}.csv").read_bytes()
        companion = self.dod / run["case_id"] / f"{preset}.csv" if self.dod else None
        if run["compare_mode_used"] != "dod" or not companion or not companion.is_file():
            return preset_bytes(self, run_id, preset)
        data = companion.read_bytes()
        if run["mode"] == "replay":
            digest = hashlib.sha256(data).hexdigest()
            child = self.store.recorded(lambda item: item["parent_run_id"] == run["_recorded"]
                                        and item["supplement_sha256"] == digest)
            if child is None:
                return preset_bytes(self, run_id, preset)
        return data

    def recording_lineage(self, run):
        lineage = {}
        replay = run
        while replay:
            source = self.store.get(replay["_recorded"])
            lineage[source["snapshot_id"]] = replay["snapshot_id"]
            parent = replay["parent_run_id"]
            replay = self.store.get(parent) if parent else None
        return lineage

    def replay(self, run, emit):
        source = self.store.get(run["_recorded"])
        lineage = self.recording_lineage(run)
        inherited = run["evidences"]
        for field in ("data_gate", "assessment_status", "executive_summary", "check_ledger", "hypotheses",
                      "missing_data_request", "coverage_report", "_stage_scope", "_supplement"):
            run[field] = deepcopy(source[field])
        run["evidences"] = {
            key: replay_evidence(item, lineage) for key, item in source["evidences"].items()
            if not key.startswith("ev_turn_")
        }
        for message in run["conversation_messages"]:
            for claim in message.get("claims", ()):
                key = claim["evidence_id"]
                if key not in run["evidences"]:
                    run["evidences"][key] = inherited[key]
        run.update(recorded_from_run_id=source["run_id"], recorded_query=source["query"],
                   model_used=source["model_used"], model_call_status="REPLAYED", metrics=recorded_metrics(source["metrics"]))
        if "baseline_origin" in source:
            run["baseline_origin"] = source["baseline_origin"]
        summary = run["executive_summary"]
        summary["recorded_narrative_source"] = summary.get("narrative_source")
        if not summary.get("narrative"):
            summary["narrative"] = local_summary(run, is_chinese(source["query"]))
        summary["narrative_source"] = "RECORDED"
        validate_snapshot_claims(run)
        for event in source["_events"]:
            if event["event_type"] not in {"awaiting_supplement", "completed", "error"}:
                emit(event["event_type"], event["payload"])
        run["status"] = source["status"]
        emit("awaiting_supplement" if run["status"] == "AWAITING_SUPPLEMENT" else "completed",
             {"status": run["status"], "model_call_status": "REPLAYED", "summary": summary["headline"]})

    def replay_turn(self, run, question, zh):
        source = self.store.get(run["_recorded"])
        answer = self.recorded_turn(run, source, question, zh)
        if answer or not source["parent_run_id"]:
            return answer
        # Supplements add funnel evidence; they never change clean_metrics.
        parent = self.store.get(source["parent_run_id"])
        return self.recorded_turn(run, parent, question, zh, base_metrics_only=True)

    def recorded_turn(self, run, source, question, zh, base_metrics_only=False):
        conversation = source["conversation_messages"]
        normalized = " ".join(question.split())
        for asked, reply in reversed(list(zip(conversation, conversation[1:]))):
            metrics = reply.get("metrics", {})
            if (asked["role"] != "user" or reply["role"] != "assistant"
                    or asked["turn_id"] != reply["turn_id"] or " ".join(asked["text"].split()) != normalized
                    or metrics.get("model_call_status") != "SUCCEEDED"
                    or metrics.get("answer_source") not in {"GROUNDED_MODEL", "MODEL_SELECTED_LOCAL_WORDING", "GENERAL_CHAT", "VERIFIED_QUERY_RESULT"}):
                continue
            lineage = self.recording_lineage(run)
            claims = deepcopy(reply["claims"])
            ids = {claim["evidence_id"] for claim in claims}
            ids.update(eid for eid in source["evidences"] if eid.startswith(f"ev_{reply['turn_id']}_"))
            if base_metrics_only and (not claims or any(
                source["evidences"][eid]["tool_name"] != QUERY or
                source["evidences"][eid]["structured_facts"].get("source") != "metrics" for eid in ids)):
                continue
            copied = {}
            for eid in sorted(ids):
                copied[eid] = replay_evidence(source["evidences"][eid], lineage)
            # Legacy recordings predate SQL auditing. Attach a re-executed query only
            # when its bounded result agrees with the original recording, row for row.
            old_queries = [ev for ev in copied.values() if ev["tool_name"] == QUERY and
                           (base_metrics_only or "executed_sql" not in ev["structured_facts"])]
            if old_queries:
                with self.dataset(run["case_id"], run["compare_mode_used"]) as dataset:
                    for item in old_queries:
                        params, facts = item["query_params"], item["structured_facts"]
                        spec = Query.model_validate({k: v for k, v in params.items() if k in Query.model_fields})
                        build = change_rows if spec.source == "change_logs" else metric_rows
                        _, sql, bindings = build(dataset, spec, params["scope"], params["dates"])
                        actual = dataset.rows(sql, bindings)
                        recorded_rows = list(facts.get("row_values", {}).values())
                        matched = (actual[:len(recorded_rows)] == recorded_rows and
                                   (len(actual) > len(recorded_rows)) == facts.get("truncated", False))
                        if base_metrics_only and not matched:
                            return None
                        if matched:
                            facts.update(executed_sql=sql, sql_parameters=bindings,
                                         sql_provenance="RECONSTRUCTED_AND_CHECKED_AGAINST_RECORDING")
            note = "以下是录制的回答。" if zh else "This answer was recorded during a live run."
            run["evidences"].update(copied)
            if base_metrics_only:
                note = ("这是补数前录制的回答，已复核本次基础指标明细。" if zh else
                        "Recorded before supplementation; the underlying metric rows were rechecked.")
            return Answer(f"{note}\n\n{reply['text']}", claims, "RECORDED"), recorded_metrics(metrics)
        return None

    def work(self, run_id):
        with self.store.lock(run_id):
            run = self.store.get(run_id)
            if run["status"] != "CREATED":
                return
            run.update(status="RUNNING", runtime_version="2")
            started = monotonic()
            is_child = run["parent_run_id"] is not None

            def emit(event, payload):
                self.store.event(run, event, payload)

            def update(key, status, *evidences):
                emit("ledger_updated", ledger_item(run, key, status, evidences))

            try:
                if run["mode"] == "replay":
                    return self.replay(run, emit)
                emit("step_started", {"step": "supplement" if is_child else "initial_checks",
                                      "summary": "Checking supplement coverage" if is_child else "Checking data quality and completeness"})
                with self.dataset(run["case_id"], run["compare_mode_used"]) as dataset:
                    run["baseline_origin"] = dataset.baseline_origin
                    session = QuerySession(dataset, run, emit)
                    checks = self.resume if is_child else self.first_pass
                    status, needs_model = checks(run, session, update)
                    profile = run["model_profile"]
                    if needs_model and run["mode"] == "agent":
                        emit("step_started", {"step": "model_investigation",
                                              "summary": "Checking and summarizing the evidence for your question"})
                        result = ask_model(self.router, session, run["query"], run["_stage_scope"], profile, "agent",
                                           supplementary=is_child)
                    else:
                        result = local_result(self.router, profile,
                                              "NOT_REQUIRED" if run["mode"] == "agent" else "NOT_APPLICABLE")
                for hypothesis in run["hypotheses"]:
                    emit("hypothesis_updated", hypothesis)
                summary = run["executive_summary"]
                if result.answer and result.answer.text:
                    summary.update(narrative=result.answer.text, narrative_source=result.answer.source)
                    summary["claims"].extend(result.answer.claims)
                else:
                    summary.update(narrative=local_summary(run, is_chinese(run["query"])), narrative_source="LOCAL_EVIDENCE")
                if result.status in {"DEGRADED", "NOT_CONFIGURED"}:
                    item = {"check_key": "agent_enrichment", "label": "Model-guided checks",
                            "status": "INCOMPLETE_BUDGET_OR_ERROR", "evidence_ids": []}
                    run["check_ledger"] = [check for check in run["check_ledger"] if check["check_key"] != item["check_key"]]
                    run["check_ledger"].append(item)
                    emit("ledger_updated", item)
                elif result.status == "SUCCEEDED":
                    run["check_ledger"] = [item for item in run["check_ledger"] if item["check_key"] != "agent_enrichment"]
                run.update(model_used=result.provider, model_call_status=result.status, metrics={
                    **result.metrics(), "steps_used": len(session.cache), "tool_query_budget": MAX_TOOL_QUERIES,
                    "answer_source": summary["narrative_source"], "latency_sec": round(monotonic() - started, 3),
                })
                validate_snapshot_claims(run)
                run["status"] = status
                emit("awaiting_supplement" if status == "AWAITING_SUPPLEMENT" else "completed", {
                    "status": status, "assessment_status": run["assessment_status"],
                    "model_call_status": result.status, "summary": summary["headline"],
                })
            except Exception:
                LOG.exception("Investigation failed (%s)", run_id)
                run["status"] = "FAILED"
                emit("error", {"message": "Investigation could not complete. See the local server log.", "status": "FAILED"})

    def message(self, run_id, question, profile):
        if self.store.get(run_id)["status"] not in TERMINAL - {"FAILED"}:
            raise InvestigationConflict("Follow-ups require a completed or paused investigation.")
        with self.store.lock(run_id):
            run = self.store.get(run_id)
            turn = "turn_" + uuid4().hex[:12]
            profile = profile or run["model_profile"]
            before = set(run["evidences"])
            started = monotonic()
            zh = is_chinese(question)
            answer = meta_answer(run, question, zh)
            queries = 0
            recorded = self.replay_turn(run, question, zh) if not answer and run["mode"] == "replay" else None
            result = None
            if answer:
                result = local_result(self.router, profile, "NOT_REQUIRED")
            elif recorded:
                answer, metrics = recorded
            else:
                with self.dataset(run["case_id"], run["compare_mode_used"]) as dataset:
                    date_guard = unloaded_date_answer(dataset, run, question, zh)
                    if date_guard:
                        answer = date_guard
                        result = local_result(self.router, profile, "NOT_REQUIRED")
                    else:
                        session = QuerySession(dataset, run, turn=turn)
                        if run["mode"] == "agent":
                            result = ask_model(self.router, session, question, run["_scope"], profile, turn, followup=True)
                        else:
                            result = local_result(self.router, profile,
                                                  "LOCAL_REPLAY_FOLLOWUP" if run["mode"] == "replay" else "NOT_APPLICABLE")
                        answer = result.answer if result.answer and result.answer.text else unavailable_answer(session, zh)
                        cited_ids = {claim["evidence_id"] for claim in answer.claims}
                        cited_ids.update(ev["evidence_id"] for ev in session.cache.values())
                        answer = guard_missing_records(answer, [run["evidences"][eid] for eid in sorted(cited_ids)], zh)
                        queries = len(session.cache)
            text = answer.text
            if result:
                if result.status in {"NOT_CONFIGURED", "DEGRADED"}:
                    text = (("本轮实时模型未完成。\n\n" if zh else "The live model did not complete this turn.\n\n") + text)
                elif result.status == "LOCAL_REPLAY_FOLLOWUP":
                    text = (("当前是服务器回放，本轮仅使用本地证据。\n\n" if zh else
                             "This is server replay. This turn uses local evidence.\n\n") + text)
                metrics = {**result.metrics(), "steps_used": queries, "followup_steps_used": result.steps}
            metrics.update(answer_source=answer.source, latency_sec=round(monotonic() - started, 3))
            public = {"turn_id": turn, "assistant_message": text, "claims": answer.claims, "metrics": metrics,
                      "chart_focus": chart_focus(answer.claims, run["evidences"])}
            run["conversation_messages"].extend([
                {"role": "user", "turn_id": turn, "text": question},
                {"role": "assistant", "text": text, "snapshot_version": run["snapshot_version"], **public},
            ])
            validate_snapshot_claims(run)
            self.store.save(run)
            added = {key: value for key, value in run["evidences"].items() if key not in before}
            return {"run_id": run_id, **public, "new_evidences": added}


def recorded_metrics(metrics):
    return {**deepcopy(metrics), "model_call_status": "REPLAYED", "recorded_metrics": True,
            "recorded_model_attempts": deepcopy(metrics.get("model_attempts", [])), "model_attempts": [],
            "fallback_attempted": False, "fallback_triggered": False, "answer_source": "RECORDED"}


def replay_evidence(evidence, lineage):
    copied = deepcopy(evidence)
    copied["snapshot_id"] = lineage.get(copied["snapshot_id"], copied["snapshot_id"])
    return copied
