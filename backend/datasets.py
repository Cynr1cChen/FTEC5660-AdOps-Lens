"""Read-only SQL access to one synthetic case and its comparison windows."""

import csv
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import duckdb

from data.schema import BASE_KEY, BASE_METRICS, DIMENSIONS, FUNNEL_COUNTS, FUNNEL_KEY

ROOT = Path(__file__).resolve().parents[1]
CASE_ID = re.compile(r"(?:INC-[0-9]{3}|REG-OFFSET-2X2)")
TOTAL_FIELDS = ("requests", "impressions", "clicks", "revenue_cny")
BASE_TOTALS = dict.fromkeys(TOTAL_FIELDS, 0)


@dataclass(frozen=True)
class Comparison:
    mode: str
    baseline_window: dict
    current_window: dict
    fallback_note: str | None

    @property
    def baseline(self):
        return self.baseline_window["start_date"]

    @property
    def current(self):
        return self.current_window["start_date"]

    @property
    def label(self):
        return f"{self.current} vs {self.baseline}"


def comparison_window(metadata, requested=None):
    default = metadata.get("compare_mode_used", "wow")
    choices = metadata.get("comparison_windows", {default: metadata["baseline_window"]})
    if requested is not None and requested not in choices:
        fallback = f"{requested.upper()} is unavailable for this dataset. Using {default.upper()}."
    else:
        fallback = None
    mode = requested if requested in choices else default
    return Comparison(mode, choices[mode], metadata["anomaly_window"], fallback)


def case_directory(root, case_id):
    if not CASE_ID.fullmatch(case_id):
        raise FileNotFoundError(case_id)
    path = root / case_id
    if not (path / "data_metadata.json").is_file():
        raise FileNotFoundError(case_id)
    return path


def catalogue(root):
    cases = []
    for path in root.glob("*/data_metadata.json"):
        case_id = path.parent.name
        if not CASE_ID.fullmatch(case_id):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        day = data["anomaly_window"]["start_date"]
        label = f"{day} · {case_id}" if case_id == "REG-OFFSET-2X2" else day
        default = data.get("compare_mode_used", "wow")
        cases.append({
            "case_id": case_id, "date_label": data["anomaly_window"]["label"],
            "project_id": data["project_id"], "freshness": data["table_freshness_status"],
            "label_en": label, "label_zh": label,
            "supported_compare_modes": list(data.get("comparison_windows", {default: {}})),
        })
    return sorted(cases, key=lambda item: item["case_id"])


def scope_name(scope):
    return " × ".join(scope.values()) if scope else "Project total"


def scope_grain(scope):
    return " × ".join(scope) if scope else "project"


def public_value(value):
    return float(value) if isinstance(value, Decimal) else value


