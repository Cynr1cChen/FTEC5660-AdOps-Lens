"""Bind model prose to deterministic facts and answer runtime questions locally."""

import json
import re
from datetime import date
from dataclasses import dataclass

from backend.evidence import CHANGES, LMDI, MIX, ONSET, QUALITY, bind_claim, lookup_metric
from backend.model import ModelError

from .query import QUERY

CHINESE = re.compile(r"[\u3400-\u9fff]")
PLACEHOLDER = re.compile(r"\{\{([1-9][0-9]?)\}\}")
UNBOUND_NUMBER = re.compile(
    r"百分之[零一二两三四五六七八九十百千点]+|[零一二两三四五六七八九十百千]+(?:亿|万|成|元|个百分点)"
    r"|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|million|billion)"
    r"\s*(?:percent(?:age)?|yuan|CNY|dollars?|%|hours?)\b", re.I,
)
CERTAIN_CAUSE = re.compile(
    r"根因(?:就是|是|已确认|已查明)|(?:确认|证实|证明|锁定)(?:了)?(?:根因|真实原因)"
    r"|(?:直接|必然|一定|确定)(?:导致|造成)|由[^。！\n]+(?:导致|引起|造成)"
    r"|\b(?:the root cause (?:is|was)|proved|proves|definitively|certainly caused|confirmed the cause|caused by)\b",
    re.I,
)

METRIC_LABELS = {
    "requests": ("请求量", "requests"),
    "impressions": ("展示量", "impressions"),
    "clicks": ("点击量", "clicks"),
    "revenue_cny": ("广告收入", "ad revenue"),
    "ctr_pct": ("点击率（CTR）", "CTR"),
    "ecpm_cny": ("千次展示收入（eCPM）", "eCPM"),
    "ipr_pct": ("每请求展示率（IPR）", "IPR"),
    "ipr": ("每请求展示率（IPR）", "IPR"),
    "ecpm": ("千次展示收入（eCPM）", "eCPM"),
    "rpm_cny": ("千次请求收入（RPM）", "revenue per thousand requests"),
    "delta_cny": ("收入变化", "revenue change"),
    "exact_total_delta_cny": ("收入变化", "revenue change"),
    "net_delta_cny": ("收入净变化", "net revenue change"),
    "net_delta_pct": ("收入净变化率", "net revenue change"),
    "delta_pct": ("收入变化率", "revenue change rate"),
    "baseline_cny": ("基线收入", "baseline revenue"),
    "current_cny": ("当日收入", "current revenue"),
    "baseline_rev_cny": ("基线收入", "baseline revenue"),
    "anomaly_rev_cny": ("当日收入", "current revenue"),
    "gross_abs_movement_cny": ("分组收入变动绝对额合计", "gross absolute revenue movement"),
    "positive_delta_cny": ("上涨分组合计", "sum of increases"),
    "negative_delta_cny": ("下跌分组合计", "sum of declines"),
    "positive_gain_share_of_losses_pct": ("涨幅抵消下跌的比例", "share of losses offset by gains"),
    "actual_hours": ("当日到齐的小时分区", "available hourly partitions"),
    "expected_hours": ("应到的小时分区", "expected hourly partitions"),
    "duplicate_keys": ("重复数据键", "duplicate keys"),
    "invalid_metric_rows": ("无效指标行数", "invalid metric rows"),
    "gate_status": ("数据与波动检查", "data and anomaly check"),
    "row_count": ("查询返回行数", "rows returned"),
    "offsetting_detected": ("正负收入变动对冲", "offsetting revenue movements"),
    "factor_count": ("拆解因子数", "number of decomposition factors"),
    "required_fields": ("待补字段", "required fields"),
    "matched_both_windows_keys_count": ("两窗口匹配的数据键", "keys matched in both windows"),
    "coverage_status": ("补数覆盖", "supplement coverage"),
    "confirmed_stage": ("定位到的漏斗环节", "measured funnel stage"),
    "ecpm_delta_pct": ("eCPM 变化率", "eCPM change"),
    "clicks_delta_pct": ("点击量变化率", "click volume change"),
    "current_conversions": ("当日转化量", "current conversions"),
    "mix_effect": ("流量结构效应", "traffic mix effect"),
    "rate_effect": ("组内单价效应", "within-cohort rate effect"),
    "delta_metric": ("总体指标变化", "overall change"),
    "baseline_metric": ("基线指标", "baseline metric"),
    "current_metric": ("当日指标", "current metric"),
    "response_rate": ("响应率", "response rate"),
    "valid_rate": ("广告校验通过率", "ad validation rate"),
    "win_rate": ("竞价胜出率", "auction win rate"),
    "show_rate": ("胜出后展示率", "post-win show rate"),
    "timeout_rate": ("超时率", "timeout rate"),
}
VALUE_LABELS = {
    "PASS": ("通过", "passed"),
    "DATA_INCOMPLETE": ("数据未到齐或校验失败", "incomplete or invalid data"),
    "INCOMPARABLE_WINDOW": ("窗口不可比", "incomparable windows"),
    "WITHIN_NORMAL_BAND": ("处于参考波动区间", "within the reference band"),
    "STAGE_UNRESOLVED": ("故障环节仍待验证", "funnel stage unresolved"),
    "EXTERNAL_EVIDENCE_REQUIRED": ("需要外部证据", "external evidence required"),
    "AD_VALIDATION": ("广告校验", "ad validation"),
    "DSP_RESPONSE_TIMEOUT": ("DSP 响应超时", "DSP response and timeouts"),
    "DSP_RESPONSE": ("DSP 响应", "DSP response"),
    "AUCTION_WIN": ("竞价胜出", "auction win"),
    "AD_RENDER": ("胜出后展示", "post-win rendering"),
    "COMPLETE": ("已覆盖所需数据", "all required data covered"),
    "PARTIAL": ("只覆盖部分数据", "partial coverage"),
    "INSUFFICIENT_FOR_COMPARISON": ("缺少可比记录", "insufficient comparable records"),
    "MIX_DOMINATED_SHIFT": ("变化以流量结构效应为主", "mainly a traffic mix shift"),
    "BEFORE_ONSET": ("早于异常，可以作为待核验线索", "before onset, a candidate for verification"),
    "AFTER_ONSET": ("晚于异常，可排除为最初触发因素", "after onset, ruled out as the initial trigger"),
    "AMBIGUOUS_SAME_HOUR_OR_UNKNOWN": ("现有时间粒度不足以判断先后", "ordering remains inconclusive"),
    "OFFSETTING_MOVEMENTS": ("正负异动相互抵消", "gains and losses offset"),
}
LEDGER_ZH = {
    "data_quality_and_core_scan": "数据完整性和主要维度",
    "placement_dsp_reconciliation": "广告位和 DSP 的对冲拆解",
    "lmdi_funnel": "收入差额的漏斗拆解",
    "mix_rate": "流量结构效应和组内单价效应",
    "change_correlation": "异动起点与变更时间",
    "mid_funnel_logs": "漏斗中段日志",
    "conversion_landing": "转化和落地页",
    "agent_enrichment": "模型补充查询",
}


