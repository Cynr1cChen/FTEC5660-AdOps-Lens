"""Execute typed, case-scoped queries and expose the results as ordinary evidence."""

import re
from datetime import date
from decimal import Decimal
from threading import Timer
from typing import Annotated, Literal

from duckdb import InterruptException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from backend.datasets import scope_name
from backend.evidence import (
    FILTERS, MAX_TOOL_QUERIES, MODEL_TOOLS, QUALITY_SPEC, ToolSession, tool_spec,
)
from backend.investigation import BLOCKING_GATES
from data.schema import CHANGE_FIELDS

from .datasets import MonitorDataset

QUERY = "query_metrics_sql"
MAX_ROWS = 100
QUERY_TIMEOUT_SEC = 2.0
Dimension = Literal["placement_id", "dsp_id", "media_type", "delivery_path", "campaign_tier", "hour"]
Filter = Literal["placement_id", "dsp_id", "media_type", "delivery_path", "campaign_tier"]
Metric = Literal["requests", "impressions", "clicks", "revenue_cny", "ctr_pct", "ecpm_cny", "ipr_pct", "rpm_cny"]
METRICS = {
    "requests": "sum(requests)",
    "impressions": "sum(impressions)",
    "clicks": "sum(clicks)",
    "revenue_cny": "sum(estimated_revenue_cny)",
    "ctr_pct": "round(100.0 * sum(clicks) / nullif(sum(impressions), 0), 6)",
    "ecpm_cny": "round(1000.0 * sum(estimated_revenue_cny) / nullif(sum(impressions), 0), 6)",
    "ipr_pct": "round(100.0 * sum(impressions) / nullif(sum(requests), 0), 6)",
    "rpm_cny": "round(1000.0 * sum(estimated_revenue_cny) / nullif(sum(requests), 0), 6)",
}
DEFINITIONS = {
    "revenue_cny": "Estimated ad revenue in CNY",
    "ctr_pct": "100 × sum(clicks) / sum(impressions)",
    "ecpm_cny": "CNY of estimated revenue per 1,000 impressions",
    "ipr_pct": "100 × sum(impressions) / sum(single-route requests)",
    "rpm_cny": "CNY of estimated revenue per 1,000 single-route requests",
}
CHANGE_SCOPE = {"placement_id": "scope_placement", "dsp_id": "scope_dsp", "media_type": "scope_media_type"}
Hour = Annotated[int, Field(strict=True, ge=0, le=23)]
ScopeValue = Annotated[str, Field(min_length=1, max_length=120)]


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: Literal["metrics", "change_logs"] = "metrics"
    metrics: list[Metric] | None = Field(default=None, min_length=1, max_length=len(METRICS))
    group_by: list[Dimension] = Field(default_factory=list, max_length=len(FILTERS) + 1)
    scope: dict[Filter, ScopeValue] | None = None
    dates: list[date] | None = Field(default=None, min_length=1, max_length=3)
    supporting_evidence_only: bool = False
    rank_by_abs_change: Metric | None = None
    requested_members: dict[Filter, list[ScopeValue]] = Field(default_factory=dict,
        description="Explicitly named members to check for presence per grouping dimension, even if absent on both days.")
    check_fields: list[Annotated[str, Field(min_length=1, max_length=96)]] = Field(default_factory=list, max_length=12,
        description="Requested measures outside the supported metric enum. Preserve their names to check availability.")
    hour_start: Hour = 0
    hour_end: Hour = 23
    minute_start: Annotated[int, Field(strict=True, ge=0, le=59)] = 0
    minute_end: Annotated[int, Field(strict=True, ge=0, le=59)] = 59

    @model_validator(mode="after")
    def valid_request(self):
        if self.source != "change_logs" and (self.minute_start, self.minute_end) != (0, 59):
            raise ValueError("Metric records only support whole hours")
        if (self.hour_start, self.minute_start) > (self.hour_end, self.minute_end):
            raise ValueError("hour_start must be no later than hour_end")
        for items in (self.metrics, self.group_by, self.dates):
            if items and len(items) != len(set(items)):
                raise ValueError("Remove repeated metrics, dates or group fields")
        if self.rank_by_abs_change and self.rank_by_abs_change not in (self.metrics or []):
            raise ValueError("Include the ranking metric in metrics")
        if any(k not in self.group_by or len(v) > 32 for k, v in self.requested_members.items()):
            raise ValueError("Requested members require a grouped dimension and at most 32 values per dimension")
        if self.source == "change_logs" and (self.check_fields or self.rank_by_abs_change or self.requested_members):
            raise ValueError("Field availability, ranking and member checks apply to metrics")
        if self.source == "change_logs" and (
            self.metrics or self.group_by or (self.scope and self.scope.keys() - CHANGE_SCOPE.keys())
        ):
            raise ValueError("Change logs support only placement, DSP, media, date and hour filters")
        return self


