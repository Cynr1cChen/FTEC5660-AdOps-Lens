import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.evidence import verify_claim
from backend.model import ModelError, ModelRouter, ModelSettings, Provider
from backend.v2.agent import turn_answer
from backend.v2.answers import grounded_answer
from backend.v2.api import create_app
from backend.v2.datasets import CASES, DOD, MonitorDataset
from backend.v2.provider import InteractiveRouter
from backend.v2.query import QUERY, QuerySession

RUNS = "/api/investigations"


def client_for(tmp_path, handler=None, **kwargs):
    settings = ModelSettings(Provider("test-deepseek", "https://ds.example", "test" if handler else ""),
                             Provider("test-glm", "https://glm.example", "test" if handler else ""))
    transport = httpx.MockTransport(handler) if handler else None
    return TestClient(create_app(run_directory=tmp_path, router=ModelRouter(settings, transport), **kwargs))


def start(client, mode="agent", **overrides):
    fields = {"case_id": "INC-001", "query": "请排查收入下降", "mode": mode, **overrides}
    response = client.post(RUNS, json=fields)
    assert response.status_code == 200
    return client.get(f"{RUNS}/{response.json()['run_id']}").json()


def fixture_tool_reply(tool_name, arguments):
    return httpx.Response(200, json={"choices": [{"message": {"content": None, "tool_calls": [
        {"id": "call_dynamic", "type": "function", "function": {
            "name": tool_name, "arguments": json.dumps(arguments),
        }},
    ]}}]})


def fixture_prose(evidence_id="ev_02", metric_key="net_delta_cny", paragraph="先看核实的数据，{{1}}。"):
    message = {"content": json.dumps({
        "selections": [{"evidence_id": evidence_id, "metric_key": metric_key}], "paragraphs": [paragraph],
    })}
    return httpx.Response(200, json={"choices": [{"message": message}], "usage": {"total_tokens": 100}})


def test_all_calendar_dates_use_dod_and_primary_presets_keep_wow(tmp_path):
    with client_for(tmp_path) as client:
        cases = client.get("/api/cases").json()
        operational = [c for c in cases if c.get("series") == "operational"]
        assert len(cases) - len(operational) == 8
        assert [c["label_en"] for c in operational] == [
            (date(2026, 10, 15) + timedelta(days=i)).isoformat() for i in range(54)]
        previous = None
        for case in cases:
            dashboard = client.get(f"/api/dashboard/{case['case_id']}").json()
            current, baseline = (date.fromisoformat(dashboard[key][:10])
                                 for key in ("date_label", "baseline_date_label"))
            assert case["default_compare_mode"] == dashboard["compare_mode_used"] == "dod"
            assert current - baseline == timedelta(days=1)
            if case.get("series") == "operational":
                assert dashboard["baseline_origin"] == "OPERATIONAL_PREVIOUS_DAY"
                if previous is not None:
                    assert dashboard["kpis"]["baseline_revenue_cny"] == previous["kpis"]["total_revenue_cny"]
                    assert dashboard["hourly_series"]["baseline_revenue_cny"] == previous["hourly_series"]["current_revenue_cny"]
                previous = dashboard
            if case["case_id"] == "INC-002":
                assert dashboard["freshness_status"] == "DATA_INCOMPLETE"
                assert dashboard["kpis"]["net_delta_pct"] is None
        for mode, day in (("dod", "2026-11-17"), ("wow", "2026-11-11")):
            parent = start(client, "fixed_baseline", compare=mode)
            assert parent["status"] == "AWAITING_SUPPLEMENT"
            assert parent["baseline_window"]["start_date"] == day
            for ordinal, expected_stage in ((1, "AD_VALIDATION"), (2, "DSP_RESPONSE_TIMEOUT")):
                endpoint = f"{RUNS}/{parent['run_id']}/supplement"
                body = {"preset_supplement_id": f"sup_opt_{ordinal}"}
                response = client.post(endpoint, json=body)
                assert response.status_code == 200
                child = response.json()
                cover = child["coverage_report"]
                assert cover["coverage_status"] == "COMPLETE"
                assert cover["covered_keys_count"] == cover["expected_keys_count"] == 144
                snapshot = client.get(f"{RUNS}/{child['run_id']}").json()
                assert snapshot["assessment_status"] == "STAGE_IDENTIFIED"
                assert snapshot["executive_summary"]["handoff"]["stage"] == expected_stage
                assert client.post(endpoint, json=body).json()["deduplicated"] is True