def is_chinese(text):
    return bool(CHINESE.search(text))


def display_value(value, key, zh, evidence, *, delta=False):
    if value is None:
        return "暂无可用数据" if zh else "unavailable"
    if isinstance(value, bool):
        return ("存在" if value else "未发现") if zh else ("observed" if value else "not observed")
    if isinstance(value, list):
        return ("、" if zh else ", ").join(value)
    if isinstance(value, str):
        return VALUE_LABELS.get(value, (value, value))[not zh]
    metric = evidence["structured_facts"].get("metric")
    if evidence["tool_name"] == MIX and key in {"mix_effect", "rate_effect", "delta_metric", "baseline_metric", "current_metric"}:
        if metric == "ipr":
            unit = "%" if key in {"baseline_metric", "current_metric"} else (" 个百分点" if zh else " pp")
            return f"{value * 100:,.2f}{unit}"
        return f"{'-' if value < 0 else ''}¥{abs(value):,.4f}"
    if key.endswith("_pct"):
        unit = (" 个百分点" if zh else " pp") if delta else "%"
        precision = 6 if evidence["tool_name"] == QUERY else 2
        return f"{value:,.{precision}f}{unit}"
    if key.endswith("_rate") or key.endswith("_effect_share"):
        return f"{value:.2%}"
    if key.endswith("_cny"):
        precision = 6 if key in {"ecpm_cny", "rpm_cny"} else 2
        return f"{'-' if value < 0 else ''}¥{abs(value):,.{precision}f}"
    return f"{value:,.0f}" if value == int(value) else f"{value:,.4f}"


