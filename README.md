# Aegis Swarm

Aegis Swarm is a Band-powered multi-agent continuous repair system for software resilience.

It demonstrates how a software team can turn incident response into a structured room-based workflow: inject a controlled regression, detect it, repair it, review it, decide whether it is safe to promote, simulate rollout posture, and preserve every step as durable evidence.

The final submission posture is intentionally local-first: `Local Band Simulation Mode` is the canonical judge path, and replay-safe history is always available as a fallback.

## Problem

Modern teams do not just need faster bug fixes. They need a reliable coordination layer for:

- detecting regressions quickly
- routing the right specialist to the next task
- preserving context across handoffs
- proving why a fix was approved, held, or blocked
- giving operators a safe review surface before anything looks production-ready

Without that structure, software repair becomes a mix of partial logs, manual status updates, and fragile tribal knowledge.

## Solution

Aegis Swarm models resilience as a Band-centered mission:

1. `SaboteurAgent` injects a controlled regression into an isolated git mission branch.
2. `TelemetryMonitorAgent` runs `pytest`, captures failing tests, stack traces, and a normalized failure shape in `diagnostic_report.json`.
3. `PatchEngineerAgent` applies a deterministic repair strategy and records iteration metadata.
4. `RiskGateAgent` reviews file scope, regression coverage, secrets exposure, validation safety, and rollback readiness.
5. `ApprovalGateAgent` resolves autonomous approval or queues the mission for named operator review.
6. `RegressionAuditorAgent` reruns the suite after the mission is cleared to continue.
7. `PromotionGateAgent` decides whether the fix is `promote_ready`, `hold_for_review`, or `blocked`.
8. `RolloutGateAgent` simulates whether the release posture is `canary_ready`, `staged_rollout`, or `hold_rollout`.
9. `IncidentScribeAgent` closes the mission and writes the final evidence bundle.

The result is a local-first resilience console that already feels like a real multi-agent operator workflow instead of a single scripted repair demo.

## Why Band Is Essential

Band is not decorative in this project. It is the coordination contract.

- Rooms create durable mission context.
- Mentions make the next owner explicit.
- Task-state updates show who owns each step and whether it is running, blocked, pending review, or complete.
- Room closure captures the final mission outcome with promotion and rollout context.

Aegis Swarm uses the same interface in both local and real-ready modes:

- `create_room(mission_name)`
- `post_message(room_id, agent_name, message, mentions, payload)`
- `update_task_state(room_id, task_id, status, owner, metadata)`
- `close_room(room_id, final_status, metadata)`

By default, the app runs safely offline with `LocalBandSimulator`. When `BAND_API_KEY` and `BAND_WORKSPACE_ID` are configured, the same workflow can run through `RealBandClient` with typed room, message, task-state, and room-closure payloads without changing the mission model or artifact schema.

## Agent Architecture

- `SaboteurAgent`: injects one of three deterministic regressions
- `TelemetryMonitorAgent`: runs diagnostics and emits normalized failure evidence
- `PatchEngineerAgent`: restores the known-good logic using a deterministic strategy registry
- `RiskGateAgent`: checks patch safety and rollback readiness
- `ApprovalGateAgent`: handles autonomous approval or named operator review
- `RegressionAuditorAgent`: validates the repaired service against the full suite
- `PromotionGateAgent`: produces release-readiness posture
- `RolloutGateAgent`: simulates downstream rollout posture and rollback readiness
- `IncidentScribeAgent`: emits the final audit trail, decision packet, and replayable mission bundle

## Band Architecture

Every mission is a Band-shaped room workflow.

- `Room creation`: a new mission opens a room with scenario and mission metadata.
- `Agent messages`: each specialist posts structured updates with explicit `@mentions` for the next owner.
- `Task state`: sabotage, telemetry, patch, risk gate, approval, audit, promotion, rollout, and scribe steps update owner and status through the same contract.
- `Operator review`: named local operator actions are persisted alongside agent messages for queueing, approval, rejection, and replay.
- `Transport evidence`: every remote-shaped Band call records request outcome metadata, including dry-run vs connected vs degraded fallback behavior.
- `Mission closure`: the room closes with final status, approval outcome, promotion posture, rollout posture, release risk, and audit hash.

This makes the local-first demo feel like a real coordination layer instead of a chat log.

## Demo Flow

The recommended 2-minute demo path is intentionally fixed:

1. Run `streamlit run app.py`
2. Leave `Demo Mode` on
3. Leave `Approval Mode` on `auto-approve-safe`
4. Leave `Policy Profile` on `scenario-default`
5. Leave `Rollout Profile` on `balanced-rollout`
6. Keep `payment_idempotency_regression` selected
7. Click `Start Swarm Mission`
8. Show the mission header, judge summary, and Band-first mission control layout
9. Let the transcript animate through sabotage, telemetry, patch, risk review, approval routing, promotion, rollout, and closure
10. Open `Decision Packet`, `Diagnostic Report`, `Risk Gate Report`, `Repair Report`, `Strategy Evaluation`, `Promotion Report`, `Rollout Report`, and `Git Diffs`
11. Switch to `Mission Queue` or `Mission History`
12. Replay a stored mission or compare same-scenario outcomes to prove this is a reusable system, not a one-off run

## Demo Ops

Use the same judge profile everywhere:

- scenario: `payment_idempotency_regression`
- approval mode: `auto-approve-safe`
- policy profile: `scenario-default`
- rollout profile: `balanced-rollout`
- operator name: `Aegis Operator`

Local run path:

```bash
python demo_launcher.py --seed-demo --check-only
streamlit run app.py
```

Hosted or one-command path:

```bash
python demo_launcher.py --ensure-demo --hosted
```

Fallback replay path:

1. Open the app.
2. Use `Load Demo Dataset` if history is empty.
3. Click `Open Hero Mission` for the approved payment mission.
4. Click `Replay Approved Mission` to show the replay-safe fallback story without running a new mission.

Exact judge click order:

1. Show the `Demo Readiness` strip and `Judge Mode` card.
2. Click `Start Swarm Mission` or use `Open Hero Mission` if you want the safer prerecorded path.
3. Show the Band transcript and task handoffs.
4. Show approval, promotion, and rollout evidence.
5. Open the artifact tabs.
6. Switch to `Mission Queue` and `Mission History`.
7. Use `Replay Approved Mission` if you want the no-risk fallback path.

## Demo Fallback Path

The fallback path is part of the product story, not an emergency-only backup.

- `Open Hero Mission` loads the approved payment mission from persisted history.
- `Replay Approved Mission` proves the console can replay a mission without rerunning sabotage, tests, or patch logic.
- Queue, history, replay, and comparison still show operator actions, Band room context, promotion posture, and rollout posture from the stored mission bundle.

## Why This Wins The Band Hackathon

Band is not a decorative chat wrapper in Aegis Swarm.

- Rooms hold durable mission context.
- Mentions make agent handoffs explicit.
- Task-state updates turn the repair loop into visible coordination.
- Mission closure preserves the final approval, promotion, rollout, and audit posture.

That makes Aegis Swarm a Band-centered multi-agent software resilience console, not a one-off autonomous script.
7. Replay or compare a stored mission.

## Screenshots Placeholders

Capture final screenshots into `docs/images/` using these exact slots:

- `home`
- `mission-running`
- `operator-review`
- `promotion-rollout`
- `final-summary`
- `artifact-tabs`
- `history-replay`

## Setup

```bash
pip install -r requirements.txt
streamlit run app.py
```

Optional Band configuration:

```bash
export BAND_API_KEY="your-key"
export BAND_WORKSPACE_ID="your-workspace-id"
export BAND_BASE_URL="https://your-band-host/api/v1"
export BAND_DRY_RUN="true"
```

Mode behavior:

- No credentials: `Local Band Simulation Mode`
- Credentials + dry run: `Real Band API Mode (dry run)`
- Credentials + live transport: `Real Band API Mode (connected)`
- Invalid config or failed transport: `Real Band API Mode (degraded fallback)`

## Mission History

Every mission is durably stored under `outputs/history/`.

- `mission_index.json` stores normalized mission summaries
- each mission folder stores the decision packet, audit report, replay manifest, and all JSON evidence artifacts
- replay is artifact-driven and does not rerun sabotage, tests, or patch logic
- queue, history, comparison, and operator actions all read from the same persisted mission contract
- Band transport outcomes and request metadata are replay-safe and stay attached to the mission bundle

The top-level `outputs/` files are the latest-run convenience surface. The history folders are the source of truth.

## Submission-Ready Evidence

Each completed mission produces:

- `diagnostic_report.json`
- `risk_gate_report.json`
- `repair_report.json`
- `strategy_evaluation_report.json`
- `promotion_report.json`
- `rollout_report.json`
- `regression_report.json`
- `final_decision_packet.json`
- `audit_report.md`
- `replay_manifest.json`
- `mission_record.json`

These are the canonical proof surfaces for the demo and submission.

## Future Roadmap

- add authenticated multi-user review and mission ownership on top of the existing named local operator model
- support more sabotage classes across APIs, databases, queues, and auth systems
- add richer release policy and environment promotion controls
- expand repair routing beyond deterministic local strategies