def test_flexible_query_is_scoped_grouped_capped_and_gated():
    run = {"case_id": "INC-001", "data_gate": "PASS", "snapshot_id": "snap_test", "evidences": {}}
    with MonitorDataset(CASES / "INC-001", DOD / "INC-001") as dataset:
        session = QuerySession(dataset, run)
        evidence = session.dispatch(QUERY, {
            "group_by": ["dsp_id", "media_type"], "metrics": ["ctr_pct", "rpm_cny"],
            "scope": {"placement_id": "P01_NativeFeed"}, "hour_start": 9, "hour_end": 12,
        }, {})
        facts = evidence["structured_facts"]
        assert evidence["query_params"]["origin"] == "model"
        assert facts["columns"] == ["date", "dsp_id", "media_type", "ctr_pct", "rpm_cny"]
        assert {row["date"] for row in facts["rows"]} == {"2026-11-17", "2026-11-18"}
        row = facts["rows"][0]
        clicks, impressions, rev, requests = dataset.db.execute("""
            SELECT sum(clicks), sum(impressions), sum(estimated_revenue_cny), sum(requests)
            FROM clean_metrics WHERE placement_id = ? AND date = ? AND dsp_id = ? AND media_type = ?
            AND hour BETWEEN 9 AND 12
        """, ["P01_NativeFeed", row["date"], row["dsp_id"], row["media_type"]]).fetchone()
        assert row["ctr_pct"] == pytest.approx(100 * clicks / impressions, abs=1e-6)
        assert row["rpm_cny"] == pytest.approx(float(1000 * rev / requests), abs=1e-6)
        assert facts["delta_values"]["d01"]["baseline_date"] == "2026-11-17"
        history = session.dispatch(QUERY, {"dates": ["2026-11-11"], "metrics": ["impressions"]}, {})
        assert history["structured_facts"]["rows"][0]["date"] == "2026-11-11"
        changes = session.dispatch(QUERY, {"source": "change_logs", "hour_start": 14, "hour_end": 14}, {})
        assert [row["change_id"] for row in changes["structured_facts"]["rows"]] == ["CHG-1118-02"]
        preview = session.dispatch(QUERY, {"group_by": ["placement_id", "dsp_id", "media_type", "hour"]}, {})
        assert preview["structured_facts"]["truncated"] and len(preview["structured_facts"]["rows"]) == 100
        assert "delta_values" not in preview["structured_facts"]
        with pytest.raises(ValueError, match="only loaded same-case dates"):
            session.dispatch(QUERY, {"dates": ["2026-11-26"]}, {})
        with pytest.raises(ValueError, match="Extra inputs"):
            session.dispatch(QUERY, {"sql": "SELECT 1"}, {})
        run["data_gate"] = "DATA_INCOMPLETE"
        with pytest.raises(ValueError, match="data completeness"):
            session.dispatch(QUERY, {}, {})


def test_english_and_chinese_prose_bind_numbers_and_reject_unfounded_claims(tmp_path):
    with client_for(tmp_path) as client:
        snapshot = start(client, "fixed_baseline")
    evidences = snapshot["evidences"]
    answer = grounded_answer(fixture_prose().json()["choices"][0]["message"], evidences, "test", True)
    assert "-¥34,100.00 [ev_02]" in answer.text
    assert verify_claim(answer.claims[0], evidences)
    english = fixture_prose(paragraph="The project results show that {{1}}.")
    assert "net revenue change" in grounded_answer(english.json()["choices"][0]["message"], evidences, "test", False).text
    for bad in ("变动高达九万元，{{1}}。", "已确认根因，{{1}}。", "收益变为 9000 元，{{1}}。",
                "核对范围：{{2}}。", "这里有新的来源 [ev_999]，{{1}}。"):
        with pytest.raises(ModelError):
            grounded_answer(fixture_prose(paragraph=bad).json()["choices"][0]["message"], evidences, "test", True)