def label_for(key, zh):
    for prefix, prefix_label in (
        ("baseline_", ("基线", "baseline")), ("anomaly_", ("当日", "current")), ("current_", ("当日", "current")),
    ):
        if key not in METRIC_LABELS and key.startswith(prefix) and (suffix := key[len(prefix):]) in METRIC_LABELS:
            return prefix_label[not zh] + ("" if zh else " ") + METRIC_LABELS[suffix][not zh]
    if key.startswith("lmdi_") and key.endswith("_cny"):
        factor = key[5:-4]
        name = METRIC_LABELS.get(factor, (factor, factor))[not zh]
        return f"{name}对收入的贡献" if zh else f"{name} contribution to revenue"
    return METRIC_LABELS.get(key, (key.replace("_", " "), key.replace("_", " ")))[not zh]


def render_fact(claim, evidence, zh):
    path = claim["metric_key"]
    pieces = path.split(".")
    key = pieces[-1]
    value = claim["reported_value"]
    segment = evidence["segment"]
    anchor = f" [{evidence['evidence_id']}]"
    if segment in {"Project total", "ADX_CrossMedia_Monetization"}:
        segment = "项目总体" if zh else "the project"
    if pieces[0] in {"row_values", "delta_values"} and len(pieces) == 3:
        params = evidence["query_params"]
        row = evidence["structured_facts"][pieces[0]][pieces[1]]
        delta = pieces[0] == "delta_values"
        day = (f"{row['baseline_date']} → {row['current_date']}" if delta else row.get("date"))
        groups = [f"{row[k]:02d}:00" if k == "hour" else str(row[k]) for k in params.get("group_by", [])]
        if "hour" not in params.get("group_by", []) and (params["hour_start"], params["hour_end"]) != (0, 23):
            groups.append(f"{params['hour_start']:02d}:00–{params['hour_end']:02d}:59")
        project = segment if params.get("scope") or not groups else ""
        scope = " · ".join(part for part in (day, project, *groups) if part)
        label = label_for(key, zh)
        display = display_value(value, key, zh, evidence, delta=delta)
        largest = evidence["structured_facts"].get("largest_absolute_change", {}).get(key, [])
        qualifier = ""
        if delta and params.get("group_by") and len(evidence["structured_facts"]["delta_values"]) > 1 and pieces[1] in largest:
            qualifier = ("（在两日均有数据的分组中变动幅度最大）" if zh
                         else " (largest absolute change among matched groups)")
            if len(largest) > 1:
                qualifier = ("（在两日均有数据的分组中并列最大）" if zh
                             else " (tied for largest absolute change among matched groups)")
        if zh:
            return f"{scope} 的{label}{'变化为' if delta else '为'} {display}{qualifier}{anchor}"
        return f"{label} {'change ' if delta else ''}for {scope} was {display}{qualifier}{anchor}"
    if pieces[0] in {"segments", "cohorts"} and len(pieces) == 3:
        segment = pieces[1]
    if key == "onset_bucket":
        if value:
            return (f"{segment} 首个满足规则的异常时段为 {value}" if zh
                    else f"the first flagged hourly bucket for {segment} was {value}") + anchor
        return (f"{segment} 未检出符合规则的起点" if zh else f"no matching onset was detected for {segment}") + anchor
    if pieces[0] == "change_comparisons" and key in {"temporal_order", "timestamp"}:
        item = evidence["structured_facts"]["change_comparisons"][pieces[1]]
        logged = item["timestamp"]
        relation = display_value(item["temporal_order"], key, zh, evidence)
        onset = evidence["structured_facts"]["onset_bucket"]
        compare = (f"，对照异常时段 {onset}" if zh else f", compared with onset at {onset}") if onset else ""
        return f"{pieces[1]}（{logged}）{relation}{compare}{anchor}"
    if key == "actual_hours":
        expected = evidence["structured_facts"]["expected_hours"]
        return (f"当日到齐 {value}/{expected} 个小时分区" if zh
                else f"{value} of {expected} hourly partitions were available") + anchor
    label = label_for(key, zh)
    if path.startswith("control_rates."):
        segment = f"{segment} 的对照组" if zh else f"the control for {segment}"
    display = display_value(value, key, zh, evidence)
    return (f"{segment}的{label}为 {display}" if zh else f"{label} for {segment} was {display}") + anchor