QUERY_SPEC = tool_spec(
    QUERY,
    "Query the active synthetic case for an ad-hoc metric or cross-slice, e.g. CTR or RPM over a local hour "
    "range grouped by media_type and campaign_tier. Supply structured arguments only. Dates default to both run "
    "windows, include a date in ISO format to select it, and results are always grouped by date. Omit scope to "
    "use the active slice, or send {} for the project. Rates use summed numerators and denominators. Use "
    "source=change_logs for timestamped rows, and search_change_logs for timing versus the anomaly onset. "
    "Two selected dates include matched-cohort deltas and largest_absolute_change when uncapped.",
    Query.model_json_schema()["properties"],
)


def model_tools(run):
    return [QUALITY_SPEC] if run["data_gate"] in BLOCKING_GATES else [QUERY_SPEC, *MODEL_TOOLS]


def query_dates(dataset, requested):
    comparison = dataset.comparison
    defaults = [comparison.baseline, comparison.current]
    dates = sorted(day.isoformat() for day in requested) if requested else defaults
    remaining = set(dates) - set(defaults)
    if not remaining:
        return dates
    for mode, window in dataset.metadata["comparison_windows"].items():
        day = window["start_date"]
        if day not in remaining:
            continue
        with MonitorDataset(dataset.path, dataset.companion, mode) as other:
            quality = other.data_checks()
            if any(quality["missing_hours_by_date"].values()) or quality["duplicate_keys"] or quality["invalid_metric_rows"]:
                raise ValueError(f"The comparison involving {day} has incomplete or ambiguous data.")
        remaining.remove(day)
    if remaining:
        raise ValueError("Use only loaded same-case dates: " + ", ".join(sorted({
            comparison.current, *(window["start_date"] for window in dataset.metadata["comparison_windows"].values()),
        })))
    return dates


def metric_rows(dataset, spec, scope, dates):
    groups = ", ".join(("date", *spec.group_by))
    metric_names = spec.metrics or ([] if spec.check_fields else list(METRICS)[:4])
    expressions = {
        key: "NULL" if key in {"ipr_pct", "rpm_cny"} and not dataset.aligned_requests else METRICS[key]
        for key in metric_names
    }
    aggregates = ", ".join(f"{expression} AS {name}" for name, expression in expressions.items())
    marks = ", ".join("?" for _ in dates)
    filters = "".join(f" AND {key} = ?" for key in scope)
    sql = (f"SELECT {groups}{', ' + aggregates if aggregates else ''} FROM clean_metrics WHERE date IN ({marks}) AND project_id = ? "
           f"AND hour BETWEEN ? AND ?{filters} GROUP BY {groups} ORDER BY {groups} LIMIT {MAX_ROWS + 1}")
    parameters = [*dates, dataset.metadata["project_id"], spec.hour_start, spec.hour_end, *scope.values()]
    return ["date", *spec.group_by, *metric_names], sql, parameters


CLOCK_RANGE = re.compile(
    r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)\s*(?:[-–—至到]|to\b|and\b)\s*"
    r"([01]?\d|2[0-3]):([0-5]\d)(?![\d:])", re.I,
)


def explicit_log_window(question, args):
    # A unique, explicit local clock range supplies the minute precision of an
    # otherwise correctly selected hour pair. Leave distinct windows to the planner.
    matches = CLOCK_RANGE.findall(question)
    if len(matches) == 1:
        start, minute_start, end, minute_end = map(int, matches[0])
        if (args.get("hour_start", 0), args.get("hour_end", 23)) == (start, end):
            return {**args, "minute_start": minute_start, "minute_end": minute_end}
    return args