def test_live_tool_followup_fallback_metrics_survive_a_reload(tmp_path):
    calls = []

    def serve(request):
        calls.append(request.url.host)
        if request.url.host == "glm.example":
            return httpx.Response(503)
        body = json.loads(request.content)
        context = json.loads(body["messages"][1]["content"])
        if "点击率" not in context["question"]:
            return fixture_prose()
        if body.get("tools"):
            return fixture_tool_reply(QUERY, {"metrics": ["ctr_pct"], "hour_start": 9, "hour_end": 12})
        query = next(ev for ev in context["evidence"] if ev["tool_name"] == QUERY)
        return fixture_prose(query["evidence_id"], "delta_values.d01.ctr_pct", "按两个日期的相同时段比较，{{1}}。")

    with client_for(tmp_path, serve) as client:
        parent = start(client)
        assert parent["executive_summary"]["narrative_source"] == "GROUNDED_MODEL"
        url = f"{RUNS}/{parent['run_id']}"
        response = client.post(url + "/message", json={"message": "比较点击率", "model_profile": "fallback"})
        assert response.status_code == 200
        reply = response.json()
        metrics = reply["metrics"]
        assert metrics["fallback_attempted"] and metrics["fallback_triggered"]
        assert metrics["model_requested"] == "test-glm" and metrics["model_used"] == "test-deepseek"
        assert [item["status"] for item in metrics["model_attempts"]] == ["FAILED", "SUCCEEDED"]
        assert metrics["model_tool_calls"] == 1
        assert "百分点" in reply["assistant_message"]
        query_id = reply["claims"][0]["evidence_id"]
        assert reply["new_evidences"][query_id]["tool_name"] == QUERY
        reloaded = client.get(url).json()
        assert verify_claim(reply["claims"][0], reloaded["evidences"])
        assert reloaded["conversation_messages"][-1]["metrics"] == metrics
        prior_calls = len(calls)
        for question, substring in (
            ("你是什么模型？", "test-deepseek"),
            ("为什么只能停在补充日志？", "responses"),
            ("你的排查思路是什么？", "核对日期和数据"),
        ):
            meta = client.post(url + "/message", json={"message": question}).json()
            assert meta["metrics"]["model_call_status"] == "NOT_REQUIRED"
            assert substring in meta["assistant_message"]
        assert len(calls) == prior_calls


def test_failed_alternate_is_not_reported_as_a_successful_switch(tmp_path):
    def unavailable(_):
        return httpx.Response(503)

    with client_for(tmp_path, unavailable) as client:
        run = start(client)
        metrics = run["metrics"]
        assert run["status"] == "AWAITING_SUPPLEMENT"
        assert run["model_call_status"] == "DEGRADED"
        assert metrics["fallback_attempted"] and not metrics["fallback_triggered"]
        assert [item["status"] for item in metrics["model_attempts"]] == ["FAILED", "FAILED"]
        assert run["executive_summary"]["narrative_source"] == "LOCAL_EVIDENCE"


def test_standalone_conversation_remembers_previous_turn_without_starting_an_audit(tmp_path):
    def serve(request):
        body = json.loads(request.content)
        context = json.loads(body["messages"][1]["content"])
        if context["question"] == "缩短一点":
            assert context["earlier_turns"][-1]["text"] == "想像你买了票但电影很无聊。"
            text = "已花的票钱是沉没成本。"
        else:
            assert not context["earlier_turns"]
            text = "想像你买了票但电影很无聊。"
        return httpx.Response(200, json={"choices": [{"message": {
            "content": json.dumps({"kind": "chat", "text": text}),
        }}]})

    with client_for(tmp_path, serve) as client:
        opened = client.post("/api/conversations", json={"case_id": "INC-003", "query": "Open conversation"})
        assert opened.status_code == 200 and opened.json()["status"] == "COMPLETED"
        url = f"{RUNS}/{opened.json()['run_id']}"
        assert client.get(url).json()["conversation_only"] is True
        for prompt in ("举个沉没成本的例子", "缩短一点"):
            response = client.post(url + "/message", json={"message": prompt}).json()
            assert response["metrics"]["answer_source"] == "GENERAL_CHAT"
            assert response["metrics"]["model_tool_calls"] == 0
            assert response["claims"] == []
        assert "票钱" in client.get(url).json()["conversation_messages"][-1]["text"]