@dataclass
class Answer:
    text: str
    claims: list
    source: str


def synthesis_body(reply):
    try:
        body = json.loads(reply.get("content") or "")
    except (TypeError, ValueError) as exc:
        raise ModelError("Synthesis did not return valid JSON") from exc
    if not isinstance(body, dict) or not {"selections", "paragraphs"} <= body.keys():
        raise ModelError("Synthesis must contain selections and paragraphs")
    selections, paragraphs = body["selections"], body["paragraphs"]
    if not isinstance(selections, list) or not isinstance(paragraphs, list):
        raise ModelError("Synthesis arrays are invalid")
    return selections, paragraphs


def selected_facts(selections, evidences, turn, *, strict=True):
    claims, seen = [], set()
    for selection in selections[:8]:
        try:
            if not isinstance(selection, dict) or set(selection) != {"evidence_id", "metric_key"}:
                raise ModelError("Invalid evidence selection")
            eid, key = selection["evidence_id"], selection["metric_key"]
            if not isinstance(eid, str) or eid not in evidences or not isinstance(key, str) or len(key) > 200:
                raise ModelError("Unknown evidence or metric selector")
            if (eid, key) in seen or key.rsplit(".", 1)[-1] in {"summary", "next_verification"}:
                raise ModelError("Repeated metric or unstructured log text")
            evidence = evidences[eid]
            value = lookup_metric(evidence, key)
            if isinstance(value, dict) or (isinstance(value, list) and (
                key.rsplit(".", 1)[-1] not in {"required_fields", "missing_fields"}
                or not all(isinstance(item, str) for item in value)
            )):
                raise ModelError("Select individual facts or the required-fields list")
        except (KeyError, ModelError) as exc:
            if strict:
                raise ModelError("Synthesis selected an invalid, repeated or unavailable fact") from exc
            continue
        seen.add((eid, key))
        claims.append(bind_claim(evidence, key, f"{turn}_{len(claims) + 1:02d}"))
    return claims


def grounded_answer(reply, evidences, turn, zh):
    selections, paragraphs = synthesis_body(reply)
    if not selections and not paragraphs:
        return Answer("", [], "INSUFFICIENT_EVIDENCE")
    if not 1 <= len(selections) <= 8 or not 1 <= len(paragraphs) <= 3:
        raise ModelError("Synthesis exceeded the claim or paragraph limit")

    claims = selected_facts(selections, evidences, turn)
    return Answer(render_paragraphs(paragraphs, claims, evidences, zh), claims, "GROUNDED_MODEL")


def render_paragraphs(paragraphs, claims, evidences, zh):
    if not isinstance(paragraphs, list) or not 1 <= len(paragraphs) <= 3:
        raise ModelError("Synthesis exceeded the paragraph limit")
    used = set()
    rendered = []
    for paragraph in paragraphs:
        if not isinstance(paragraph, str) or not paragraph.strip() or len(paragraph) > 440:
            raise ModelError("Invalid model-generated paragraph")
        connective = PLACEHOLDER.sub("", paragraph)
        if (any(ch.isnumeric() or ch in "[]{}<>" for ch in connective) or UNBOUND_NUMBER.search(connective)
                or CERTAIN_CAUSE.search(connective)):
            raise ModelError("Synthesis included an unbound number, reference or causal assertion")
        if is_chinese(connective) != zh:
            raise ModelError("Synthesis did not use the requested language")
        references = {int(match.group(1)) for match in PLACEHOLDER.finditer(paragraph)}
        if not references or references - set(range(1, len(claims) + 1)):
            raise ModelError("Each paragraph must refer to its selected evidence")
        used.update(references)

        def insert(match):
            claim = claims[int(match.group(1)) - 1]
            return render_fact(claim, evidences[claim["evidence_id"]], zh)

        rendered.append(PLACEHOLDER.sub(insert, paragraph.strip()))
    if used != set(range(1, len(claims) + 1)):
        raise ModelError("Synthesis selected evidence it did not cite")
    return "\n\n".join(rendered)


