# Demo Script

## Exact Narration

“This is Aegis Swarm, a Band-powered multi-agent continuous repair system for software resilience. Instead of treating regression response as a loose chain of human handoffs, we treat it as a room-based mission with explicit ownership, evidence, approval, promotion, and rollout posture.”

“For the hero path, I’m keeping the default scenario on `payment_idempotency_regression`. This simulates a double-charge risk in a payment flow. On the first screen, you can already see the Demo Readiness strip, the Band mode, the operator name, the scenario preview, and the policy preview. Demo Mode is on so every agent message plays step by step.”

“When I click `Start Swarm Mission`, Aegis Swarm opens a Band-style room and begins the mission. `SaboteurAgent` injects the regression on an isolated git branch. `TelemetryMonitorAgent` runs pytest and writes a diagnostic report with failing tests, stack-trace evidence, and a normalized failure shape. `PatchEngineerAgent` applies the targeted repair strategy. Then `RiskGateAgent` reviews file scope, regression coverage, secrets exposure, validation safety, and rollback readiness before the mission is trusted.”

“At the top, the header gives me the room id, mission id, branch, Band mode, promotion state, rollout posture, and final status. Right below it, the judge summary compresses time to detect, time to patch, repair outcome, release risk, and rollout status into one frame.”

“This transcript panel is the key hackathon proof point. Each agent explicitly hands off to the next owner through the Band contract, and each phase updates task state. This is not just a log viewer. It is the coordination layer.”

“Now I’m opening the approval, promotion, and rollout cards. This shows whether the repair stayed autonomous or needed operator attention, whether it is safe to promote, how risky it is, which environment it targets, and whether the system recommends canary, staged rollout, or hold.”

“Next I’ll open the artifact evidence tabs. Every mission generates the same durable set: decision packet, diagnostic report, risk gate report, repair report, strategy evaluation, promotion report, rollout report, audit report, and git diffs.”

“Finally, I’ll switch to Mission History. This proves Aegis Swarm is a usable resilience console, not a one-run script. I can replay a stored mission, inspect operator actions, and compare same-scenario outcomes side by side.”

“The core idea is that Band is essential here because it gives all these agents a shared room, explicit mentions, task-state coordination, and a final closure record that carries the release posture forward.”

“If I don’t want to risk a live run during judging, I can use the fallback path. I open the hero mission from history, replay it instantly, and still show the full Band-centered evidence trail.”

## What To Click

1. Leave `Demo Mode` enabled
2. Leave `Approval Mode` on `auto-approve-safe`
3. Leave `Policy Profile` on `scenario-default`
4. Leave `Rollout Profile` on `balanced-rollout`
5. Confirm `payment_idempotency_regression` is selected
6. Point to `Demo Readiness`
7. Click `Start Swarm Mission`
8. Point to the mission header strip
9. Point to the Band transcript panel
10. Point to the approval review card
11. Point to the promotion decision card
12. Point to the rollout decision card
13. Open `Decision Packet`
14. Open `Diagnostic Report`
15. Open `Repair Report`
16. Open `Rollout Report`
17. Open `Git Diffs`
18. Switch to `Mission History`
19. Replay a stored mission
20. Compare two same-scenario outcomes

## What To Emphasize

- Band is the coordination layer for rooms, mentions, task state, and mission closure
- Every mission runs on an isolated git branch
- The system is deterministic and fully local-first by default
- The repair loop includes risk review, approval, promotion posture, and rollout posture
- Operator actions are named, persisted, replayable, and visible in queue/history
- The output is a full evidence packet, not only a passing test run
- Mission history, replay, and comparison turn the demo into a reusable resilience console
- The fallback replay path is deliberate and still demonstrates the full Band-centered workflow
