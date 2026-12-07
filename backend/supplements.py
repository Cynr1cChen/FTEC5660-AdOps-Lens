"""Validate supplement rows and preserve coverage at the grain they describe."""

import csv
import io
from collections import defaultdict
from datetime import date

from data.schema import FUNNEL_COUNTS, FUNNEL_KEY, SUPPLEMENT_FIELDS

from .datasets import scope_name

REQUIRED_FOR_FUNNEL = (*FUNNEL_COUNTS, "top_filter_reason_code")
RATE_FIELDS = {
    "response_rate": ("responses", "requests"),
    "valid_rate": ("valid_responses", "responses"),
    "win_rate": ("wins", "valid_responses"),
    "show_rate": ("impressions", "wins"),
    "timeout_rate": ("timeout_count", "requests"),
}
MAX_UPLOAD_BYTES = 2 * 1024 * 1024


class SupplementError(ValueError):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.detail = {"error_code": code, "message": message, "details": details}


def key_of(row):
    return tuple(row[column] for column in FUNNEL_KEY)


def read_supplement(data):
    if not data or len(data) > MAX_UPLOAD_BYTES:
        raise SupplementError("INVALID_CSV_SIZE", "Upload a non-empty CSV of at most 2 MiB.")
    try:
        file = io.StringIO(data.decode("utf-8-sig"), newline="")
        reader = csv.DictReader(file, strict=True)
        header = reader.fieldnames or []
        missing = set(FUNNEL_KEY) - set(header)
        if missing or len(header) != len(set(header)):
            raise SupplementError("MISSING_REQUIRED_COLUMNS", "Each of the five key columns must appear once.",
                                  missing_columns=sorted(missing))
        extra = set(header) - set((*FUNNEL_KEY, *SUPPLEMENT_FIELDS))
        if extra:
            raise SupplementError("FIELD_SOURCE_CONFLICT", "The upload contains unsupported or base metric columns.",
                                  columns=sorted(extra))
        columns = [col for col in SUPPLEMENT_FIELDS if col in header]
        if not columns:
            raise SupplementError("MISSING_REQUIRED_COLUMNS", "At least one supplement field is required.")
        parsed = {}
        for index, raw in enumerate(reader, 2):
            if None in raw or any(value is None for value in raw.values()):
                raise SupplementError("INVALID_CSV_ROW", "A row does not match the CSV header.", row=index)
            row = {k: raw[k].strip() for k in FUNNEL_KEY}
            try:
                row["date"] = date.fromisoformat(row["date"]).isoformat()
                row["hour"] = int(row["hour"])
                if not 0 <= row["hour"] < 24 or any(not row[k] for k in FUNNEL_KEY[2:]):
                    raise ValueError
                for key in columns:
                    value = raw[key].strip()
                    if not value or value.lower() == "null":
                        continue
                    if key == "top_filter_reason_code":
                        if len(value) > 120:
                            raise ValueError
                        row[key] = value
                    else:
                        row[key] = int(value)
                        if row[key] < 0:
                            raise ValueError
            except ValueError as exc:
                raise SupplementError("INVALID_CSV_ROW", "Use valid keys and nonnegative integer counts.",
                                      row=index) from exc
            key = key_of(row)
            if key in parsed:
                raise SupplementError("DUPLICATE_SUPPLEMENT_KEYS", "A supplement key appears more than once.",
                                      row=index, key=key)
            parsed[key] = row
    except (UnicodeDecodeError, csv.Error) as exc:
        raise SupplementError("INVALID_CSV", "Use a UTF-8 CSV with a valid header and rows.") from exc
    return parsed


