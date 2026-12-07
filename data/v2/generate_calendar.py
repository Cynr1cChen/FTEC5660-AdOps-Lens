"""Build the operational calendar from synthetic templates. Each date owns its hourly facts."""
import json
from datetime import date, timedelta
from decimal import Decimal
from math import cos, pi, sin

from data.generate_cases import write_csv
from data.schema import BASE_KEY, BASE_METRICS, CHANGE_FIELDS
from data.v2.generate_dod import DATA, read_csv

START = date(2026, 10, 15)
END = date(2026, 12, 7)
DAY = timedelta(days=1)
CALENDAR = DATA / "v2" / "calendar"
FEATURED = {
    date(2026, 10, 23): "INC-002",
    date(2026, 11, 2): "INC-004",
    date(2026, 11, 12): "INC-005",
    date(2026, 11, 24): "INC-006",
    date(2026, 12, 2): "INC-007",
    END: "INC-001",
}


def calendar_id(day):
    return f"INC-{101 + (day - START).days}"


def window(day):
    return {"start_date": day.isoformat(), "end_date": day.isoformat(), "label": day.strftime("%Y-%m-%d (%a)")}


def template(case):
    path = DATA / "cases" / case
    meta = json.loads((path / "data_metadata.json").read_text())
    old = date.fromisoformat(meta["anomaly_window"]["start_date"])
    previous = old - DAY
    _, rows = read_csv(path / "metrics_hourly.csv")
    baseline = [r for r in rows if r["date"] == previous.isoformat()]
    if not baseline:
        _, baseline = read_csv(DATA / "v2/dod" / case / "metrics_previous.csv")
    return meta, old, baseline, [r for r in rows if r["date"] == old.isoformat()]


def ordinary_volume(day):
    i = (day - START).days
    # Keep daily moves inside the reference band, with a modest weekend dip.
    return 1 + .010 * sin(2 * pi * i / 17) + .006 * cos(2 * pi * i / 7) - .012 * (day.weekday() >= 5)


def generate(output=CALENDAR):
    templates = {case: template(case) for case in FEATURED.values()}
    # The first selectable day still needs a real previous-day partition.
    for i in range(-1, (END - START).days + 1):
        day = START + i * DAY
        directory = output / calendar_id(day)
        directory.mkdir(parents=True, exist_ok=True)
        case = FEATURED.get(day) or FEATURED.get(day + DAY) or "INC-001"
        meta, old, baseline, affected = templates[case]
        event = day in FEATURED
        exact = event or day + DAY in FEATURED
        daily_rows = []
        for original in affected if event else baseline:
            row = {**original, "date": day.isoformat()}
            if not exact:
                factor = Decimal(str(ordinary_volume(day)))
                for key in ("requests", "impressions", "clicks"):
                    row[key] = round(int(row[key]) * factor)
                row["estimated_revenue_cny"] = (Decimal(row["estimated_revenue_cny"]) * factor).quantize(Decimal(".01"))
            daily_rows.append(row)
        write_csv(directory / "metrics_hourly.csv", (*BASE_KEY, *BASE_METRICS), daily_rows)
        if day < START:
            continue
        changes = []
        if event:
            _, changes = read_csv(DATA / "cases" / case / "change_logs.csv")
            for row in changes:
                row["change_id"] = row["change_id"].replace(old.strftime("%m%d"), day.strftime("%m%d"))
                row["timestamp"] = row["timestamp"].replace(old.isoformat(), day.isoformat())
            for preset in meta["preset_supplements"]:
                fields, logs = read_csv(DATA / "v2/dod" / case / f"{preset}.csv")
                for row in logs:
                    row["date"] = (date.fromisoformat(row["date"]) + (day - old)).isoformat()
                write_csv(directory / f"{preset}.csv", fields, logs)
        write_csv(directory / "change_logs.csv", CHANGE_FIELDS, changes)
        previous = window(day - DAY)
        updated = {**meta, "case_id": directory.name, "anomaly_window": window(day), "baseline_window": previous,
                   "comparison_windows": {"dod": previous}, "compare_mode_used": "dod",
                   "previous_partition": calendar_id(day - DAY),
                   "table_freshness_status": meta["table_freshness_status"] if event else "COMPLETE",
                   "preset_supplements": meta["preset_supplements"] if event else []}
        (directory / "data_metadata.json").write_text(json.dumps(updated, indent=2) + "\n")


if __name__ == "__main__":
    generate()
