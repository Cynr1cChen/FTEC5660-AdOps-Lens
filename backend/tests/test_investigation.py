import asyncio
import csv
import io
import json
import shutil
from decimal import Decimal

import httpx
import pytest

from backend.api import create_app
from backend.datasets import ROOT, Dataset
from backend.evidence import verify_claim
from backend.model import ModelRouter, ModelSettings, Provider
from backend.supplements import read_supplement
from backend.tools import decompose_revenue, inspect_funnel

CASES = ROOT / "data" / "cases"
CASE = "INC-001"
TARGET = {"placement_id": "P01_NativeFeed", "dsp_id": "DSP_PartnerA"}


def client_at(path, transport=None):
    token = "test" if transport else ""
    settings = ModelSettings(Provider("model-primary", "https://primary.invalid", token),
                             Provider("model-fallback", "https://fallback.invalid", token))
    app = create_app(run_directory=path, router=ModelRouter(settings, transport))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


async def start(client, case=CASE, **kwargs):
    response = await client.post("/api/investigations", json={"case_id": case, "query": "Explain the revenue movement.",
                                                              "mode": "fixed_baseline", **kwargs})
    assert response.status_code == 200, response.text
    return "/api/investigations/" + response.json()["run_id"]


async def state_at(client, path):
    response = await client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


def assert_claims(state):
    for item in (state["executive_summary"], *state["hypotheses"], *state["conversation_messages"]):
        for claim in item.get("claims", []):
            assert verify_claim(claim, state["evidences"])


@pytest.mark.parametrize(("case", "assessment", "delta"), [
    ("INC-002", "DATA_INCOMPLETE", None), ("INC-003", "WITHIN_NORMAL_BAND", -6200),
    ("REG-OFFSET-2X2", "OFFSETTING_MOVEMENTS", 0),
])
def test_gate_completeness_and_cross_offsets(tmp_path, case, assessment, delta):
    async def run():
        async with client_at(tmp_path) as client:
            dashboard = (await client.get(f"/api/dashboard/{case}?compare=dod")).json()
            assert dashboard["compare_mode_used"] == "wow"
            assert dashboard["kpis"]["net_delta_cny"] == delta
            path = await start(client, case, compare="dod")
            state = await state_at(client, path)
            assert state["assessment_status"] == assessment
            assert state["compare_fallback_note"]
            assert state["status"] == "COMPLETED"
            outcomes = list(state["evidences"].values())
            if case == "INC-002":
                assert len(outcomes) == 1
                assert outcomes[0]["structured_facts"]["actual_hours"] == 18
                assert outcomes[0]["structured_facts"]["duplicate_keys"] == 1
                assert dashboard["kpis"]["impressions_delta_pct"] is None
            if case == "INC-003":
                assert outcomes[0]["structured_facts"]["scanned_dimensions"] == list(dashboard["breakdowns"])
                assert all(item["status"] != "CHECKED_ANOMALY" for item in state["check_ledger"])
            if case == "REG-OFFSET-2X2":
                rows = dashboard["breakdowns"]["placement_x_dsp"]
                assert sorted(row["delta_cny"] for row in rows) == [-20000, -20000, 20000, 20000]
                assert all(row["net_delta_share_pct"] is None and row["gross_abs_movement_share_pct"] == 25 for row in rows)
                assert dashboard["offsetting_detected"]
            assert_claims(state)

    asyncio.run(run())


def test_dashboard_investigation_scope_and_reconnect(tmp_path):
    async def run():
        async with client_at(tmp_path) as client:
            focus = {"dimension": "placement_x_dsp", "segment": "P03_RewardVideo × DSP_InHouse"}
            board = (await client.get(f"/api/dashboard/{CASE}?compare=dod")).json()
            assert board["kpis"]["baseline_revenue_cny"] == 253800
            state = await state_at(client, await start(client, compare="dod", focus_slice=focus))
            assert state["compare_mode_used"] == board["compare_mode_used"] == "dod"
            assert state["baseline_window"]["label"] == board["baseline_date_label"]
            assert state["focus_slice"] == focus
            assert state["status"] == "COMPLETED"
            factors = next(ev for ev in state["evidences"].values() if ev["tool_name"] == "decompose_revenue_lmdi")
            assert factors["query_params"]["scope"] == {"placement_id": "P03_RewardVideo", "dsp_id": "DSP_InHouse"}
            path = await start(client)
            first = await state_at(client, path)
            stream = await client.get(path + "/stream", headers={"Last-Event-ID": "4"})
            events = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
            assert [event["seq"] for event in events] == list(range(5, first["last_seq"] + 1))
            assert events[-1]["event_type"] == "awaiting_supplement"
            assert all(event["run_id"] == first["run_id"] and event["snapshot_version"] == 1 for event in events)
            change = next(h for h in first["hypotheses"] if h["change_id"] == "CHG-1118-02")
            assert change["status"] == "REFUTED_AS_INITIAL_TRIGGER"
            assert change["claims"][0]["compared_against_onset_bucket"] == "2026-11-18 09:00"
            assert_claims(first)

    asyncio.run(run())


