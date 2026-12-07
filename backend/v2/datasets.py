"""Add the monitor's previous-day inputs alongside the frozen benchmark cases."""

from datetime import date, timedelta

from backend.datasets import CASE_ID, ROOT, Dataset, catalogue, comparison_window

CASES = ROOT / "data" / "cases"
DOD = ROOT / "data" / "v2" / "dod"
CALENDAR = ROOT / "data" / "v2" / "calendar"


class MonitorDataset(Dataset):
    def __init__(self, path, companion, mode=None):
        self.companion = companion
        super().__init__(path, mode)
        windows = self.metadata["comparison_windows"]
        if companion and (companion / "metrics_previous.csv").is_file():
            day = date.fromisoformat(self.metadata["anomaly_window"]["start_date"]) - timedelta(days=1)
            windows["dod"] = {"start_date": day.isoformat(), "end_date": day.isoformat(),
                              "label": day.strftime("%Y-%m-%d (%a)")}
        if "dod" in windows:
            self.metadata["compare_mode_used"] = "dod"
            self.comparison = comparison_window(self.metadata, mode)

    def _load_metrics(self):
        super()._load_metrics()
        previous = self.companion / "metrics_previous.csv" if self.companion else None
        partition = self.metadata.get("previous_partition")
        if partition:
            if not CASE_ID.fullmatch(partition):
                raise ValueError("Invalid previous-day partition")
            previous = self.path.parent / partition / "metrics_hourly.csv"
            if not previous.is_file():
                raise FileNotFoundError(previous)
        if previous and previous.is_file():
            fields = self.db.execute("DESCRIBE metrics").fetchall()
            columns = ", ".join(f"'{field}': '{kind}'" for field, kind, *_ in fields)
            self.db.execute(f"INSERT INTO metrics BY NAME SELECT * FROM "
                            f"read_csv(?, header=true, columns={{{columns}}})", [str(previous)])

    @property
    def baseline_origin(self):
        if "previous_partition" in self.metadata:
            return "OPERATIONAL_PREVIOUS_DAY"
        if self.comparison.mode == "dod" and self.companion and (self.companion / "metrics_previous.csv").is_file():
            return "SYNTHETIC_SAME_CASE_BASELINE"
        return "CASE_INPUT"


def monitor_catalogue(cases, dod, calendar=None):
    result = catalogue(cases)
    for entry in result:
        modes = entry["supported_compare_modes"]
        if "dod" not in modes and dod and (dod / entry["case_id"] / "metrics_previous.csv").is_file():
            modes.append("dod")
        entry["default_compare_mode"] = "dod" if "dod" in modes else modes[0]
    if calendar:
        # Keep historical IDs discoverable. The date picker uses the final entry
        # for a date, so the operational series takes precedence on overlapping days.
        for entry in catalogue(calendar):
            result.append({**entry, "default_compare_mode": "dod", "series": "operational"})
    return result