def merge_supplements(dataset, scopes, existing, incoming):
    coarse = dataset.coarse_rows()
    target = {key for scope in scopes for key in dataset.coarse_rows(scope)}
    selected_dates = {dataset.comparison.baseline, dataset.comparison.current}
    relevant = {key: incoming[key] for key in incoming if key[0] in selected_dates}
    if not any(key in target and any(field in row for field in SUPPLEMENT_FIELDS)
               for key, row in relevant.items()):
        raise SupplementError("NO_TARGET_OVERLAP", "The upload has no values for the requested time and slice.")
    merged = {key_of(row): row.copy() for row in existing}
    for key, row in relevant.items():
        if key not in coarse:
            raise SupplementError("UNKNOWN_SUPPLEMENT_KEY", "This key has no matching hourly base row.", key=key)
        saved = merged.setdefault(key, dict(zip(FUNNEL_KEY, key, strict=True)))
        base = coarse[key]
        for field in SUPPLEMENT_FIELDS:
            if field not in row:
                continue
            if base.get(field) is not None or (field in saved and saved[field] != row[field]):
                raise SupplementError("FIELD_SOURCE_CONFLICT", "A supplied cell conflicts with the existing source.",
                                      key=key, field=field)
            saved[field] = row[field]
        effective = {**base, **saved}
        ordered = [effective[k] for k in ("impressions", "wins", "valid_responses", "responses", "requests")
                   if effective.get(k) is not None]
        timeouts = effective.get("timeout_count")
        if ordered != sorted(ordered) or (timeouts is not None and timeouts > base["requests"]):
            raise SupplementError("FUNNEL_INVARIANT_VIOLATION",
                                  "The counts violate the single-route funnel ordering.", key=key,
                                  counts={field: effective.get(field) for field in (
                                      "requests", "impressions", *FUNNEL_COUNTS
                                  )})
    return list(merged.values())


def join_coarse(dataset, supplements, scope=None):
    supplied = {key_of(row): row for row in supplements}
    return {key: {**row, **supplied.get(key, {})}
            for key, row in dataset.coarse_rows(scope).items()}


def matched_pairs(rows, comparison, required):
    return [
        (row, rows[current_key])
        for key, row in rows.items()
        if key[0] == comparison.baseline and (current_key := (comparison.current, *key[1:])) in rows
        and all(row.get(field) is not None and rows[current_key].get(field) is not None for field in required)
    ]


def display_hours(hours):
    output = []
    for hour in sorted(hours):
        if output and output[-1][1] + 1 == hour:
            output[-1][1] = hour
        else:
            output.append([hour, hour])
    return [f"{first:02d}:00" if first == last else f"{first:02d}:00–{last:02d}:59"
            for first, last in output]


def control_rows(dataset, supplements, scope):
    if "dsp_id" not in scope:
        return {}
    neighbours = {key: value for key, value in scope.items() if key != "dsp_id"}
    return {key: row for key, row in join_coarse(dataset, supplements, neighbours).items()
            if row["dsp_id"] != scope["dsp_id"]}


def coverage_report(dataset, supplements, scope):
    rows = join_coarse(dataset, supplements, scope)
    count = len(rows)
    covered = sum(any(row.get(field) is not None for field in REQUIRED_FOR_FUNNEL) for row in rows.values())
    covered_fields = [field for field in SUPPLEMENT_FIELDS if any(row.get(field) is not None for row in rows.values())]
    missing = []
    for field in REQUIRED_FOR_FUNNEL:
        holes = defaultdict(set)
        for key, row in rows.items():
            if row.get(field) is None:
                holes[key[0], key[2], key[3], key[4]].add(key[1])
        for (day, placement, dsp, media), hours in sorted(holes.items()):
            missing.append({
                "field": field,
                "target_segment": f"{placement} × {dsp} × {media}",
                "missing_windows": [f"{day} {span}" for span in display_hours(hours)],
            })
    pairs = len(matched_pairs(rows, dataset.comparison, REQUIRED_FOR_FUNNEL))
    controls = len(matched_pairs(control_rows(dataset, supplements, scope), dataset.comparison, REQUIRED_FOR_FUNNEL))
    if not covered or not count:
        status = "INSUFFICIENT_FOR_COMPARISON"
    elif not missing and pairs * 2 == count:
        status = "COMPLETE"
    else:
        status = "PARTIAL"
    return {
        "coverage_status": status, "covered_keys_count": covered, "expected_keys_count": count,
        "coverage_ratio": covered / count if count else 0.0,
        "matched_both_windows_keys_count": pairs, "matched_control_keys_count": controls,
        "covered_fields": covered_fields, "missing_fields": list(dict.fromkeys(row["field"] for row in missing)),
        "missing_windows_or_segments": sorted({f"{row['target_segment']} · {span}"
                                               for row in missing for span in row["missing_windows"]}),
        "required_field_scopes": missing,
    }