def change_rows(dataset, spec, scope, dates):
    dataset.db.read_csv(str(dataset.path / "change_logs.csv"), all_varchar=True).create_view(
        "case_change_logs", replace=True)
    marks = ", ".join("?" for _ in dates)
    columns = ", ".join(CHANGE_FIELDS)
    local_time = "timezone(?, CAST(timestamp AS TIMESTAMPTZ))"
    filters = "".join(f" AND {CHANGE_SCOPE[key]} IN ('*', ?)" for key in scope)
    start = spec.hour_start * 60 + spec.minute_start
    end = spec.hour_end * 60 + spec.minute_end
    sql = (f"WITH dated_logs AS (SELECT *, {local_time} AS local_ts FROM case_change_logs) "
           f"SELECT {columns} FROM dated_logs "
           f"WHERE CAST(local_ts AS DATE) IN ({marks}) AND hour(local_ts)*60+minute(local_ts) BETWEEN ? AND ?{filters} "
           f"ORDER BY CAST(timestamp AS TIMESTAMPTZ), change_id LIMIT {MAX_ROWS + 1}")
    zone = dataset.metadata["timezone"]
    return list(CHANGE_FIELDS), sql, [zone, *dates, start, end, *scope.values()]


def unmatched_cohorts(rows, dates, grouping, scope, requested_members=None):
    present = {}
    for row in rows:
        cohort = tuple(row[key] for key in grouping)
        present.setdefault(cohort, set()).add(row["date"])
    absent = []
    for field, members in (requested_members or {}).items():
        observed = {row[field] for row in rows}
        absent.extend({"cohort": {field: member}, "present_dates": [], "missing_dates": list(dates),
                       "interpretation": "MISSING_RECORD_NOT_ZERO"}
                      for member in dict.fromkeys(members) if member not in observed)
    if not present and not absent:
        return [{"cohort": scope, "present_dates": [], "missing_dates": list(dates),
                 "interpretation": "MISSING_RECORD_NOT_ZERO"}]
    return absent + [{"cohort": dict(zip(grouping, key)), "present_dates": sorted(found),
             "missing_dates": sorted(set(dates) - found), "interpretation": "MISSING_RECORD_NOT_ZERO"}
            for key, found in present.items() if set(dates) - found]


def compare_rows(rows, dates, columns, grouping):
    if len(dates) != 2:
        return {}
    before, after = dates
    cohorts = {}
    for row in rows:
        key = tuple(row[field] for field in grouping)
        cohorts.setdefault(key, {})[row["date"]] = row
    changes = {}
    for key, pair in cohorts.items():
        if before not in pair or after not in pair:
            continue
        deltas = {}
        for metric in columns:
            if metric in METRICS and (old := pair[before][metric]) is not None and (new := pair[after][metric]) is not None:
                deltas[metric] = new - old if isinstance(new, int) and isinstance(old, int) else float(
                    Decimal(str(new)) - Decimal(str(old)))
        if deltas:
            changes[f"d{len(changes) + 1:02d}"] = {
                "baseline_date": before, "current_date": after,
                **dict(zip(grouping, key, strict=True)), **deltas,
            }
    return changes