def test_conversation_does_not_render_unbound_case_observations():
    body = {"kind": "chat", "text": "P03_RewardVideo rose 80%."}
    with pytest.raises(ModelError, match="evidence format"):
        turn_answer({"content": json.dumps(body)}, {}, "turn_test", False, conversation=True)


def test_interactive_glm_uses_supported_reasoning_setting_and_returns_tool_calls():
    def serve(request):
        body = json.loads(request.content)
        assert body["reasoning_effort"] == "low"
        assert body["thinking"] == {"type": "enabled"}
        assert body["max_tokens"] >= 1800
        return fixture_tool_reply(QUERY, {"metrics": ["revenue_cny"]})

    provider = Provider("glm-5.3-flash", "https://open.bigmodel.cn/api/paas/v4", "test")
    router = InteractiveRouter(ModelSettings(provider, provider), httpx.MockTransport(serve))
    with router.session() as client:
        answer, _ = router.complete(client, provider, [], [{"type": "function"}], 1100)
    assert answer["tool_calls"][0]["function"]["name"] == QUERY


def test_replay_prefers_a_recording_with_both_completed_branches(tmp_path):
    def serve(request):
        body = json.loads(request.content)
        context = json.loads(body["messages"][1]["content"])
        if context["supplement_uploaded"]:
            assert not any(item["tool_name"] == "emit_missing_data_request" for item in context["evidence"])
            assert context["current_handoffs"]
        if context["question"] == "请查当天点击率":
            if body.get("tools"):
                return fixture_tool_reply(QUERY, {"metrics": ["ctr_pct"]})
            query = next(ev for ev in context["evidence"] if ev["tool_name"] == QUERY)
            return fixture_prose(query["evidence_id"], "delta_values.d01.ctr_pct", "比较当日和基线，{{1}}。")
        return fixture_prose()

    with client_for(tmp_path, serve) as client:
        source = start(client)
        for ordinal in (1, 2):
            response = client.post(f"{RUNS}/{source['run_id']}/supplement",
                                   json={"preset_supplement_id": f"sup_opt_{ordinal}"})
            assert response.status_code == 200
        question = {"message": "请查当天点击率"}
        original = client.post(f"{RUNS}/{source['run_id']}/message", json=question).json()
        original_id = original["claims"][0]["evidence_id"]
        newer = start(client)
        assert newer["run_id"] != source["run_id"]
        replayed = start(client, "replay")
        assert replayed["recorded_from_run_id"] == source["run_id"]
        assert replayed["model_call_status"] == "REPLAYED"
        assert replayed["executive_summary"]["narrative_source"] == "RECORDED"
        assert not replayed["metrics"]["fallback_triggered"]
        assert original_id not in replayed["evidences"]
        turn = client.post(f"{RUNS}/{replayed['run_id']}/message", json=question).json()
        assert turn["metrics"]["model_call_status"] == "REPLAYED"
        assert "录制" in turn["assistant_message"] and original["assistant_message"] in turn["assistant_message"]
        assert turn["new_evidences"][original_id]["snapshot_id"] == replayed["snapshot_id"]
        for ordinal in (1, 2):
            response = client.post(f"{RUNS}/{replayed['run_id']}/supplement",
                                   json={"preset_supplement_id": f"sup_opt_{ordinal}"})
            assert response.status_code == 200
            assert response.json()["coverage_report"]["coverage_status"] == "COMPLETE"
            child = client.get(f"{RUNS}/{response.json()['run_id']}").json()
            assert child["status"] == "COMPLETED" and original_id in child["evidences"]


