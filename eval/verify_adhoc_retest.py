"""Recheck the published follow-up receipts against the base CSVs, without an API call."""
import csv
import json
from collections import defaultdict
from decimal import Decimal
from math import isclose

from backend.evidence import verify_claim
from eval.protocol import ROOT


def raw_aggregate(question, params):
    case_id = question["case_id"]
    files = (ROOT / "data/cases" / case_id / "metrics_hourly.csv",
             ROOT / "data/v2/dod" / case_id / "metrics_previous.csv")
    groups = ["date", *params["group_by"]]
    totals = defaultdict(lambda: [0, 0, 0, Decimal(0)])
    for file in files:
        if not file.exists():
            continue
        with file.open() as stream:
            for row in csv.DictReader(stream):
                if row["date"] not in params["dates"] or not params["hour_start"] <= int(row["hour"]) <= params["hour_end"]:
                    continue
                if any(row[field] != value for field, value in params["scope"].items()):
                    continue
                key = tuple(int(row[field]) if field == "hour" else row[field] for field in groups)
                counts = totals[key]
                for index, field in enumerate(("requests", "impressions", "clicks")):
                    counts[index] += int(row[field])
                counts[3] += Decimal(row["estimated_revenue_cny"])

    result = []
    for key, (requests, impressions, clicks, revenue) in sorted(totals.items()):
        result.append({
            **dict(zip(groups, key, strict=True)),
            "requests": requests, "impressions": impressions, "clicks": clicks, "revenue_cny": float(revenue),
            "ctr_pct": round(100 * clicks / impressions, 6) if impressions else None,
            "ipr_pct": round(100 * impressions / requests, 6) if requests else None,
            "ecpm_cny": round(float(1000 * revenue / impressions), 6) if impressions else None,
            "rpm_cny": round(float(1000 * revenue / requests), 6) if requests else None,
        })
    return result


def main():
    report = json.loads((ROOT / "eval/results/adhoc_revision.json").read_text())
    tasks = {q["qid"]: q for q in report["tasks"]}
    for build in report["rounds"]:
        assert sorted(item["qid"] for item in build["items"]) == sorted(tasks)
        for item in build["items"]:
            assert all(verify_claim(c, item["evidence"]) for c in item["claims"])
            for ev in item["evidence"].values():
                facts = ev["structured_facts"]
                if ev["tool_name"] != "query_metrics_sql" or facts["source"] != "metrics":
                    continue
                expected = raw_aggregate(tasks[item["qid"]], ev["query_params"])
                actual = list(facts["row_values"].values())
                assert len(actual) == min(len(expected), 100)
                for row, ref in zip(actual, expected):
                    for col, value in row.items():
                        same = (isclose(value, ref[col], rel_tol=0, abs_tol=1.1e-6)
                                if isinstance(value, (int, float)) else value == ref[col])
                        assert same, (item["qid"], col, value, ref[col])
        print(f"Verified evidence bindings and base CSV metric rows for build {build['build']}")


if __name__ == "__main__":
    main()
