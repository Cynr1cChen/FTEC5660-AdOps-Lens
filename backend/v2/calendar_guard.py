"""Comparison context for this synthetic market. Events require an explicit calendar entry."""
from datetime import date

# (English event name, Chinese event name); no jurisdiction-wide holidays are inferred.
EVENTS = {
    "2026-01-01": ("New Year's Day", "元旦"),
    "2026-11-11": ("Double 11 promotion", "双十一促销日"),
}


def calendar_warning(current_date, baseline_date):
    days = (current_date, baseline_date)
    types = ["weekend" if date.fromisoformat(day).weekday() >= 5 else "weekday" for day in days]
    events = [EVENTS[day] for day in days if day in EVENTS]
    if events:
        kind = "HOLIDAY_OR_PROMO"
        en = "Calendar event in the comparison: " + ", ".join(event[0] for event in events)
        zh = "对比窗口含日历事件：" + "、".join(event[1] for event in events)
    elif types[0] != types[1]:
        kind = "WEEKDAY_WEEKEND_CROSS"
        en = "Comparison crosses a weekday/weekend boundary"
        zh = "当前对比跨工作日与周末"
    else:
        return None
    return dict(code="CALENDAR_BOUNDARY_WARNING", kind=kind, current_date=current_date, baseline_date=baseline_date,
                current_day_type=types[0], baseline_day_type=types[1], recommended_compare="wow",
                message_en=f"{en} ({current_date} vs {baseline_date}). Check a comparable weekday and event schedule.",
                message_zh=f"{zh}（{current_date} 对比 {baseline_date}）。建议结合上周同星期及活动排期复核。")