def test_calendar_warning_dashboard_snapshot_context(tmp_path):
    from backend.v2.calendar_guard import calendar_warning
    from backend.v2.agent import turn_context
    with client_for(tmp_path) as client:
        for mode, expected in (("dod", "WEEKDAY_WEEKEND_CROSS"), ("wow", None)):
            board = client.get("/api/dashboard/INC-005", params={"compare": mode}).json()
            snap = start(client, "fixed_baseline", case_id="INC-005", compare=mode)
            assert snap["status"] == "AWAITING_SUPPLEMENT"
            warning = snap["calendar_warning"]
            assert warning == board["calendar_warning"]
            assert (warning["kind"] if warning else None) == expected
            check = next(item for item in snap["check_ledger"] if item["check_key"] == "calendar_comparability")
            assert snap["evidences"][check["evidence_ids"][0]]["structured_facts"]["warning"] == warning
            with MonitorDataset(CASES / "INC-005", DOD / "INC-005", mode) as data:
                session = QuerySession(data, {**snap, "_stage_scope": {}})
                assert turn_context(session, "why?", {}, False, False)["calendar_warning"] == warning
        promo = client.get("/api/dashboard/INC-001", params={"compare": "wow"}).json()["calendar_warning"]
        assert promo["kind"] == "HOLIDAY_OR_PROMO" and "Double 11" in promo["message_en"]
    assert calendar_warning("2026-01-02", "2026-01-01")["kind"] == "HOLIDAY_OR_PROMO"
    assert calendar_warning("2026-11-18", "2026-11-17") is None


def test_missing_cohort_observed_zero_and_sql():
    from backend.v2.answers import Answer, guard_missing_records
    with MonitorDataset(CASES / "INC-001", DOD / "INC-001") as dataset:
        dataset.db.execute("DELETE FROM metrics WHERE date='2026-11-18' AND dsp_id='DSP_PartnerA'")
        dataset.db.execute("UPDATE metrics SET clicks=0 WHERE date='2026-11-18' AND dsp_id='DSP_InHouse'")
        run = {"case_id":"INC-001", "data_gate":"PASS", "snapshot_id":"s", "evidences":{}}
        session = QuerySession(dataset, run)
        ev = session.dispatch(QUERY, {"metrics":["clicks"], "group_by":["dsp_id"]}, {})
        f = ev["structured_facts"]
        assert dataset.rows(f["executed_sql"], f["sql_parameters"]) == list(f["row_values"].values())
        assert f["unmatched_cohorts"] == [{"cohort":{"dsp_id":"DSP_PartnerA"}, "present_dates":["2026-11-17"],
                                            "missing_dates":["2026-11-18"], "interpretation":"MISSING_RECORD_NOT_ZERO"}]
        delta, = f["delta_values"].values()
        old = next(r["clicks"] for r in f["rows"] if r["date"] == "2026-11-17" and r["dsp_id"] == "DSP_InHouse")
        assert delta["dsp_id"] == "DSP_InHouse" and delta["clicks"] == -old and old > 0
        assert f["missing_record_note"] and not f["largest_absolute_change"]
        guarded = guard_missing_records(Answer("PartnerA declined 100%", [], "GENERAL_CHAT"), [ev], False)
        assert "100%" not in guarded.text and ev["evidence_id"] in guarded.text
        empty = session.dispatch(QUERY, {"scope":{"dsp_id":"absent"}}, {})["structured_facts"]
        assert empty["row_count"] == 0 and empty["missing_record_note"]
        assert empty["unmatched_cohorts"][0]["missing_dates"] == ["2026-11-17", "2026-11-18"]
        logs = session.dispatch(QUERY, {"source":"change_logs"}, {})["structured_facts"]
        assert dataset.rows(logs["executed_sql"], logs["sql_parameters"]) == list(logs["row_values"].values())


def test_comparison_endpoint_pending_and_published(tmp_path, monkeypatch):
    from backend.v2 import api
    with client_for(tmp_path / "runs") as client:
        monkeypatch.setattr(api, "ROOT", tmp_path)
        assert client.get("/api/eval/comparison").json() == {"status": "pending"}
        target = tmp_path / "eval/results/comparison_v2.json"
        target.parent.mkdir(parents=True)
        report = {"status": "complete", "systems": []}
        target.write_text(json.dumps(report))
        assert client.get("/api/eval/comparison").json() == report


