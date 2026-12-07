# Revenue Lens evaluation

Each system runs the same seven synthetic core cases. `INC-001`–`INC-004` are development cases and `INC-005`–`INC-007` are held out. The separate `INC-006` variant and `REG-OFFSET-2X2` regression have their own denominators. The variant uses the same opaque case ID in a separate dataset root.

The fixed pipeline gets the same quality gate, decomposition tools, quantitative checks, and routing rules. For each supplied Round 2 branch, the runner copies the exact same policy-only snapshot to each system, submits identical CSV bytes, and verifies source hashes and inherited evidence. The Agent can request further scoped evidence within the same per-snapshot tool limit. The scorer opens the isolated case expectations after collection. A core case passes when all applicable checks pass, including required successful model phases in the live Agent run.

## Run the checks

```sh
uv run --locked python -m pytest -q
uv run --locked python -m eval.freeze verify
uv run --locked python -m eval.runner --verify-fallback
```

`--verify-fallback` includes one deliberate HTTP 503 at the local primary transport and sends the resulting fallback request to the configured real provider. Per-provider latency is reported as sample count, mean, and nearest-rank P95. Total tokens come from returned usage. Monetary cost remains unmeasured.

Development-only checks use a separate output path.

```sh
uv run --locked python -m eval.runner --dev-only --offline --output /tmp/revenue-lens-dev.json
```

## Summary interface

`GET /api/eval/summary` reads `eval/results/summary.json`. `status: automated_complete` identifies a completed automated run. `systems[]` contains `system`, `label`, `status`, `pass_rate_pct`, `active_human_time_min`, and automated `case_passes` and `splits` counts. `cases[]` lists the exact `case_id`, `split`, status, per-system checks and failed checks, phase telemetry, branch handoffs, and matched inputs. `provider_telemetry[]` gives model sample counts, measured usage and latency. `fallback_verification` records the fault and outcome separately. Null measurements should render as unavailable.

## Paired human timing

Pass `--manual PATH` with a JSON object containing `paired_trials`. Each record has `participant_id`, `task_order`, `manual_active_sec`, `agent_active_including_review_sec`, `manual_sql_wait_sec`, and `agent_sql_wait_sec`. Record the corresponding task or variant IDs in each trial. Keep the user's active operation, review, and correction time separate from waiting. The summary reports raw measured trials and measured reduction where available. The 50% planning figure remains the adoption target until human timing is collected.
