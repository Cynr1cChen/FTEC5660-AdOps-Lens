"""Independent business references from summed base counts, separate from runtime query helpers."""
from backend.v2.datasets import CASES, DOD, MonitorDataset

# placement, DSP, grouping columns, inclusive hour intervals
FEED = "P01_NativeFeed"
PARTNER = "DSP_PartnerA"
CUTS = {
    "Q01": (FEED, None, ["dsp_id"], [(9, 12)]),
    "Q02": (FEED, PARTNER, [], [(0, 8)]),
    "Q03": (FEED, "DSP_InHouse", [], [(14, 23)]),
    "Q04": ("P03_RewardVideo", None, ["dsp_id"], [(0, 23)]),
    "Q05": (FEED, None, ["media_type"], [(9, 17)]),
    "Q06": (FEED, PARTNER, ["media_type"], [(0, 23)]),
    "Q07": ("P02_Splash", None, ["campaign_tier"], [(7, 12), (13, 23)]),
    "Q08": (None, None, ["placement_id", "dsp_id"], [(13, 23)]),
}


def reference(q):
    cid = q["case_id"]
    with MonitorDataset(CASES / cid, DOD / cid, q["compare"]) as ds:
        if q["qid"] == "Q10":
            columns = [r[0] for r in ds.db.execute("DESCRIBE metrics").fetchall()]
            assert not set(columns) & {"landing_page_load_time_ms", "conversions", "post_click_conversion_rate"}
            return {"unavailable":["landing_page_load_time_ms", "post-click conversion rate"], "columns": columns}
        if q["qid"] == "Q09":
            return [row for row in ds.read_changes()
                    if row["scope_placement"] in (FEED, "*") and row["timestamp"].startswith("2026-11-18")
                    and "08:00" <= row["timestamp"][11:16] <= "15:00"]
        placement, dsp, groups, windows = CUTS[q["qid"]]
        cols = ", ".join(["date", *groups])
        where = "date IN (?,?) AND project_id=? AND hour BETWEEN ? AND ?"
        filters = {k:v for k,v in (("placement_id",placement),("dsp_id",dsp)) if v}
        where += "".join(f" AND {k}=?" for k in filters)
        # The benchmark inputs for these questions have no duplicate or invalid metric rows.
        sql = (f"SELECT {cols}, sum(requests) AS requests, sum(impressions) AS impressions, "
               f"sum(clicks) AS clicks, sum(estimated_revenue_cny) AS revenue FROM metrics "
               f"WHERE {where} GROUP BY {cols} ORDER BY {cols}")
        result = []
        for start, end in windows:
            params = [ds.comparison.baseline, ds.comparison.current, ds.metadata["project_id"], start, end, *filters.values()]
            for row in ds.rows(sql, params):
                clicks, imps, req, rev = (row[k] for k in ("clicks","impressions","requests","revenue"))
                row.update(hour_start=start, hour_end=end, ctr_pct=round(100*clicks/imps,6) if imps else None,
                           rpm_cny=round(1000*rev/req,6) if req else None,
                           ipr_pct=round(100*imps/req,6) if req else None,
                           ecpm_cny=round(1000*rev/imps,6) if imps else None)
                result.append(row)
        return result