class Dataset:
    def __init__(self, path: Path, mode=None):
        self.path = path
        self.metadata = json.loads((path / "data_metadata.json").read_text(encoding="utf-8"))
        self.comparison = comparison_window(self.metadata, mode)
        self.db = duckdb.connect(":memory:", config={"threads": 1})
        try:
            self._load_metrics()
        except Exception:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    @property
    def aligned_requests(self):
        return (self.metadata["request_counting_unit"] == "single_route_routed_requests"
                and self.metadata["fanout_1_to_n_dsp"] is False)

    def _load_metrics(self):
        file = self.path / "metrics_hourly.csv"
        with file.open(encoding="utf-8-sig", newline="") as stream:
            header = next(csv.reader(stream))
        types = {key: "VARCHAR" for key in BASE_KEY}
        types["hour"] = "INTEGER"
        types.update(dict.fromkeys((*BASE_METRICS, *FUNNEL_COUNTS, "conversions"), "BIGINT"))
        types["estimated_revenue_cny"] = "DECIMAL(18, 2)"
        if len(header) != len(set(header)) or set((*BASE_KEY, *BASE_METRICS)) - set(header) or set(header) - types.keys():
            raise ValueError("Invalid hourly metrics header")
        columns = ", ".join(f"'{column}': '{types[column]}'" for column in header)
        self.db.execute(
            f"CREATE TABLE metrics AS SELECT * FROM read_csv(?, header=true, columns={{{columns}}})",
            [str(file)],
        )
        self.optional_fields = tuple(field for field in (*FUNNEL_COUNTS, "conversions") if field in header)
        primary_key = ", ".join(BASE_KEY)
        # Exclude all members of ambiguous duplicates from displayed provisional totals.
        # The quality check evaluates the original rows and prevents diagnosis on this dataset.
        self.db.execute(f"""
            CREATE VIEW clean_metrics AS
            SELECT * FROM metrics
            QUALIFY count(*) OVER (PARTITION BY {primary_key}) = 1
        """)

    def rows(self, sql, parameters=()):
        result = self.db.execute(sql, parameters)
        names = [col[0] for col in result.description]
        return [dict(zip(names, map(public_value, row), strict=True)) for row in result.fetchall()]

    def where(self, scope=None):
        scope = scope or {}
        if any(key not in BASE_KEY[3:] for key in scope):
            raise ValueError("Unsupported metric filter")
        clauses = "".join(f" AND {key} = ?" for key in scope)
        return "date IN (?, ?) AND project_id = ?" + clauses, [
            self.comparison.baseline, self.comparison.current, self.metadata["project_id"], *scope.values()
        ]

    def grouped(self, grouping=(), scope=None):
        if any(column not in BASE_KEY for column in grouping):
            raise ValueError("Unsupported grouping")
        groups = ", ".join(("date", *grouping))
        where, parameters = self.where(scope)
        optional = "".join(
            f", CASE WHEN count({field}) = count(*) THEN sum({field}) END AS {field}"
            for field in self.optional_fields
        )
        return self.rows(f"""
            SELECT {groups}, sum(requests) AS requests, sum(impressions) AS impressions,
                sum(clicks) AS clicks, sum(estimated_revenue_cny) AS revenue_cny{optional}
            FROM clean_metrics WHERE {where}
            GROUP BY {groups} ORDER BY {groups}
        """, parameters)

    def totals(self, scope=None):
        by_date = {row["date"]: row for row in self.grouped(scope=scope)}
        return (
            by_date.get(self.comparison.baseline, BASE_TOTALS.copy()),
            by_date.get(self.comparison.current, BASE_TOTALS.copy()),
        )

    def coarse_rows(self, scope=None):
        return {tuple(row[column] for column in FUNNEL_KEY): row
                for row in self.grouped(FUNNEL_KEY[1:], scope)}

    def data_checks(self):
        where, parameters = self.where()
        hours = self.rows(f"SELECT DISTINCT date, hour FROM metrics WHERE {where}", parameters)
        both_days = (self.comparison.baseline, self.comparison.current)
        expected = set(range(self.metadata["expected_hours_per_day"]))
        missing = {
            day: sorted(expected - {row["hour"] for row in hours if row["date"] == day})
            for day in both_days
        }
        raw_key = ", ".join(BASE_KEY)
        duplicate_keys = self.rows(f"""
            SELECT count(*) AS count FROM (
                SELECT {raw_key} FROM metrics WHERE {where} GROUP BY {raw_key} HAVING count(*) > 1
            )
        """, parameters)[0]["count"]
        invalid = self.rows(f"""
            SELECT count(*) AS count FROM metrics WHERE {where} AND (
                hour NOT BETWEEN 0 AND 23 OR hour IS NULL OR requests IS NULL OR impressions IS NULL OR
                clicks IS NULL OR estimated_revenue_cny IS NULL OR requests < 0 OR (? AND requests < impressions) OR
                impressions < clicks OR clicks < 0 OR estimated_revenue_cny < 0 OR
                (impressions = 0 AND estimated_revenue_cny > 0)
            )
        """, [*parameters, self.aligned_requests])[0]["count"]
        return {
            "expected_hours": len(expected),
            "actual_hours": len(expected) - len(missing[self.comparison.current]),
            "missing_hours_by_date": missing, "duplicate_keys": duplicate_keys, "invalid_metric_rows": invalid,
        }

    def resolve_focus(self, focus):
        if not focus:
            return {}
        fields = DIMENSIONS[focus["dimension"]]
        values = focus["segment"].split(" × ") if len(fields) > 1 else [focus["segment"]]
        scope = dict(zip(fields, values, strict=True))
        if not self.grouped(scope=scope):
            raise ValueError("The selected slice does not exist in this comparison")
        return scope

    def read_changes(self):
        with (self.path / "change_logs.csv").open(encoding="utf-8", newline="") as file:
            return list(csv.DictReader(file))