def selected_answer(reply, evidences, turn, zh):
    try:
        selections, _ = synthesis_body(reply)
    except ModelError:
        return None
    claims = selected_facts(selections, evidences, turn, strict=False)
    if not claims:
        return None
    text = join_facts(claims, evidences, zh)
    return Answer(text, claims, "MODEL_SELECTED_LOCAL_WORDING")


def chart_focus(claims, evidences):
    charts = {LMDI: "lmdi_waterfall", ONSET: "onset", CHANGES: "onset"}
    for claim in claims:
        evidence = evidences[claim["evidence_id"]]
        if evidence["tool_name"] in charts:
            return {"chart_type": charts[evidence["tool_name"]], "segment": evidence["segment"],
                    "evidence_id": evidence["evidence_id"]}
    return None


def join_facts(claims, evidences, zh):
    parts = [render_fact(claim, evidences[claim["evidence_id"]], zh) for claim in claims]
    return ("。".join(parts) + "。") if zh else ". ".join(part[:1].upper() + part[1:] for part in parts) + "."


def local_summary(run, zh):
    claims = run["executive_summary"]["claims"]
    priority = (
        "actual_hours", "gate_status", "net_delta_cny", "confirmed_stage", "mix_effect", "rate_effect",
        "lmdi_ipr_cny", "onset_bucket", "required_fields", "coverage_report.matched_both_windows_keys_count",
    )
    selected = [claim for claim in claims if claim["metric_key"] in priority]
    if len(selected) > 8:
        selected = selected[:7] + selected[-1:]
    if not claims:
        return run["executive_summary"]["headline"]
    return join_facts(selected or claims[:3], run["evidences"], zh)


IDENTITY = re.compile(
    r"(?:(?:请问|你好[，, ]*)?你(?:自己)?(?:现在|当前)?(?:使用|用|采用|跑的)?(?:的是|是|了)?"
    r"(?:的)?(?:哪个|什么|哪款|哪一个)(?:大语言|大)?模型|(?:现在|目前|这一轮)(?:用|在用|运行)的?(?:是)?(?:哪个|什么)模型"
    r"|(?:what|which)\s+(?:llm|model)(?:\s+(?:are you(?: using)?|did you use|is (?:this|active|running)))?)",
    re.I,
)
WORKFLOW = re.compile(
    r"(?:(?:请问)?(?:你的|本次的)?(?:排查|分析)(?:思路|流程|步骤)(?:是)?(?:什么|怎样|如何)"
    r"|你(?:如何|怎么)(?:排查|分析)(?:的|这次异常)?|how (?:did|do) you (?:investigate|diagnose)(?: this)?)",
    re.I,
)
WHY_MISSING = re.compile(
    r"(?:为什么(?:现在|这次)?(?:只能|要|需要|还要|仍需)(?:停在|等|等待)?(?:补充日志|补数|补充数据|补日志)"
    r"|为何(?:需要|还要)(?:补数|补日志)|why (?:is|are|do we need) (?:it |the )?(?:more|missing|supplemental) "
    r"(?:logs|data)(?: needed)?)", re.I,
)
SUMMARY = re.compile(r"(?:现在的结论(?:是)?什么|总结(?:一下)?(?:这次)?(?:结果|结论)?|目前结论|summari[sz]e(?: the (?:results|findings))?)", re.I)


