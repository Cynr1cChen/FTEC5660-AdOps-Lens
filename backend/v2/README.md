# AdOps Lens v2 runtime

Run from the repository root.

```bash
uv run --locked uvicorn backend.v2.api:app --host 127.0.0.1 --port 8000
```

Open [the local workbench](http://127.0.0.1:8000/workbench/). Its asset URLs use a fresh path so old localhost tabs can move off cached UI files. `GET /api/health` reports `runtime_version: "2"` and `general_chat: true`. The v1 benchmark uses its frozen code and inputs.

Select **AI Investigator** and type to start an ordinary conversation. The assistant retains recent turns. Business observations use the selected case, read-only tools and evidence citations. Each live reply shows its actual provider. On the official GLM 5.3 endpoint the interactive runtime requests the supported low reasoning setting.

## Comparisons and the query tool

- The operational calendar covers 2026-10-15 through 2026-12-07 (54 completed T-1 days). Every date reads its own and its previous day’s hourly partition. The default demo date is December 7 (INC-154, the completed T-1 report reviewed on December 8 exam day). Its two real DeepSeek supplement branches and both localized SQL follow-ups are available in server replay. See `collab/handoffs/017_codex_to_agy.md` and `collab/handoffs/018_agy_dec07_t1_alignment.md` for the staged files and rehearsal steps.
- The eight historical cases remain available by their original IDs. `compare=wow` selects the original inputs and presets. For seven of the eight monitor entries, the v2 reference day is a synthetic copy of the same scenario's earlier baseline. INC-001 uses its existing 11/17 metrics. Its supplementary baseline logs are regenerated at the corresponding DoD grain. Each scenario is independent even when its calendar dates overlap another scenario's.
- `query_metrics_sql` takes typed parameters. Supported cuts are placement, DSP, media type, delivery path, campaign tier and hour. It reads the active case's loaded dates, with the run windows as defaults. It covers requests, impressions, clicks, revenue, CTR, eCPM, IPR and RPM (CNY per thousand routed requests). The tool computes ratios from summed counts and returns paired changes for matching groups on two dates. Change logs support placement, DSP, media, date and hour filters.
- The backend generates the DuckDB SELECT and binds filter values. Metric queries have a 100-row result cap and a 2-second query interrupt. Data completeness, project scope and the snapshot's tool budget also apply. Query evidence contains `query_params`, `structured_facts.columns`, `structured_facts.rows`, and the exact values cited by the answer.
- The model provides wording and fact references. Python validates references and inserts the measured value, scope and citation. `GROUNDED_MODEL` marks accepted model wording, `MODEL_SELECTED_LOCAL_WORDING` marks model-selected facts rendered in controlled wording, and `LOCAL_EVIDENCE` marks a deterministic answer. Model identity and workflow replies use run metadata. Qualitative interpretations still require review.

## Model execution and replay

- The default interactive budgets in this checkout are 30 seconds for initial model work and 28 seconds for a follow-up, capped by `LLM_TIMEOUT_SEC`. An alternate provider can receive up to 10 seconds reserved from the initial provider's window. The alternate can use any time left by an earlier failure. `/api/health` shows the configured budgets.
- Snapshot and per-message metrics include the preferred and actual providers, timed attempts, and any failure detail. `fallback_attempted` means the alternate was called. `fallback_triggered` means it completed the turn. Model attempts and answer source persist across refreshes.
- New recordings go to `backend/.runs/v2/` or `REVENUE_LENS_V2_RUN_DIR`. The runtime can read older snapshots from `backend/.runs/`. Verified recordings with complete supplement branches have priority. Replay marks the original model metrics as recorded and can replay an exact previously recorded question and evidence. Any other question can use recorded status and local evidence, with no live provider call.
- The replay files are local artifacts. For another laptop, copy the verified source recordings listed in [handoff 011](../../collab/handoffs/011_codex_to_agy.md) to its v2 run directory.

## Checks

```bash
uv run --locked python -m pytest -q
uv run --locked python -m eval.freeze verify
```

Regenerate the DoD companions with `uv run --locked python -m data.v2.generate_dod`. It reads the original case inputs and writes under `data/v2/dod/`.
