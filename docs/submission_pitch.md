# Submission Pitch

## 1-Sentence Pitch

Aegis Swarm is a Band-powered multi-agent continuous repair system that injects realistic software faults, coordinates diagnosis and repair through room-based handoffs, and produces operator-ready approval, promotion, rollout, and audit evidence in minutes.

## 2-Minute Demo Script

We start in Aegis Swarm’s mission console, which is built to make Band visibly central. The header shows the Band mode, room id, mission id, branch, and final mission posture. For the hero demo, we use `payment_idempotency_regression`, which simulates a double-charge risk in a payment service.

Once the mission starts, Aegis Swarm creates a Band-style room and the agents collaborate through explicit handoffs. `SaboteurAgent` injects the regression on an isolated git branch. `TelemetryMonitorAgent` runs `pytest`, captures the failing test, stack trace, and normalized failure shape, and writes `diagnostic_report.json`. `PatchEngineerAgent` applies a deterministic repair strategy. `RiskGateAgent` checks file scope, regression coverage, validation safety, hardcoded secrets, and rollback readiness. `ApprovalGateAgent` decides whether the mission stays autonomous or needs named operator review. `RegressionAuditorAgent` confirms the repaired test outcome. `PromotionGateAgent` decides whether the fix is safe to promote. `RolloutGateAgent` simulates how the fix would be released. `IncidentScribeAgent` closes the room with a full evidence bundle.

Then we switch to Mission History to replay the saved mission and compare it with another scenario outcome. If a live mission is skipped, the replay-safe fallback path still shows Band room context, operator actions, and release posture from persisted evidence. The result is a complete Band-centered resilience workflow that looks like a real operator console instead of a one-shot debugging script.

## Why Now

Software systems are getting faster, more interconnected, and more fragile at the same time. The operational pain is no longer only in finding a regression. It is in coordinating the diagnosis, deciding whether the fix is safe, and preserving enough evidence that engineers and operators trust the outcome. Aegis Swarm addresses that gap by turning repair into a structured multi-agent workflow with explicit ownership and durable evidence.

## Why Band Unlocks Scale

Band is what makes this system credible beyond a local demo. Rooms provide shared mission context, mentions make handoffs explicit, task-state updates capture ownership and progress, and room closure records the final operator and release posture. That contract lets the same architecture move from one local mission to many concurrent resilience missions without changing how agents coordinate.

## Why This Wins The Band Hackathon

Band is the coordination substrate in Aegis Swarm, not a cosmetic UI layer.

- The mission opens as a room.
- Every agent handoff uses explicit mentions.
- Every phase updates task ownership and state.
- The mission closes with operator, promotion, rollout, and audit evidence.

That is exactly the difference between a single-agent fixer demo and a real multi-agent Band-centered system.

## Track Alignment

- `Multi-Agent Software Development`: planner, fixer, reviewer, auditor, operator, and release-style coordination around a software fault
- `Developer tooling`: deterministic test-driven diagnosis, patching, replay, and audit evidence
- `Reliability and operations`: approval, promotion, and rollout simulation as first-class decisions
- `Band platform fit`: rooms, mentions, task states, and room closure are central to the product workflow

## Judging Criteria Mapping

- `Innovation`: combines sabotage, deterministic autonomous repair, operator review, and release simulation in one Band-shaped workflow
- `Technical difficulty`: git mission isolation, policy routing, strategy evaluation, risk review, replay, and durable artifact persistence
- `Usefulness`: applicable to CI resilience, incident response, release engineering, and platform operations
- `Product quality`: polished Streamlit operator console with mission queue, replay, comparison, and downloadable evidence
- `Platform fit`: Band is the real collaboration model, not a notification wrapper

## Technical Architecture

- `UI`: Streamlit console with Demo Mode, mission header, transcript, operator inbox, queue, history, replay, and comparison
- `Workflow`: deterministic orchestration over isolated git mission branches and a typed mission context
- `Band layer`: `BandClient` with `LocalBandSimulator` by default and transport-ready `RealBandClient` behavior when configured
- `Repair loop`: sabotage, telemetry, patch, risk gate, approval, audit, promotion, rollout, and scribe stages
- `Evidence`: `diagnostic_report.json`, `risk_gate_report.json`, `repair_report.json`, `strategy_evaluation_report.json`, `promotion_report.json`, `rollout_report.json`, `final_decision_packet.json`, `audit_report.md`, `replay_manifest.json`, and `mission_record.json`

## Business Impact

Aegis Swarm reduces time-to-detect and time-to-repair while improving confidence in automated fixes. It is relevant to payment systems, pricing engines, fulfillment flows, internal developer platforms, and release engineering teams that need speed without losing governance. The Band-centered room model also gives teams a clean path from local-first automation to collaborative operator workflows.
