PROJECT_ID = "ADX_CrossMedia_Monetization"
BASE_KEY = (
    "date", "hour", "project_id", "placement_id", "dsp_id", "media_type",
    "delivery_path", "campaign_tier",
)
FUNNEL_KEY = ("date", "hour", "placement_id", "dsp_id", "media_type")
BASE_METRICS = ("requests", "impressions", "clicks", "estimated_revenue_cny")
FUNNEL_COUNTS = ("responses", "valid_responses", "wins", "timeout_count")
SUPPLEMENT_FIELDS = (*FUNNEL_COUNTS, "top_filter_reason_code", "top_filter_count")
CHANGE_FIELDS = (
    "change_id", "timestamp", "scope_placement", "scope_dsp", "scope_media_type",
    "category", "summary", "expected_direction", "owner_team",
)

DIMENSIONS = {
    "placement_id": ("placement_id",),
    "dsp_id": ("dsp_id",),
    "media_type": ("media_type",),
    "placement_x_dsp": ("placement_id", "dsp_id"),
}

DIAGNOSTIC_DIMENSIONS = {**DIMENSIONS, "campaign_tier": ("campaign_tier",), "delivery_path": ("delivery_path",)}