def meta_answer(run, question, zh):
    question = question.strip().rstrip("?!？！。.")
    if IDENTITY.fullmatch(question):
        turns = run["conversation_messages"]
        success = next((item["metrics"]["model_used"] for item in reversed(turns)
                        if item.get("snapshot_version") == run["snapshot_version"]
                        and item.get("metrics", {}).get("model_call_status") == "SUCCEEDED"), run["model_used"])
        if run["mode"] == "replay":
            text = (f"当前是服务器回放。录制时使用的模型为 {success or '无可用记录'}。这条回答来自运行记录。"
                    if zh else f"This is server replay. Recorded model: {success or 'unavailable'}. "
                    "This answer comes from the run metadata.")
        elif success:
            text = (f"这份调查最近一次成功调用的是 {success}。收入和比率由后台工具计算。这条回答来自运行记录。"
                    if zh else f"The most recent successful model call used {success}. Revenue and rates are computed "
                    "by backend tools. This answer comes from the run metadata.")
        else:
            text = ("当前调查尚无成功的实时模型调用记录。本轮使用后台已有的运行信息回答。" if zh else
                    "There is no successful live model call in this investigation yet. This answer uses run metadata.")
        return Answer(text, [], "RUNTIME_METADATA")
    if SUMMARY.fullmatch(question):
        summary = run["executive_summary"]
        text = local_summary(run, zh)
        return Answer(text, summary["claims"], "LOCAL_EVIDENCE")
    request = run["missing_data_request"]
    if request and WHY_MISSING.fullmatch(question):
        items = run["check_ledger"]
        ledger = next((item for item in items if item["check_key"] == (
            "mid_funnel_logs" if request["supports_csv_upload"] else "conversion_landing"
        )), {})
        claims = [bind_claim(run["evidences"][eid], "required_fields", f"missing_{eid}") for eid in ledger.get("evidence_ids", [])
                  if "required_fields" in run["evidences"][eid]["structured_facts"]]
        anchors = " ".join(f"[{claim['evidence_id']}]" for claim in claims)
        fields = ", ".join(request["required_fields"])
        if request["supports_csv_upload"]:
            text = (
                f"现有汇总数据能定位到 {request['target_segment']}，还需要两天同一时段的中段日志来区分漏斗环节。"
                f"请补充 {fields}。齐备后可以按匹配时段重算各环节比率。"
                if zh else f"The existing totals localize the loss to {request['target_segment']}. Matching mid-funnel "
                f"logs for both dates are needed to distinguish the affected stage. Supply {fields} to compare stage rates."
            )
        else:
            text = (f"当前数据够定位波动，需要 {fields} 才能验证转化或落地页机制。"
                    if zh else f"The fluctuation is localized. Verify the conversion or landing-page mechanism with {fields}.")
        return Answer(f"{text} {anchors}".rstrip(), claims, "RUNTIME_METADATA")
    if WORKFLOW.fullmatch(question):
        ledger = [item for item in run["check_ledger"] if item["status"].startswith("CHECKED")]
        labels = [LEDGER_ZH.get(item["check_key"], item["label"]) if zh else item["label"].lower() for item in ledger]
        essentials = "、".join(labels) if zh else ", ".join(labels)
        if zh:
            text = (f"本次已经核验{essentials}。" if essentials else "本次检查停在数据可用性校验。")
            text += "我先核对日期和数据，再用同一口径拆收入、查变更。数据缺口会列在检查清单里。"
        else:
            text = (f"This run checked {essentials}. " if essentials else "The run stopped at the data check. ")
            text += "I verify the windows, reconcile revenue, and check relevant changes. The ledger shows data gaps."
        return Answer(text, [], "RUNTIME_METADATA")
    return None


def unavailable_answer(session, zh):
    run = session.run
    if run["data_gate"] in {"DATA_INCOMPLETE", "INCOMPARABLE_WINDOW"}:
        quality = next(ev for ev in run["evidences"].values() if ev["tool_name"] == QUALITY)
        claim = bind_claim(quality, "actual_hours", "followup_data_gate")
        fact = render_fact(claim, quality, zh)
        text = (f"{fact}。对照窗口通过校验后，可以继续下钻。" if zh
                else f"{fact.capitalize()}. A usable comparison is required to continue.")
        return Answer(text, [claim], "LOCAL_EVIDENCE")
    dates = ", ".join(sorted({
        run["anomaly_window"]["start_date"],
        *(window["start_date"] for window in session.dataset.metadata["comparison_windows"].values()),
    }))
    text = (f"这次追问还没有可核验的答案。当前案例可查 {dates} 的广告数据。"
            "可以指定日期、广告位或 DSP，并说明要比较收入、展示、点击率还是千次展示收入。"
            if zh else f"I don't have a verified answer for this question. This case has ad data for {dates}. "
            "Try a date, placement or DSP and a metric such as revenue, impressions, CTR or eCPM.")
    return Answer(text, [], "INSUFFICIENT_EVIDENCE")