def test_immutable_parallel_supplements_and_idempotency(tmp_path):
    async def run():
        async with client_at(tmp_path) as client:
            path = await start(client)
            parent = await state_at(client, path)

            async def submit(option):
                response = await client.post(path + "/supplement", json={"preset_supplement_id": option})
                assert response.status_code == 200, response.text
                return response.json()

            first, retry, second = await asyncio.gather(submit("sup_opt_1"), submit("sup_opt_1"), submit("sup_opt_2"))
            assert first["run_id"] == retry["run_id"] != second["run_id"]
            assert first["deduplicated"] != retry["deduplicated"]
            for ack, expected, key, value in ((first, "Ad_Mapping_Eng", "anomaly_valid_rate", .36),
                                               (second, "DSP_Latency_Eng", "anomaly_timeout_rate", .58)):
                state = await state_at(client, "/api/investigations/" + ack["run_id"])
                assert state["status"] == "COMPLETED"
                assert state["snapshot_version"] == 2
                assert state["parent_run_id"] == state["carried_forward_from_run_id"] == parent["run_id"]
                assert state["executive_summary"]["handoff"]["team"] == expected
                assert state["coverage_report"]["coverage_status"] == "COMPLETE"
                assert state["coverage_report"]["matched_control_keys_count"] > 0
                for name, ev in parent["evidences"].items():
                    assert state["evidences"][name] == ev
                evidence = next(ev for ev in state["evidences"].values() if ev["tool_name"] == "inspect_funnel_diagnostics")
                assert evidence["structured_facts"][key] == pytest.approx(value, abs=1e-6)
                assert_claims(state)
            assert await state_at(client, path) == parent

    asyncio.run(run())


def partial_csv(row, **overrides):
    columns = ("date", "hour", "placement_id", "dsp_id", "media_type", "responses")
    string = io.StringIO(newline="")
    writer = csv.DictWriter(string, fieldnames=columns)
    writer.writeheader()
    writer.writerow({column: overrides.get(column, row[column]) for column in columns})
    return string.getvalue().encode()


def test_partial_carry_forward_and_invalid_upload_do_not_mutate(tmp_path):
    with (CASES / CASE / "sup_opt_1.csv").open(newline="") as file:
        row = next(csv.DictReader(file))

    async def run():
        async with client_at(tmp_path) as client:
            root = await start(client)

            async def upload(path, raw):
                return await client.post(path + "/supplement", files={"file": ("upload.csv", raw, "text/csv")})

            partial = await upload(root, partial_csv(row))
            assert partial.status_code == 200, partial.text
            child_path = "/api/investigations/" + partial.json()["run_id"]
            child = await state_at(client, child_path)
            assert child["status"] == "AWAITING_SUPPLEMENT" and child["snapshot_version"] == 2
            assert child["coverage_report"]["coverage_status"] == "PARTIAL"
            assert child["coverage_report"]["matched_both_windows_keys_count"] == 0
            assert all(item["field"] in child["missing_data_request"]["required_fields"]
                       for item in child["missing_data_request"]["required_field_scopes"])
            before = set(tmp_path.glob("run_*.json"))
            rejected = await upload(child_path, partial_csv(row, responses=int(row["responses"]) + 1))
            assert rejected.status_code == 422
            assert rejected.json()["error_code"] == "FIELD_SOURCE_CONFLICT"
            assert set(tmp_path.glob("run_*.json")) == before
            assert await state_at(client, child_path) == child
            full = await upload(child_path, (CASES / CASE / "sup_opt_1.csv").read_bytes())
            assert full.status_code == 200, full.text
            descendant = await state_at(client, "/api/investigations/" + full.json()["run_id"])
            assert descendant["status"] == "COMPLETED" and descendant["snapshot_version"] == 3
            assert descendant["carried_forward_from_run_id"] == child["run_id"]
            assert descendant["coverage_report"]["coverage_status"] == "COMPLETE"
            assert await state_at(client, child_path) == child
            assert_claims(descendant)

    asyncio.run(run())


def model_reply(**item):
    return httpx.Response(200, json={"choices": [{"message": item}], "usage": {"total_tokens": 100}})