def test_requested_group_absent_both_dates_and_mixed_metric_availability():
    from backend.v2.query_answer import query_answer
    run = {"case_id": "INC-005", "data_gate": "PASS", "snapshot_id": "s", "evidences": {}}
    with MonitorDataset(CASES / "INC-005", DOD / "INC-005", "wow") as ds:
        session = QuerySession(ds, run, turn="test")
        item = session.dispatch(QUERY, {
            "metrics": ["impressions"], "scope": {"placement_id": "P02_Splash"},
            "group_by": ["campaign_tier"], "requested_members": {"campaign_tier": ["Standard", "Trial_New"]},
            "check_fields": ["unknown_rate", "estimated_revenue_cny"],
        }, {})
        facts = item["structured_facts"]
        assert facts["field_availability"] == {"unknown_rate": "UNAVAILABLE_IN_METRICS_VIEW",
                                               "estimated_revenue_cny": "COLUMN_WITHOUT_METRIC_DEFINITION"}
        answer = query_answer([item], "turn", False)
        assert all(verify_claim(c, run["evidences"]) for c in answer.claims)
        for missing in ("Standard", "Trial_New"):
            assert any(line.startswith(missing) and "zero cannot be inferred" in line for line in answer.text.splitlines())
        assert "Perf_Finance" in answer.text and "impressions" in answer.text
        assert "unknown_rate" in answer.text and "column present" in answer.text
        unknown = session.dispatch(QUERY, {"check_fields": ["unknown_rate"]}, {})
        assert "requests" not in unknown["structured_facts"]["columns"]


def test_ranked_answer_keeps_cohort_values_in_signed_order():
    from backend.v2.query_answer import query_answer
    run = {"case_id": "INC-001", "data_gate": "PASS", "snapshot_id": "s", "evidences": {}}
    with MonitorDataset(CASES / "INC-001", DOD / "INC-001", "dod") as ds:
        item = QuerySession(ds, run).dispatch(QUERY, {
            "metrics": ["revenue_cny", "ctr_pct"], "rank_by_abs_change": "revenue_cny",
            "scope": {"placement_id": "P01_NativeFeed"}, "group_by": ["media_type"], "hour_start": 9, "hour_end": 17,
        }, {})
        answer = query_answer([item], "turn", False)
        ordered = [line for line in answer.text.splitlines() if "CTR" in line]
        assert [line.split(" · ")[0] for line in ordered] == ["Utility_App", "QuickApp", "CasualGame"]
        assert "-¥16,119.21" in ordered[0] and "¥95.62" in ordered[2]
        assert all(verify_claim(c, run["evidences"]) for c in answer.claims)


def test_explicit_change_log_cutoff_excludes_later_same_hour():
    from backend.v2.query import explicit_log_window
    args = {"source": "change_logs", "hour_start": 8, "hour_end": 14}
    with MonitorDataset(CASES / "INC-001", DOD / "INC-001", "dod") as ds:
        run = {"case_id": "INC-001", "data_gate": "PASS", "snapshot_id": "s", "evidences": {}}
        session = QuerySession(ds, run)
        params = explicit_log_window("between 08:31 and 14:00", args)
        rows = session.dispatch(QUERY, params, {})["structured_facts"]["rows"]
        assert [row["change_id"] for row in rows] == ["CHG-1118-02"]
        assert explicit_log_window("08:31–14:00 and 16:00–17:00", args) == args


