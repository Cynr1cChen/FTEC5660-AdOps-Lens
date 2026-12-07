"""Smoke-test the four-act demo on a running local server without calling a model."""
import argparse
from pathlib import Path
from time import monotonic, sleep

import httpx

QUESTIONS = (
    "比较 11月17日和18日 09:00–12:59 的 P01_NativeFeed，按 DSP 查点击率和千次请求收入，哪个 DSP 的千次请求收入变化最大？",
    "From 09:00 to 12:59 on November 17 and 18, compare CTR and revenue per thousand requests for "
    "P01_NativeFeed by DSP. Which DSP had the largest absolute change in revenue per thousand requests?",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exam-day", action="store_true", help="Upload the two staged December demo files")
    exam_day = parser.parse_args().exam_day
    case_id = "INC-154" if exam_day else "INC-001"
    questions = tuple(q.replace("11月17日和18日", "12月6日和7日").replace("November 17 and 18", "December 6 and 7")
                      for q in QUESTIONS) if exam_day else QUESTIONS
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=30, trust_env=False) as client:
        def get(path):
            return client.get(path).raise_for_status().json()

        def post(path, body):
            return client.post(path, json=body).raise_for_status().json()

        def settled(run_id):
            deadline = monotonic() + 25
            while monotonic() < deadline:
                snap = get(f"/api/investigations/{run_id}")
                if snap["status"] not in {"CREATED", "RUNNING"}:
                    return snap
                sleep(0.15)
            raise TimeoutError(run_id)

        assert client.get("/workbench/").status_code == 200
        assert get("/api/eval/comparison")["status"] == "complete"
        assert get("/api/dashboard/INC-005")["calendar_warning"]["kind"] == "WEEKDAY_WEEKEND_CROSS"
        assert get("/api/dashboard/INC-001")["calendar_warning"] is None
        if exam_day:
            assert get("/api/dashboard/INC-154")["calendar_warning"]["kind"] == "WEEKDAY_WEEKEND_CROSS"
        endpoint = "/api/investigations"
        parent = post(endpoint, {"case_id":case_id,"compare":"dod","mode":"replay","query":"Investigate the drop."})["run_id"]
        assert settled(parent)["status"] == "AWAITING_SUPPLEMENT"
        print("Round 1", parent)
        for i, team in ((1,"Ad_Mapping_Eng"), (2,"DSP_Latency_Eng")):
            url = f"{endpoint}/{parent}/supplement"
            if exam_day:
                filename = ("Log_A_Validation_Failure.csv", "Log_B_DSP_Timeout.csv")[i - 1]
                path = Path(__file__).resolve().parents[2] / "Demo_MidFunnel_Logs" / filename
                reply = client.post(url, files={"file": (filename, path.read_bytes(), "text/csv")}).raise_for_status().json()
            else:
                reply = post(url, {"preset_supplement_id": f"sup_opt_{i}"})
            child = reply["run_id"]
            snap = settled(child)
            assert snap["status"] == "COMPLETED" and team in str(snap["executive_summary"]["handoff"])
            assert snap["coverage_report"]["covered_keys_count"] == snap["coverage_report"]["expected_keys_count"] == 144
            for question in questions:
                msg = post(f"{endpoint}/{child}/message", {"message":question})
                assert msg["metrics"]["answer_source"] == "RECORDED" and msg["metrics"]["model_attempts"] == []
                evidence = get(f"{endpoint}/{child}")["evidences"]
                cited = [evidence[c["evidence_id"]]["structured_facts"] for c in msg["claims"]]
                assert any(f.get("executed_sql","").startswith("SELECT ") and f["sql_parameters"]
                           and f["row_count"] == 4 and "ctr_pct" in f["columns"] for f in cited)
                assert any(abs(row["rpm_cny"] + 6.448732) < 1e-5 for f in cited
                           for row in f.get("delta_values",{}).values() if row.get("dsp_id") == "DSP_PartnerA")
            print(f"Branch {i}", child, team, "EN + ZH recorded SQL verified")

if __name__=="__main__":
    main()