def combined_coverage(dataset, supplements, scopes):
    reports = [coverage_report(dataset, supplements, scope) for scope in scopes]
    if len(reports) == 1:
        return reports[0]
    counts = {key: sum(report[key] for report in reports) for key in (
        "covered_keys_count", "expected_keys_count", "matched_both_windows_keys_count", "matched_control_keys_count",
    )}
    fields = {key: list(dict.fromkeys(value for report in reports for value in report[key])) for key in (
        "covered_fields", "missing_fields", "missing_windows_or_segments",
    )}
    if all(report["coverage_status"] == "COMPLETE" for report in reports):
        status = "COMPLETE"
    elif counts["covered_keys_count"]:
        status = "PARTIAL"
    else:
        status = "INSUFFICIENT_FOR_COMPARISON"
    return {**counts, **fields, "coverage_status": status,
            "coverage_ratio": counts["covered_keys_count"] / max(counts["expected_keys_count"], 1),
            "required_field_scopes": [item for report in reports for item in report["required_field_scopes"]],
            "per_scope": [{"scope": scope, **report} for scope, report in zip(scopes, reports, strict=True)]}


def paired_rates(rows, comparison):
    values = {}
    for rate, (numerator, denominator) in RATE_FIELDS.items():
        pairs = matched_pairs(rows, comparison, (numerator, denominator))
        for index, prefix in enumerate(("baseline", "anomaly")):
            total = sum(pair[index][denominator] for pair in pairs)
            value = sum(pair[index][numerator] for pair in pairs)
            values[f"{prefix}_{rate}"] = value / total if total else None
            values[f"{prefix}_{rate}_counts"] = {"numerator": value, "denominator": total, "matched_hours": len(pairs)}
    return values


def missing_request(dataset, scope, report):
    scopes = scope if isinstance(scope, list) else [scope]
    segments = [" AND ".join(f"{key}={value}" for key, value in item.items()) or scope_name(item) for item in scopes]
    windows = [f"{day} 00:00–23:59" for day in (dataset.comparison.baseline, dataset.comparison.current)]
    if report is None:
        fields = ["conversions", "landing_page_probe_status"]
        return {"request_id": "req_conversion", "target_segment": segments[0], "target_scopes": scopes,
                "required_grain": ["date", "hour", "placement_id", "dsp_id", "campaign_tier"],
                "required_fields": fields, "expected_windows": windows,
                "required_field_scopes": [{"field": field, "target_segment": scope_name(scopes[0]), "missing_windows": windows}
                                         for field in fields], "suspected_stage": "Post-click conversion / landing page",
                "handoff_team": "Performance_Ads_Analytics / Landing_Page_Ops", "supports_csv_upload": False}
    return {"request_id": "req_funnel", "target_segment": " OR ".join(segments), "target_scopes": scopes,
            "required_grain": list(FUNNEL_KEY), "required_fields": report["missing_fields"],
            "required_field_scopes": report["required_field_scopes"], "expected_windows": windows,
            "suspected_stage": "Requests → impressions", "handoff_team": "Alliance Data Support / ADX Gateway",
            "supports_csv_upload": True}
