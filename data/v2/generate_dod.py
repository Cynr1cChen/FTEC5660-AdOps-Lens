"""Generate previous-day companions without modifying the frozen case inputs."""

import csv
import json
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

from data.generate_cases import write_csv
from data.schema import FUNNEL_KEY

DATA = Path(__file__).resolve().parents[1]


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file)
        return reader.fieldnames, list(reader)


def day_counts(rows, day):
    counts = defaultdict(lambda: [0, 0])
    for row in rows:
        if row["date"] == day:
            key = tuple(row[field] for field in FUNNEL_KEY[1:])
            counts[key][0] += int(row["requests"])
            counts[key][1] += int(row["impressions"])
    return counts


def move_log(row, day, old, new):
    key = tuple(row[field] for field in FUNNEL_KEY[1:])
    old_requests, _ = old[key]
    requests, impressions = new[key]
    if old[key] == new[key]:
        return {**row, "date": day}

    def scaled(field):
        return round(Fraction(int(row[field]) * requests, old_requests)) if old_requests else 0

    wins = min(requests, max(impressions, scaled("wins")))
    valid = min(requests, max(wins, scaled("valid_responses")))
    responses = min(requests, max(valid, scaled("responses")))
    timeouts = min(requests - responses, scaled("timeout_count"))
    filter_count = min(timeouts if row["top_filter_reason_code"] == "ERR_DSP_TIMEOUT"
                       else responses - valid, scaled("top_filter_count"))
    return {**row, "date": day, "wins": wins, "valid_responses": valid, "responses": responses,
            "timeout_count": timeouts, "top_filter_count": filter_count}


def generate(cases, output):
    for metadata_path in sorted(cases.glob("*/data_metadata.json")):
        directory = metadata_path.parent
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        current = metadata["anomaly_window"]["start_date"]
        old_day = metadata["comparison_windows"]["wow"]["start_date"]
        new_day = (date.fromisoformat(current) - timedelta(days=1)).isoformat()
        fields, metrics = read_csv(directory / "metrics_hourly.csv")
        companion = output / directory.name
        companion.mkdir(parents=True, exist_ok=True)
        previous = [row for row in metrics if row["date"] == new_day]
        if not previous:
            previous = [{**row, "date": new_day} for row in metrics if row["date"] == old_day]
            if not previous:
                raise ValueError(f"No same-case baseline for {directory.name}")
            write_csv(companion / "metrics_previous.csv", fields, previous)
        old = day_counts(metrics, old_day)
        new = day_counts(previous, new_day)
        for preset in sorted(directory.glob("sup_opt_*.csv")):
            fields, logs = read_csv(preset)
            if any(key not in old or key not in new for row in logs if row["date"] == old_day
                   for key in [tuple(row[column] for column in FUNNEL_KEY[1:])]):
                raise ValueError(f"Unmatched DoD supplement grain in {preset}")
            output_rows = [move_log(row, new_day, old, new) if row["date"] == old_day else row
                           for row in logs if row["date"] in {old_day, current}]
            write_csv(companion / preset.name, fields, output_rows)


if __name__ == "__main__":
    generate(DATA / "cases", DATA / "v2" / "dod")