def test_exam_day_dashboard_and_offline_recorded_csv_branches(tmp_path):
    from backend.v2.datasets import CALENDAR
    with client_for(tmp_path) as client:
        operational = {c["label_en"]: c["case_id"] for c in client.get("/api/cases").json()
                       if c.get("series") == "operational"}
        assert "2026-12-08" not in operational
        hero = operational["2026-12-07"]
        board = client.get(f"/api/dashboard/{hero}").json()
        assert board["calendar_warning"]["kind"] == "WEEKDAY_WEEKEND_CROSS"
        assert board["kpis"]["net_delta_cny"] == -34100
        placements = {r["segment"]: r["delta_cny"] for r in board["breakdowns"]["placement_id"]}
        assert placements == {"P01_NativeFeed": -48700, "P03_RewardVideo": 13200, "P02_Splash": 1400}
        snap = start(client, "replay", case_id=hero)
        assert (snap["status"], snap["assessment_status"], snap["model_call_status"]) == (
            "AWAITING_SUPPLEMENT", "STAGE_UNRESOLVED", "REPLAYED")
        findings = [ev["structured_facts"] for ev in snap["evidences"].values()]
        assert any(round(f.get("lmdi_ipr_cny", 0), 2) == -50804.31 for f in findings)
        assert any(f.get("onset_bucket") == "2026-12-07 09:00" for f in findings)
        logs = next(f["change_comparisons"] for f in findings if "change_comparisons" in f)
        assert logs["CHG-1207-01"]["temporal_order"] == "BEFORE_ONSET"
        assert logs["CHG-1207-02"]["temporal_order"] == "AFTER_ONSET"
        for ordinal, team in ((1, "Ad_Mapping_Eng"), (2, "DSP_Latency_Eng")):
            filename = f"sup_opt_{ordinal}.csv"
            child = client.post(f"{RUNS}/{snap['run_id']}/supplement",
                                files={"file": (filename, (CALENDAR / hero / filename).read_bytes(), "text/csv")})
            assert child.status_code == 200
            url = f"{RUNS}/{child.json()['run_id']}"
            result = client.get(url).json()
            assert result["model_call_status"] == "REPLAYED"
            assert result["coverage_report"]["covered_keys_count"] == 144
            assert result["executive_summary"]["handoff"]["team"] == team
            for question in (
                "比较 12月6日和7日 09:00–12:59 的 P01_NativeFeed，按 DSP 查点击率和千次请求收入，哪个 DSP 的千次请求收入变化最大？",
                "From 09:00 to 12:59 on December 6 and 7, compare CTR and revenue per thousand requests for "
                "P01_NativeFeed by DSP. Which DSP had the largest absolute change in revenue per thousand requests?",
            ):
                reply = client.post(url + "/message", json={"message": question}).json()
                assert reply["metrics"]["answer_source"] == "RECORDED" and reply["metrics"]["model_attempts"] == []
                stored = client.get(url).json()["evidences"]
                facts = [stored[c["evidence_id"]]["structured_facts"] for c in reply["claims"]]
                assert any(f.get("executed_sql") and f["row_count"] == 4 and {"ctr_pct", "rpm_cny"} <= set(f["columns"])
                           and any(r.get("dsp_id") == "DSP_PartnerA" and r["rpm_cny"] == pytest.approx(-6.448732)
                                   for r in f["delta_values"].values()) for f in facts)


def test_unloaded_date_trap_refuses_without_substituting_active_window(tmp_path):
    from backend.v2.answers import extract_explicit_dates

    assert extract_explicit_dates("From 09:00 to 12:59 on December 6 and 7", 2026) == ["2026-12-06", "2026-12-07"]
    assert extract_explicit_dates("比较 12月6日和7日 09:00–12:59 的点击率", 2026) == ["2026-12-06", "2026-12-07"]
    assert extract_explicit_dates("revenue dropped 13.4% at 09:00–12:59", 2026) == []

    with client_for(tmp_path) as client:
        snap = start(client, "fixed_baseline", case_id="INC-154")
        url = f"{RUNS}/{snap['run_id']}/message"
        en = client.post(url, json={
            "message": "From 09:00 to 12:59 on December 10 and 11, compare CTR and revenue per thousand requests for P01_NativeFeed by DSP."
        }).json()
        assert en["metrics"]["answer_source"] == "DATE_BOUNDARY_GUARD"
        assert en["metrics"]["model_call_status"] == "NOT_REQUIRED"
        assert en["claims"] == []
        assert "2026-12-10" in en["assistant_message"] and "2026-12-11" in en["assistant_message"]

        zh = client.post(url, json={"message": "比较 12月10日和11日 09:00–12:59 的点击率"}).json()
        assert zh["metrics"]["answer_source"] == "DATE_BOUNDARY_GUARD"
        assert zh["metrics"]["model_call_status"] == "NOT_REQUIRED"
        assert "2026-12-10" in zh["assistant_message"] and "2026-12-11" in zh["assistant_message"]
