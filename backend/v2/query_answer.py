"""Render a model-selected business slice with the labels and values from the same rows."""
from backend.evidence import MIX, QUALITY, bind_claim

from .answers import Answer, display_value, label_for
from .query import METRICS, QUERY


def query_answer(evidences, turn, zh):
    parts, claims = [], []

    def bind(item, path):
        claim = bind_claim(item, path, f"{turn}_{len(claims) + 1:02d}")
        claims.append(claim)
        return claim["reported_value"]

    evidences = list(evidences)
    has_query = any(item["tool_name"] == QUERY for item in evidences)
    for item in evidences:
        facts = item["structured_facts"]
        eid = item["evidence_id"]
        if item["tool_name"] == QUALITY and has_query:
            gate = bind(item, "gate_status")
            parts.append((f"数据检查 · {gate}" if zh else f"Data check · {gate}") + f" [{eid}]")
            continue
        if item["tool_name"] == MIX:
            if "mix_effect" not in facts:
                return None
            lines = []
            for cohort, row in facts["cohorts"].items():
                before, after = [bind(item, f"cohorts.{cohort}.{phase}_rate") for phase in ("baseline", "current")]
                scale, unit = (100, "%") if facts["metric"] == "ipr" else (1, " CNY")
                lines.append(f"{cohort} · {before * scale:,.4f}{unit} → {after * scale:,.4f}{unit}")
            if bind(item, "mix_dominated_shift"):
                lines.append("总体变动主要来自流量占比变化。" if zh else "The traffic mix shift accounts for most of the aggregate change.")
            for key in ("baseline_metric", "current_metric", "mix_effect", "rate_effect"):
                lines.append(f"{label_for(key, zh)} {display_value(bind(item, key), key, zh, item)}")
            parts.append(f"{item['segment']} · {facts['metric']} · {item['window']} [{eid}]\n" + "\n".join(lines))
            continue
        if item["tool_name"] == QUERY and facts["source"] == "change_logs":
            params = item["query_params"]
            start = f"{params['hour_start']:02d}:{params['minute_start']:02d}"
            end = f"{params['hour_end']:02d}:{params['minute_end']:02d}"
            lines = [f"{item['segment']} · {item['window']} · {start}–{end} [{eid}]"]
            for rid in list(facts["row_values"])[:12]:
                values = [bind(item, f"row_values.{rid}.{field}") for field in
                          ("timestamp", "change_id", "owner_team", "summary")]
                lines.append(" · ".join(map(str, values)))
            if not facts["row_count"]:
                bind(item, "row_count")
                lines.append("未找到匹配的变更记录。" if zh else "No matching changes were logged.")
            if facts["row_count"] > 12 or facts["truncated"]:
                lines.append("仅列出部分记录。" if zh else "Partial display of the matching records.")
            parts.append("\n".join(lines))
            continue
        if item["tool_name"] != QUERY or facts["source"] != "metrics":
            return None
        params = item["query_params"]
        metrics = [c for c in facts["columns"] if c in METRICS]
        groups = params["group_by"]
        dates = params["dates"]
        window = f"{params['hour_start']:02d}:00–{params['hour_end']:02d}:59"
        lines = [f"{item['segment']} · {' → '.join(dates)} · {window} [{eid}]"]
        if facts.get("field_availability"):
            for field, status in bind(item, "field_availability").items():
                note = {
                    "UNAVAILABLE_IN_METRICS_VIEW": ("当前指标表缺少此字段及可用计算口径", "unavailable in the current metrics view"),
                    "COLUMN_WITHOUT_METRIC_DEFINITION": ("有原始字段，缺少可用的指标口径", "column present without a supported metric definition"),
                    "SUPPORTED_METRIC": ("可查询", "supported metric"),
                }[status][not zh]
                lines.append(f"{field} · {note}")
        rows = {}
        for rid, row in facts["row_values"].items():
            cohort = tuple(row[g] for g in groups)
            rows.setdefault(cohort, {})[row["date"]] = rid
        deltas = {tuple(row[g] for g in groups): (key, row) for key, row in facts.get("delta_values", {}).items()}
        order = list(rows)
        ranking = params.get("rank_by_abs_change")
        if ranking and deltas:
            order.sort(key=lambda k: abs(deltas[k][1][ranking]) if k in deltas and ranking in deltas[k][1] else -1,
                       reverse=True)
            lines.append((f"按{label_for(ranking, zh)}变化绝对值排序（有可比值的组在前）" if zh else
                          f"Ranked by absolute change in {label_for(ranking, zh)} (comparable groups first)"))
        for cohort in order[:12]:
            measures = []
            for metric in metrics:
                values = []
                for day in dates:
                    rid = rows[cohort].get(day)
                    if rid is None:
                        values.append("缺记录" if zh else "no record")
                    else:
                        value = bind(item, f"row_values.{rid}.{metric}")
                        values.append(display_value(value, metric, zh, item))
                line = f"{label_for(metric, zh)} {' → '.join(values)}"
                if cohort in deltas and metric in deltas[cohort][1]:
                    delta = bind(item, f"delta_values.{deltas[cohort][0]}.{metric}")
                    line += f" (Δ {display_value(delta, metric, zh, item, delta=True)})"
                measures.append(line)
            if measures:
                lines.append(" · ".join([*map(str, cohort), *measures]))
        if facts["truncated"] or len(order) > 12:
            lines.append("仅列出部分分组，请缩小查询范围。" if zh else "Partial display. Narrow the scope for all groups.")
        if facts.get("missing_record_note"):
            bind(item, "unmatched_cohorts")
            for gap in facts["unmatched_cohorts"]:
                label = " × ".join(map(str, gap["cohort"].values())) or item["segment"]
                days = ", ".join(gap["missing_dates"])
                lines.append(f"{label} · {days} " + ("缺少记录，无法判定为零。" if zh else "no record; zero cannot be inferred."))
        parts.append("\n".join(lines))
    if parts and claims:
        return Answer("\n\n".join(parts), claims, "VERIFIED_QUERY_RESULT")
    return None