def guard_missing_records(answer, evidences, zh):
    gaps = [item for item in evidences if item["structured_facts"].get("source") == "metrics"
            and item["structured_facts"].get("missing_record_note")]
    if not gaps or answer.source == "VERIFIED_QUERY_RESULT":
        return answer
    # Keep actual measured facts, never free-form text that interprets an absent row.
    measured = [claim for claim in answer.claims if claim["metric_key"].startswith(("row_values.", "delta_values."))]
    by_id = {item["evidence_id"]: item for item in evidences}
    measured = [claim for claim in measured if claim["evidence_id"] in by_id]
    parts = [render_fact(claim, by_id[claim["evidence_id"]], zh) for claim in measured]
    for item in gaps:
        note = ("有请求的日期或分组缺少记录。请核对上报情况，不能据此判断流量归零或作全体排名。"
                if zh else item["structured_facts"]["missing_record_note"])
        parts.append(f"{note} [{item['evidence_id']}]")
        measured.append(bind_claim(item, "missing_record_note", f"{item['evidence_id']}_missing"))
    return Answer("\n\n".join(parts), measured, "LOCAL_EVIDENCE")


MONTH_NUMBERS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
ISO_DATE_RE = re.compile(r"(?<!\d)(20\d{2})-(\d{1,2})-(\d{1,2})(?!\d)")
EN_MONTH_DAY_RE = re.compile(
    r"\b(january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|august|aug|"
    r"september|sept|sep|october|oct|november|nov|december|dec)\.?\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?(?![.\d%])(?:\s*,\s*(20\d{2}))?"
    r"(?:\s*(?:and|&|,|[-–—]|to)\s*(\d{1,2})(?:st|nd|rd|th)?(?![.\d%])(?:\s*,\s*(20\d{2}))?)?",
    re.I,
)
ZH_MONTH_DAY_RE = re.compile(
    r"(?<!\d)(?:(20\d{2})\s*年\s*)?(1[0-2]|0?[1-9])\s*月\s*(3[01]|[12]\d|0?[1-9])\s*[日号]?(?![.\d%％])"
    r"(?:\s*(?:和|与|及|、|,|，|[-–—至到])\s*(?:(?:(20\d{2})\s*年\s*)?(1[0-2]|0?[1-9])\s*月\s*)?"
    r"(3[01]|[12]\d|0?[1-9])\s*[日号]?(?![.\d%％]))?"
)
SLASH_DATE_RE = re.compile(r"(?<![\d/])(1[0-2]|0?[1-9])/(3[01]|[12]\d|0?[1-9])(?![\d/%])")


def extract_explicit_dates(question, default_year):
    found = []

    def add(year, month, day):
        try:
            iso = date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            return
        if iso not in found:
            found.append(iso)

    for year, month, day in ISO_DATE_RE.findall(question):
        add(year, month, day)
    for month_name, d1, y1, d2, y2 in EN_MONTH_DAY_RE.findall(question):
        month = MONTH_NUMBERS[month_name.lower()]
        year1 = y1 or y2 or default_year
        add(year1, month, d1)
        if d2:
            add(y2 or year1, month, d2)
    for y1, m1, d1, y2, m2, d2 in ZH_MONTH_DAY_RE.findall(question):
        year1 = y1 or default_year
        add(year1, m1, d1)
        if d2:
            add(y2 or year1, m2 or m1, d2)
    cleaned = ISO_DATE_RE.sub(" ", question)
    for month, day in SLASH_DATE_RE.findall(cleaned):
        add(default_year, month, day)
    return sorted(found)


def unloaded_date_answer(dataset, run, question, zh):
    loaded = sorted({
        dataset.comparison.current,
        dataset.comparison.baseline,
        *(window["start_date"] for window in dataset.metadata["comparison_windows"].values()),
    })
    mentioned = extract_explicit_dates(question, int(dataset.comparison.current[:4]))
    unloaded = [day for day in mentioned if day not in loaded]
    if not unloaded:
        return None
    loaded_text = ("、".join if zh else ", ".join)(loaded)
    unloaded_text = ("、".join if zh else ", ".join)(unloaded)
    text = (
        f"当前排查案例（{run['case_id']}）仅载入 {loaded_text} 的数据，未包含所问日期（{unloaded_text}），"
        "无法对未载入或未来日期计算指标。请在 Daily Monitor 切换至对应已完成日期，或围绕当前窗口提问。"
        if zh else
        f"The requested date(s) ({unloaded_text}) are not loaded in the active case ({run['case_id']}), "
        f"which only covers {loaded_text}. I cannot compute metrics for unloaded or future dates — "
        f"please switch to a completed date on Daily Monitor or ask about {loaded_text}."
    )
    return Answer(text, [], "DATE_BOUNDARY_GUARD")
