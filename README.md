# FTEC5660 — AdOps Lens

**An AI Agent for Daily Ad Monetization Analysis**  
*CUHK FTEC5660 Agentic AI for Business and FinTech · Final Project (Group 47, Yinan CHEN)*

---

## Overview

In mobile ad monetization, revenue flows from publisher **SSP** through an **Ad Exchange (ADX)** to external **DSPs** (`Revenue = Requests × IPR × eCPM / 1000`). When daily BI dashboards show an anomaly, operations and product teams often spend 1.5–2 hours hunting through fragmented SQL templates, waiting on query queues, pivoting Excel sheets, and chasing analysts for missing mid-funnel logs.

**AdOps Lens** solves this dilemma through **Strict Separation of Duties** (*Safety Written in Code, Not Prompt Bloat*):
- **The LLM only plans checks and fills typed tool/SQL parameters** — it never computes KPIs or modifies numerical results.
- **Deterministic Python & Read-Only DuckDB** enforce data-quality gates, weighted ratios, additive revenue decomposition, hourly causal refutation, missing-evidence pauses, and grounded citation rendering.

---

## System Architecture & Four-Class Code Guardrails

1. **Layer 1 · Analyst & Inputs (`frontend/`)**
   - **Daily Monitor Triage**: 54-day completed T-1 calendar (`2026-10-15` to `2026-12-07`), DoD/WoW KPI anomaly cards, and top-line offsetting alerts.
   - **Spontaneous Ad-Hoc Qs**: Free-form follow-up queries across arbitrary cohorts, hour windows, and metrics.
   - **Local Mid-Funnel CSV Intake**: Drag-and-drop / Finder CSV upload activated strictly at evidence boundaries (and disabled on external telemetry gaps).

2. **Layer 2 · Bounded LLM Planner & 3-Tier Deterministic Engine (`backend/v2/` & `backend/`)**
   - **`InteractiveRouter` Orchestrator**: Bounded primary (`deepseek-flash`) → live fallback (`glm-5.3-flash`) → offline SHA-verified `REPLAYED` mode.
   - **Tier 1 · Standard Diagnostic Tools**: Pre-query data quality & cross-weekend checks (`check_data_quality`, `calendar_warning`), 3- & 6-factor Additive LMDI decomposition (`decompose_revenue_lmdi`), Simpson mix-vs-rate disaggregation (`inspect_mix_vs_rate`), and onset-first changelog refutation (`detect_onset_timeseries` vs `search_change_logs`).
   - **Tier 2 · Sandboxed Read-Only DuckDB SQL**: Pydantic-validated JSON specs compiled by Python into read-only `SELECT` queries (`MAX_ROWS = 100`, `2.0s` timeout), forced weighted `Sum(Num) / Sum(Den)` ratios, schema pre-checks (`check_fields`), missing-cohort auditing (`requested_members`: Missing Record ≠ Zero), and unloaded-date guards.
   - **Tier 3 · Evidence Boundary & Counterfactual Branching**: Pauses cleanly at `AWAITING_SUPPLEMENT` when gateway fields (`responses, valid_responses, wins, timeout_count, top_filter_reason_code`) are absent; enforces **HTTP 422** CSV schema and funnel conservation before resuming; preserves an immutable Round-1 snapshot for safe side-by-side branching (`Log A` vs `Log B`).

3. **Layer 3 · Grounded Output Gate (`backend/v2/answers.py`, `backend/v2/query_answer.py`, `backend/evidence.py`)**
   - Formats ad-hoc SQL rows directly in Python (`VERIFIED_QUERY_RESULT`) and binds summary slots strictly to verified `[ev_id]` snapshots (`GROUNDED_MODEL` / `MODEL_SELECTED_LOCAL_WORDING`), rejecting unbound digits or unsupported causal claims, paired with one-click **Inspect SQL & Table** auditing.

---

## Empirical Results Summary

| Benchmark Slice | Fixed Script | Raw-CSV LLM | AdOps Lens (Ours) | Notes |
| :--- | :---: | :---: | :---: | :--- |
| Standard Incidents (`7` cases, incl. `INC-005..007` SHA-locked) | `7/7` | `0/7` | **`7/7`** | Exact attribution & refutation |
| Ad-Hoc Follow-Ups (`10Q`) | Unsupported | `3/10` | **`9/10`** | Improved from initial `5/10` via code grounding |
| Unseen Held-Out (`H01–H05`) | Unsupported | `1/5` (`27.3k` tok/q) | **`5/5`** (`3.26k` tok/q) | **-88%** tokens, `3.19s` avg latency |
| Provider Ablation (`28s` budget) | — | — | `13/15` (`deepseek`) · `8/15` (`glm`) | **15/15** safety & claim checks on both |

---

## Quick Start

1. **Configure API keys (optional for live mode; Replay works without keys)**
   ```bash
   cp .env.example .env
   # Edit .env and set PRIMARY_API_KEY (and optionally FALLBACK_API_KEY)
   ```

2. **Install dependencies and launch the workbench**
   ```bash
   uv sync --locked
   uv run --locked uvicorn backend.v2.api:app --host 127.0.0.1 --port 8000
   ```

3. **Open in browser**
   - Visit `http://127.0.0.1:8000/workbench/`
   - Default operational demo date is **`2026-12-07`** (`INC-154`), representing the completed T-1 day reviewed on December 8.

---

## Tests & Verification

```bash
# Run automated backend & runtime test suite (27 tests)
uv run --locked pytest -q

# Verify cryptographic SHA-256 lock on frozen benchmark evaluation inputs
uv run --locked python -m eval.freeze verify

# Run end-to-end December 7 demo & counterfactual branch check
uv run --locked python -m eval.check_demo_v2 --exam-day
```

---

## Repository Structure

```text
.
├── backend/
│   ├── v2/                  # Active v2 runtime (FastAPI, InteractiveRouter, DuckDB compiler, guardrails)
│   ├── diagnostics.py       # Deterministic 3/6-factor LMDI, Simpson mix-vs-rate, onset & changelog refutation
│   ├── supplements.py       # HTTP 422 mid-funnel CSV schema & funnel volume conservation checks
│   ├── evidence.py          # Evidence snapshot registry & verify_claim() runtime guard
│   ├── datasets.py / store.py / tools.py / model.py
│   └── tests/               # 27 pytest unit & integration tests
├── frontend/
│   ├── index.html           # Zero-CDN standalone workbench entry
│   ├── js/                  # app.js, api.js, charts.js, i18n.js, mock_data.js
│   ├── css/styles.css       # Workbench styling & guardrail card themes
│   └── vendor/              # Bundled offline ECharts
├── data/
│   ├── cases/               # 8 synthetic incident scenarios (including SHA-locked INC-005..007)
│   ├── v2/calendar/         # 54-day T-1 operational calendar (2026-10-15 .. 2026-12-07)
│   ├── v2/dod/              # Day-over-day companion datasets
│   └── v2/recordings/       # Verified live traces for deterministic server replay
└── eval/                    # Freeze verification, 3-system benchmark runner, scoring & demo checks
```
