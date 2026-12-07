"""Run paired deterministic/live investigations and produce the Eval Benchmark feed."""

import argparse
import hashlib
import json
import math
import os
import statistics
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

import httpx

from backend.investigation import Investigations, preset_bytes
from backend.model import ModelRouter, ModelSettings
from backend.store import RunStore

from .freeze import verify_heldout, verify_rules
from .protocol import CASES, FALLBACK_QUESTION, QUESTION, ROOT, SCENARIOS
from .scoring import score

MODES = ("fixed_baseline", "agent")
LABELS = {"manual": "Manual", "fixed_baseline": "Fixed Pipeline", "agent": "Revenue Lens Agent"}
OUTPUT = ROOT / "eval" / "results" / "summary.json"


def sha_snapshot(state):
    encoded = json.dumps(state, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def phase(run, elapsed, name):
    selected = {claim["evidence_id"] for claim in run["executive_summary"].get("claims", [])}
    new_evidence = [{"tool": item["tool_name"], "segment": item["segment"], "selected": key in selected}
                    for key, item in run["evidences"].items()
                    if item["snapshot_id"] == run["snapshot_id"] and item["query_params"].get("origin") == "model"]
    return {"phase": name, "status": run["status"], "assessment_status": run.get("assessment_status"),
            "elapsed_sec": round(elapsed, 3), "new_model_evidence": new_evidence, **run.get("metrics", {})}


def root_investigation(router, cases, directory, case_id, mode, question=QUESTION):
    service = Investigations(cases, RunStore(directory), router)
    started = perf_counter()
    created = service.create({"case_id": case_id, "query": question, "mode": mode, "compare": "wow",
                              "focus_slice": None, "model_profile": "primary"})
    run_id = created["run_id"]
    service.work(run_id)
    run = service.store.get(run_id)
    return service, run, phase(run, perf_counter() - started, "initial")


def pair_scenario(scenario, router, directory):
    roots, observations = {}, {}
    for mode in MODES:
        service, root, telemetry = root_investigation(
            router, scenario.case_root, directory / mode, scenario.case_id, mode
        )
        roots[mode] = (service, root)
        observations[mode] = {"initial": root, "branches": {}, "phases": [telemetry]}
    fixed_service, parent = roots["fixed_baseline"]
    pair = {"pause_sha256": None, "supplement_sha256": {}, "same_inputs": None}
    if not scenario.presets or parent["status"] != "AWAITING_SUPPLEMENT":
        return scenario, observations, pair

    # Both modes receive the identical policy-only parent and raw supplement.
    # Write into isolated stores, keeping the canonical parent immutable.
    parent_hash = sha_snapshot(parent)
    pair.update(pause_sha256=parent_hash, same_inputs=True)
    uploads = {preset: preset_bytes(fixed_service, parent["run_id"], preset) for preset in scenario.presets}
    for mode in MODES:
        service = Investigations(scenario.case_root, RunStore(directory / "paired" / mode), router)
        service.store.save(parent)
        for preset, raw in uploads.items():
            started = perf_counter()
            child, _ = service.accept_supplement(parent["run_id"], raw)
            child["mode"] = mode
            service.store.save(child)
            service.work(child["run_id"])
            branch = service.store.get(child["run_id"])
            observations[mode]["branches"][preset] = branch
            observations[mode]["phases"].append(phase(branch, perf_counter() - started, preset))
            pair["same_inputs"] &= (
                sha_snapshot(service.store.get(parent["run_id"])) == parent_hash
                and hashlib.sha256(raw).hexdigest() == branch["supplement_sha256"]
                and branch["parent_run_id"] == parent["run_id"] and branch["snapshot_version"] == parent["snapshot_version"] + 1
                and all(branch["evidences"].get(key) == value for key, value in parent["evidences"].items())
            )
            pair["supplement_sha256"][preset] = branch["supplement_sha256"]
    return scenario, observations, pair


def score_observations(observations, *, live):
    cases = []
    for scenario, outputs, pair in observations:
        truth = json.loads(scenario.truth_path.read_text(encoding="utf-8"))
        systems = {}
        for mode, observation in outputs.items():
            root = observation["initial"]
            checks = score(scenario.case_id, truth, root, observation["branches"],
                           paired_branches=pair["same_inputs"], use_live_model=live and mode == "agent")
            failed = [check["check"] for check in checks if not check["passed"]]
            systems[mode] = {
                "status": "FAILED" if failed else "PASSED", "checks": checks, "failed_checks": failed,
                "assessment_status": root.get("assessment_status"), "phases": observation["phases"],
                "handoffs": {key: [{k: value[k] for k in ("segment", "stage", "team")}
                                   for value in child["executive_summary"].get("handoffs", [])]
                             for key, child in observation["branches"].items()},
            }
        cases.append({"case_id": scenario.case_id, "split": scenario.split, "status": (
            "PASSED" if all(result["status"] == "PASSED" for result in systems.values()) else "FAILED"
        ), "systems": systems, "round2_match": pair})
    return cases


def latency(values):
    if not values:
        return {"n": 0, "mean_sec": None, "p95_sec": None}
    ordered = sorted(values)
    return {"n": len(ordered), "mean_sec": round(statistics.fmean(ordered), 3),
            "p95_sec": ordered[math.ceil(.95 * len(ordered)) - 1]}


def counts(passed, total):
    return {"passed": passed, "total": total, "rate_pct": round(100 * passed / total, 2) if total else None}


def systems_report(cases, manual):
    core = [case for case in cases if case["split"] in {"dev", "held_out"}]
    systems = [{"system": "manual", "label": LABELS["manual"], "status": manual["status"],
                "active_human_time_min": manual["mean_manual_active_min"], "pass_rate_pct": None}]
    for mode in MODES:
        grouped = {name: [case["systems"][mode] for case in cases if case["split"] == name]
                   for name in ("dev", "held_out", "variant", "regression")}
        results = [case["systems"][mode] for case in core]
        passes = sum(row["status"] == "PASSED" for row in results)
        checks = {}
        for row in results:
            for check in row["checks"]:
                metric = checks.setdefault(check["check"], [0, 0])
                metric[0] += check["passed"]
                metric[1] += 1
        systems.append({"system": mode, "label": LABELS[mode], "status": "measured",
                        "active_human_time_min": manual["mean_agent_with_review_min"] if mode == "agent" else None,
                        "pass_rate_pct": counts(passes, len(results))["rate_pct"],
                        "case_passes": counts(passes, len(results)),
                        "splits": {name: counts(sum(row["status"] == "PASSED" for row in group), len(group))
                                   for name, group in grouped.items()},
                        "checks": {name: counts(*value) for name, value in checks.items()},
                        "execution_latency": latency([sum(p["elapsed_sec"] for p in entry["phases"]) for entry in results]),
                        "api_tokens": sum(p.get("model_tokens", 0) for row in results for p in row["phases"]),
                        "cost_cny": None})
    return systems


def read_manual(path):
    trials = json.loads(path.read_text(encoding="utf-8"))["paired_trials"] if path else []
    for item in trials:
        if not item["participant_id"] or item["task_order"] not in (["manual", "agent"], ["agent", "manual"]):
            raise ValueError("Record the participant and actual ordering for each paired trial")
        for key in ("manual_active_sec", "agent_active_including_review_sec", "manual_sql_wait_sec", "agent_sql_wait_sec"):
            if type(item[key]) not in (int, float) or not math.isfinite(item[key]) or item[key] < 0:
                raise ValueError(f"Invalid measured timing: {key}")
        if item["manual_active_sec"] == 0:
            raise ValueError("A manual trial requires positive active time")
    before = sum(item["manual_active_sec"] for item in trials)
    after = sum(item["agent_active_including_review_sec"] for item in trials)
    return {"status": "measured" if trials else "pending", "participants": len({item["participant_id"] for item in trials}),
            "paired_trials": trials, "target_reduction_pct": 50, "active_time_reduction_pct": (
                round(100 * (before - after) / before, 2) if before else None
            ), "mean_manual_active_min": round(before / 60 / len(trials), 3) if trials else None,
            "mean_agent_with_review_min": round(after / 60 / len(trials), 3) if trials else None}


class PrimaryUnavailable(httpx.HTTPTransport):
    def __init__(self, settings):
        super().__init__()
        self.primary_host = urlsplit(settings.primary.base_url).hostname
        self.fallback_host = urlsplit(settings.fallback.base_url).hostname
        if self.primary_host == self.fallback_host:
            raise ValueError("Fault injection requires different primary and fallback hosts")
        self.injected = 0
        self.fallback_requests = 0

    def handle_request(self, request):
        if request.url.host == self.primary_host:
            self.injected += 1
            return httpx.Response(503, request=request)
        if request.url.host != self.fallback_host:
            raise RuntimeError("Unexpected endpoint during fallback test")
        self.fallback_requests += 1
        return super().handle_request(request)


def verify_fallback(settings, directory):
    check = {"fault": "local HTTP 503 on the primary transport", "real_fallback": settings.fallback.name,
             "case_id": "INC-004"}
    if not (settings.primary.configured and settings.fallback.configured):
        return {**check, "status": "not_configured"}
    transport = PrimaryUnavailable(settings)
    _, run, telemetry = root_investigation(
        ModelRouter(settings, transport), CASES, directory, "INC-004", "agent", FALLBACK_QUESTION,
    )
    passed = (transport.injected > 0 and transport.fallback_requests > 0
              and telemetry.get("fallback_triggered") and run["model_used"] == settings.fallback.name
              and run["model_call_status"] == "SUCCEEDED" and bool(run["executive_summary"].get("agent_findings")))
    return {**check, "status": "passed" if passed else "failed", "injected_requests": transport.injected,
            "fallback_requests": transport.fallback_requests, "telemetry": telemetry}


def provider_report(cases, fallback):
    attempts = [row for case in cases for telemetry in case["systems"]["agent"]["phases"]
                for row in telemetry.get("model_attempts", [])]
    # The deliberate 503 is excluded from normal-run telemetry.
    samples = [*attempts, *(row for row in fallback.get("telemetry", {}).get("model_attempts", [])
                            if row["model"] == fallback.get("real_fallback"))]
    output = []
    for name in sorted({row["model"] for row in samples}):
        model_samples = [row for row in samples if row["model"] == name]
        ok = [row for row in model_samples if row["status"] == "SUCCEEDED"]
        output.append({"model": name, "attempts": len(model_samples), "successful_attempts": len(ok),
                       "success_latency": latency([row["latency_sec"] for row in ok]),
                       "provider_reported_tokens": sum(row["usage"].get("total_tokens", 0) for row in model_samples),
                       "token_samples": sum("total_tokens" in row["usage"] for row in model_samples), "cost_cny": None})
    return output


def write_output(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False) as file:
        temp = Path(file.name)
        try:
            json.dump(report, file, ensure_ascii=False, indent=2, allow_nan=False)
            file.write("\n")
            file.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev-only", action="store_true")
    parser.add_argument("--offline", action="store_true", help="Exercise the shared deterministic path with model calls disabled.")
    parser.add_argument("--verify-fallback", action="store_true")
    parser.add_argument("--fallback-only", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--manual", type=Path, help="Optional JSON containing the raw paired timing trials.")
    args = parser.parse_args()
    if args.offline and (args.verify_fallback or args.fallback_only):
        parser.error("The fallback test requires the real fallback endpoint")
    if args.offline and not args.dev_only:
        parser.error("Use --offline with --dev-only so the held-out result remains a live measurement")
    if (args.dev_only or args.fallback_only) and (args.output is None or args.output.resolve() == OUTPUT):
        parser.error("Set a separate --output for development and isolated fallback checks")
    lock = None if args.dev_only or args.fallback_only else {"rules_sha256": verify_rules(),
                                                              "heldout_sha256": verify_heldout()}
    settings = ModelSettings.from_environment()
    if args.offline:
        from dataclasses import replace
        settings = replace(settings, primary=replace(settings.primary, api_key=""), fallback=replace(settings.fallback, api_key=""))
    if not args.offline and not settings.primary.configured:
        parser.error("The configured primary model is required for the live benchmark")
    manual = read_manual(args.manual)
    fallback = {"status": "not_run"}
    with tempfile.TemporaryDirectory(prefix="revenue-lens-eval-") as work:
        directory = Path(work)
        if args.verify_fallback or args.fallback_only:
            fallback = verify_fallback(settings, directory / "fallback")
            print("Automatic fallback:", fallback["status"], flush=True)
        if args.fallback_only:
            write_output(args.output, fallback)
            return 0 if fallback["status"] == "passed" else 1
        observations = []
        for scenario in SCENARIOS:
            if args.dev_only and scenario.split not in {"dev", "regression"}:
                continue
            observations.append(pair_scenario(scenario, ModelRouter(settings), directory / scenario.split / scenario.case_id))
            print(f"Collected {scenario.split}/{scenario.case_id}", flush=True)
        # Load the case expectations only after all systems have finished reading the runtime datasets.
        cases = score_observations(observations, live=not args.offline)
    report = {"schema_version": 1, "status": "development_checks" if args.dev_only else "automated_complete",
              "created_at_utc": datetime.now(timezone.utc).isoformat(), "freeze": lock, "synthetic": True,
              "model_calls_enabled": not args.offline,
              "methods": {"scope": "wow; identical runtime datasets; matched canonical Round 2 pause and bytes",
                          "primary_model": settings.primary.name, "fallback_model": settings.fallback.name,
                          "max_model_steps": settings.max_steps, "model_token_budget": settings.max_total_tokens,
                          "configured_model_timeout_sec": settings.timeout, "p95_method": "nearest rank",
                          "cost_basis": "Provider-reported tokens; monetary cost not measured"},
              "manual_timing": manual, "systems": systems_report(cases, manual), "cases": cases,
              "provider_telemetry": provider_report(cases, fallback), "fallback_verification": fallback}
    for item in report["systems"]:
        if "case_passes" in item:
            result = item["case_passes"]
            print(f"{item['label']}: {result['passed']}/{result['total']} core scenarios", flush=True)
    write_output(args.output or OUTPUT, report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