def tool_call(name, arguments):
    return model_reply(content=None, tool_calls=[{"id": "call_1", "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)}}])


def test_model_chooses_live_tools_fallback_claim_binding_and_replay(tmp_path):
    calls = []

    def model_api(request):
        body = json.loads(request.content)
        calls.append(request.url.host)
        if request.url.host == "primary.invalid":
            return httpx.Response(503)
        assert body["max_tokens"] >= (1024 if "tools" in body else 3072)
        messages = body["messages"]
        prompt = json.loads(messages[1]["content"])["question"]
        if "tools" in body and messages[-1]["role"] == "user":
            if "RewardVideo" in prompt:
                return tool_call("decompose_revenue_lmdi", {"scope": {"placement_id": "P03_RewardVideo"}})
            return tool_call("decompose_mix_rate", {"metric": "ecpm", "dimension": "media_type"})
        evidence = json.loads(messages[-1]["content"])
        tool = evidence["tool_name"]
        key = "lmdi_ecpm_cny" if tool == "decompose_revenue_lmdi" else "rate_effect"
        return model_reply(content=json.dumps({"selections": [
            {"evidence_id": "ev_fabricated", "metric_key": "arbitrary"},
            {"evidence_id": evidence["evidence_id"], "metric_key": key},
        ]}))

    async def run():
        async with client_at(tmp_path, httpx.MockTransport(model_api)) as client:
            path = await start(client, mode="agent")
            initial = await state_at(client, path)
            assert initial["model_used"] == "model-fallback"
            assert initial["model_call_status"] == "SUCCEEDED"
            assert initial["metrics"]["model_tool_calls"] == 1
            assert initial["metrics"]["model_attempts"][0]["model"] == "model-primary"
            result = await client.post(path + "/message", json={"message": "What drove P03_RewardVideo?"})
            assert result.status_code == 200, result.text
            reply = result.json()
            assert reply["metrics"]["followup_steps_used"] <= 4
            assert reply["chart_focus"]["segment"] == "P03_RewardVideo"
            assert reply["claims"][0]["reported_value"] == pytest.approx(11500)
            assert len(reply["claims"]) == 1
            evidence = next(iter(reply["new_evidences"].values()))
            assert evidence["query_params"]["origin"] == "model"
            amended = await state_at(client, path)
            assert amended["check_ledger"] == initial["check_ledger"] and amended["snapshot_version"] == 1
            assert amended["conversation_messages"][-1]["claims"] == reply["claims"]
            assert_claims(amended)
            before_replay = list(calls)
            replay = await state_at(client, await start(client, mode="replay"))
            assert replay["recorded_from_run_id"] == initial["run_id"]
            assert replay["model_call_status"] == "REPLAYED" and calls == before_replay
            assert_claims(replay)

    asyncio.run(run())


def test_revenue_factors_reconcile_after_grain_guard():
    with Dataset(CASES / CASE) as dataset:
        base = decompose_revenue(dataset, TARGET, [])
        assert base["baseline_rev_cny"] == 85000
        assert base["anomaly_rev_cny"] == 33200
        assert base["current_impressions"] == 2173676
        assert base["factor_count"] == 3
        assert base["residual_cny"] == pytest.approx(0, abs=1e-8)
        fine = inspect_funnel(dataset, {**TARGET, "delivery_path": "SDK_Bidding"}, [])
        assert fine["granularity_mismatch"] is True


def test_aggregate_before_supplement_join_and_preserve_boundary_cohorts(tmp_path):
    case = tmp_path / CASE
    shutil.copytree(CASES / CASE, case)
    metrics = case / "metrics_hourly.csv"
    with metrics.open(newline="") as file:
        reader = csv.DictReader(file)
        columns = reader.fieldnames
        rows = list(reader)
    partition = rows.pop(0)
    sibling = {**partition, "delivery_path": "OtherRoute"}
    for key in ("requests", "impressions", "clicks"):
        count = int(partition[key])
        partition[key], sibling[key] = count // 2, count - count // 2
    amount = Decimal(partition["estimated_revenue_cny"])
    partition["estimated_revenue_cny"] = (amount / 2).quantize(Decimal(".01"))
    sibling["estimated_revenue_cny"] = amount - partition["estimated_revenue_cny"]
    rows.extend((partition, sibling))
    for row in rows:
        if row["placement_id"] == "P02_Splash" and row["date"] == "2026-11-11":
            row["estimated_revenue_cny"] = "0.00"
    with metrics.open("w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    logs = list(read_supplement((case / "sup_opt_1.csv").read_bytes()).values())
    with Dataset(case) as dataset:
        inspection = inspect_funnel(dataset, TARGET, logs)
        assert inspection["anomaly_valid_rate"] == .36
        assert inspection["baseline_response_rate_counts"]["denominator"] == 10_000_000
        assert inspection["coverage_report"]["matched_both_windows_keys_count"] == 72
        decomposition = decompose_revenue(dataset, {}, [], dimension="placement_id")
        assert decomposition["boundary_segments_exact_delta"] == [{"segment": "P02_Splash", "delta_cny": 65000}]
        assert decomposition["residual_cny"] == pytest.approx(0, abs=1e-8)
