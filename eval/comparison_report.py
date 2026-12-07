"""Assemble one audited comparison. A new answer needs a fresh qualitative review."""
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from statistics import mean

from backend.evidence import verify_claim
from eval.comparison_reference import reference
from eval.comparison_v2 import CACHE, QUESTIONS
from eval.freeze import verify_heldout, verify_rules
from eval.protocol import ROOT, SCENARIOS
from eval.scoring import defaults

RESULTS = ROOT / "eval/results"
REVIEW = ROOT / "eval/comparison_review.json"
LABELS = {"fixed_baseline":"Fixed Pipeline", "unconstrained_llm":"Unconstrained LLM (Raw CSV)",
          "adops_lens":"AdOps Lens (Governed Agent)"}
CATEGORIES = ("data_quality_violation", "arithmetic_error", "causal_misattribution", "evidence_boundary_fabrication")


def receipts(prefix, branches=()):
    return [json.loads((CACHE / (name + ".json")).read_text()) for name in [prefix, *[prefix+"_"+s for s in branches]]]


def fingerprint(trials):
    return hashlib.sha256(json.dumps(trials, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def evaluated(key, trials, review):
    verdict = review[key]
    if verdict["receipt_sha256"] != fingerprint(trials):
        raise ValueError("Review the new receipt before publishing: "+key)
    audits = []
    for t in trials:
        if "metrics" in t:
            if not all(verify_claim(claim, t["evidence"]) for claim in t["claims"]):
                raise ValueError("Invalid evidence binding in "+key)
            metrics = t["metrics"]
            if metrics["model_used"] != "deepseek-flash" or metrics["model_call_status"] != "SUCCEEDED":
                raise ValueError("Not a completed DeepSeek trial: "+key)
            cited = {claim["evidence_id"] for claim in t["claims"]}
            audits.append({"answer":t["answer"],"claims":t["claims"],"metrics":metrics,
                           "cited_evidence":{eid:t["evidence"][eid] for eid in sorted(cited)}})
        else:
            if t["model"] != "deepseek-flash":
                raise ValueError("Unexpected raw baseline provider")
            audits.append(t)
    return {**verdict,"passed":verdict["error_type"] is None,"audit":audits,
            "latency_sec":round(sum(t["latency_sec"] for t in trials),3),
            "tokens":sum(t["metrics"]["model_tokens"] if "metrics" in t else t["tokens"] for t in trials),
            "tool_calls":sum(t.get("metrics",{}).get("model_tool_calls",0) for t in trials)}


def aggregate(rows, system):
    values = [row[system] for row in rows]
    passed = sum(x["passed"] for x in values)
    elapsed = [x["latency_sec"] for x in values if x.get("latency_sec") is not None]
    return {"passed":passed, "total":len(rows), "rate_pct":round(100*passed/len(rows),2),
            "mean_latency_sec":round(mean(elapsed),3) if elapsed else None,
            "total_tokens":sum(x.get("tokens",0) for x in values)}


def main():
    freeze = {"rules_sha256":verify_rules(), "heldout_sha256":verify_heldout()}
    frozen = json.loads((RESULTS/"summary.json").read_text())
    if frozen["freeze"] != freeze:
        raise ValueError("Historical standard suite no longer matches the verified lock")
    review = json.loads(REVIEW.read_text())
    standard = []
    for scenario in SCENARIOS[:7]:
        cid = scenario.case_id
        truth = defaults(cid, json.loads(scenario.truth_path.read_text()))
        old = next(x for x in frozen["cases"] if x["case_id"]==cid and x["split"]==scenario.split)
        item = {"case_id":cid,"split":scenario.split,"scenario":review["scenarios"][cid],"ground_truth":truth}
        for name, original in (("fixed_baseline","fixed_baseline"),("adops_lens","agent")):
            x = old["systems"][original]
            item[name] = {"passed":x["status"]=="PASSED", "note":"Imported frozen v1 WoW phases and checks",
                          "latency_sec":round(sum(p["elapsed_sec"] for p in x["phases"]),3),
                          "tokens":sum(p["model_tokens"] for p in x["phases"])}
        key="raw_"+cid
        item["unconstrained_llm"] = evaluated(key, receipts(key, scenario.presets),review["verdicts"])
        standard.append(item)
    adhoc = []
    for q in QUESTIONS:
        item = {**q, "reference":reference(q), "ground_truth_summary":review["references"][q["qid"]],
                "fixed_baseline":{"passed":False,"status":"UNSUPPORTED","note":"No ad-hoc interface; no timed trial."}}
        for prefix,name in (("raw","unconstrained_llm"),("lens","adops_lens")):
            key=prefix+"_"+q["qid"]
            item[name]=evaluated(key,receipts(key),review["verdicts"])
        adhoc.append(item)
    systems=[]
    for name,label in LABELS.items():
        a = aggregate(standard,name)
        if name!="unconstrained_llm":
            hist=next(x for x in frozen["systems"] if x["system"]==("agent" if name=="adops_lens" else name))
            a.update(mean_latency_sec=hist["execution_latency"]["mean_sec"],total_tokens=hist["api_tokens"])
        errors=Counter(row[name]["error_type"] for row in standard+adhoc if row[name].get("error_type"))
        verdicts = {"fixed_baseline":"7 standard tasks; ad-hoc interface unavailable.",
                    "unconstrained_llm":"Correct on some tasks; arithmetic errors dominate this sample.",
                    "adops_lens":"Inspect incomplete answers and interpretation errors in the item-level audit."}
        systems.append({"system":name,"label":label,"verdict":verdicts[name],"standard_7":a,
                        "adhoc_10":{**aggregate(adhoc,name),"supported":name!="fixed_baseline"},
                        "failure_breakdown":{k:errors[k] for k in CATEGORIES},
                        "other_failures":{k:v for k,v in errors.items() if k not in CATEGORIES}})
    checks=[("calendar_comparability","Causal Misattribution","test_calendar_warning_dashboard_snapshot_context"),
            ("missing_record_not_zero","Data Untrustworthy","test_missing_cohort_observed_zero_and_sql")]
    subprocess.run([sys.executable,"-m","pytest","-q",*["backend/tests/test_v2_runtime.py::"+x[2] for x in checks]],cwd=ROOT,check=True)
    report={"schema_version":1,"status":"complete","created_at_utc":datetime.now(timezone.utc).isoformat(),
            "model_used":"deepseek-flash","freeze":freeze,"systems":systems,"standard_cases":standard,
            "adhoc_questions":adhoc,"methods":review["methods"],
            "guardrail_unit_tests":[{"id":k,"category":cat,"status":"PASSED","summary":test} for k,cat,test in checks]}
    path=RESULTS/"comparison_v2.json"
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+"\n")
    os.replace(tmp,path)
    for row in systems:
        print(row["label"],row["standard_7"],row["adhoc_10"])

if __name__=="__main__":
    main()