class QuerySession(ToolSession):
    def dispatch(self, name, args, default_scope):
        if name != QUERY:
            return super().dispatch(name, args, default_scope)
        if self.run["data_gate"] in BLOCKING_GATES:
            raise ValueError("Check data completeness before querying metrics or changes.")
        try:
            spec = Query.model_validate(args)
        except ValidationError as exc:
            details = "; ".join(f"{'.'.join(map(str, issue['loc'])) or 'query'}: {issue['msg']}"
                                for issue in exc.errors(include_input=False, include_context=False)[:3])
            raise ValueError(details) from exc
        default = default_scope if spec.source == "metrics" else {
            key: value for key, value in default_scope.items() if key in CHANGE_SCOPE
        }
        scope = dict(sorted((default if spec.scope is None else spec.scope).items()))
        dates = query_dates(self.dataset, spec.dates)
        signature = (QUERY, spec.model_dump_json(exclude={"scope", "dates"}), tuple(scope.items()), tuple(dates))
        if signature in self.cache:
            return self.cache[signature]
        if len(self.cache) >= MAX_TOOL_QUERIES:
            raise ValueError("Snapshot tool budget reached")

        query = metric_rows if spec.source == "metrics" else change_rows
        params = {**spec.model_dump(mode="json", exclude={"scope", "dates"}), "dates": dates, "scope": scope,
                  "case_id": self.run["case_id"], "compare": self.dataset.comparison.mode, "origin": "model"}
        if self.emit:
            self.emit("tool_called", {"tool_name": QUERY, "query_params": params})
        columns, sql, parameters = query(self.dataset, spec, scope, dates)
        timer = Timer(QUERY_TIMEOUT_SEC, self.dataset.db.interrupt)
        timer.start()
        try:
            matches = self.dataset.rows(sql, parameters)
        except InterruptException as exc:
            raise ValueError("The query exceeded its time limit. Reduce the date or grouping scope.") from exc
        finally:
            timer.cancel()
            timer.join()
        truncated = len(matches) > MAX_ROWS
        rows = {f"r{index:02d}": row for index, row in enumerate(matches[:MAX_ROWS], 1)}
        row_count = len(rows)
        window = ", ".join(dates)
        grain = (" × ".join(("date", *spec.group_by)) if spec.source == "metrics" else "change log entry")
        segment = scope_name(scope)
        noun = "metric" if spec.source == "metrics" else "change-log"
        summary = f"{segment}, {window}: {row_count} {noun} rows in the selected hour range."
        if truncated:
            summary += " Output truncated. Narrow the filters or grouping for the entire result."
        facts = {
            "executed_sql": sql, "sql_parameters": parameters, "unmatched_cohorts": [], "missing_record_note": None,
            "source": spec.source, "columns": columns, "row_count": row_count, "truncated": truncated,
            "rows": [{"row_id": key, **row} for key, row in rows.items()], "row_values": rows,
            "metric_definitions": {key: DEFINITIONS[key] for key in columns if key in DEFINITIONS},
        }
        if spec.check_fields:
            source_columns = {r[0] for r in self.dataset.db.execute("DESCRIBE clean_metrics").fetchall()}
            facts["field_availability"] = {
                field: ("SUPPORTED_METRIC" if field in METRICS else "COLUMN_WITHOUT_METRIC_DEFINITION"
                        if field in source_columns else "UNAVAILABLE_IN_METRICS_VIEW")
                for field in spec.check_fields}
        if spec.source == "change_logs" and not row_count:
            facts["missing_record_note"] = "No matching change-log entry was recorded for this scope and time window."
        if spec.source == "metrics" and not truncated:
            unmatched = unmatched_cohorts(matches, dates, spec.group_by, scope, spec.requested_members)
            if unmatched:
                facts["unmatched_cohorts"] = unmatched
                facts["missing_record_note"] = ("Absent metric records do not establish zero delivery. Verify reporting "
                                                "coverage before using a project-wide ranking or percentage change.")
                summary += " " + facts["missing_record_note"]
            deltas = facts["delta_values"] = compare_rows(matches, dates, columns, spec.group_by)
            largest = {}
            for metric in (column for column in columns if column in METRICS):
                candidates = {row_id: abs(row[metric]) for row_id, row in deltas.items() if metric in row}
                if candidates:
                    greatest = max(candidates.values())
                    largest[metric] = [row_id for row_id, value in candidates.items() if value == greatest]
            facts["largest_absolute_change"] = {} if unmatched else largest
            if unmatched:
                facts["largest_matched_absolute_change"] = largest
        index = len(self.cache) + 1 if self.turn else len(self.run["evidences"]) + 1
        id_prefix = f"ev_{self.turn}_" if self.turn else "ev_"
        evidence_id = f"{id_prefix}{index:02d}"
        evidence = {
            "evidence_id": evidence_id, "snapshot_id": self.run["snapshot_id"], "tool_name": QUERY,
            "window": window, "grain": grain, "segment": segment, "query_params": params,
            "structured_facts": facts, "summary_text": summary,
        }
        self.cache[signature] = self.run["evidences"][evidence_id] = evidence
        if self.emit:
            self.emit("tool_result", {"evidence_id": evidence_id, "tool_name": QUERY, "summary": summary})
        return evidence
