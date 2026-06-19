# Architecture

## System Diagram

```mermaid
flowchart LR
    UI["Streamlit Ops Console"] --> WF["Workflow Engine"]
    WF --> BC["BandClient Contract"]
    WF --> PE["Policy + Release Policy Engine"]
    WF --> SR["sample_repo Git Mission Branch"]
    WF --> OUT["Mission Artifacts + History"]
    WF --> RR["Repair Strategy Registry"]

    BC --> LBS["LocalBandSimulator"]
    BC --> RBC["RealBandClient"]

    WF --> S["SaboteurAgent"]
    WF --> T["TelemetryMonitorAgent"]
    WF --> P["PatchEngineerAgent"]
    WF --> R["RiskGateAgent"]
    WF --> G["ApprovalGateAgent"]
    WF --> A["RegressionAuditorAgent"]
    WF --> PG["PromotionGateAgent"]
    WF --> RG["RolloutGateAgent"]
    WF --> I["IncidentScribeAgent"]
```

## Agent Handoff Diagram

```mermaid
flowchart TD
    S["SaboteurAgent"] --> T["TelemetryMonitorAgent"]
    T --> P["PatchEngineerAgent"]
    P --> R["RiskGateAgent"]
    R -->|Approved| G["ApprovalGateAgent"]
    R -->|Blocked with retry| P
    G -->|Approved| A["RegressionAuditorAgent"]
    G -->|Pending manual review| A
    G -->|Rejected| I["IncidentScribeAgent"]
    A --> PG["PromotionGateAgent"]
    PG --> RG["RolloutGateAgent"]
    RG --> I["IncidentScribeAgent"]
```

## Mission State Lifecycle

```mermaid
stateDiagram-v2
    [*] --> MissionCreated
    MissionCreated --> SabotageRunning
    SabotageRunning --> TelemetryRunning
    TelemetryRunning --> PatchRunning
    PatchRunning --> RiskGateRunning
    RiskGateRunning --> PatchRunning: Retry requested
    RiskGateRunning --> ApprovalGateRunning: Approved
    RiskGateRunning --> MissionBlocked: Retry exhausted
    ApprovalGateRunning --> AuditRunning: Approved
    ApprovalGateRunning --> PendingReview: Manual review queued
    ApprovalGateRunning --> MissionBlocked: Rejected
    PendingReview --> AuditRunning: Approved later by operator
    PendingReview --> MissionBlocked: Rejected later by operator
    AuditRunning --> PromotionGateRunning
    PromotionGateRunning --> RolloutGateRunning
    RolloutGateRunning --> FinalReport
    MissionBlocked --> FinalReport
    FinalReport --> RoomClosed
    RoomClosed --> [*]
```

## Band Transport Flow

- `create_room`: open a mission-scoped room before sabotage begins
- `post_message`: record agent and operator messages with mentions and payloads
- `update_task_state`: track sabotage, telemetry, patch, risk gate, approval, audit, promotion, rollout, and scribe ownership
- `close_room`: persist final mission status plus approval, promotion, rollout, and audit metadata
- `request outcomes`: every remote-shaped transport call records method, path, fallback usage, request payload, response payload, and timestamp

Fallback rules:

- no credentials: local simulation
- credentials + dry run: remote-shaped dry run
- credentials + live transport success: connected mode
- invalid config or transport failure: degraded fallback with local evidence preserved

## Mission History Storage Layout

```text
outputs/
  diagnostic_report.json
  risk_gate_report.json
  repair_report.json
  strategy_evaluation_report.json
  promotion_report.json
  rollout_report.json
  regression_report.json
  final_decision_packet.json
  audit_report.md
  policy_config.json
  history/
    mission_index.json
    <mission_id>/
      diagnostic_report.json
      risk_gate_report.json
      repair_report.json
      strategy_evaluation_report.json
      promotion_report.json
      rollout_report.json
      regression_report.json
      final_decision_packet.json
      audit_report.md
      replay_manifest.json
      mission_record.json
```

## Mission Index Schema

```json
{
  "history_schema_version": "4.0",
  "mission_id": "string",
  "scenario": "string",
  "started_at": "YYYY-MM-DD HH:MM:SS UTC",
  "ended_at": "YYYY-MM-DD HH:MM:SS UTC",
  "band_mode": "string",
  "band_transport_status": "string",
  "room_closure_status": "string",
  "room_id": "string",
  "branch_name": "string",
  "final_status": "APPROVED | PENDING REVIEW | REJECTED | REPAIR REQUIRED",
  "approval_state": "approved | pending_review | rejected | blocked",
  "ready_for_operator_review": true,
  "assigned_operator": "string",
  "operator_action": "string",
  "retry_count": 0,
  "total_iterations": 1,
  "repair_outcome": "string",
  "failure_shape": "string",
  "winning_strategy": "string",
  "promotion_status": "string",
  "rollout_status": "string",
  "target_environment": "string",
  "band_transport_mode": "local-simulation | real-api",
  "band_transport_outcome": "local-simulation | dry-run | connected | degraded-fallback",
  "artifact_paths": {
    "diagnostic_report_path": "string",
    "risk_gate_report_path": "string",
    "repair_report_path": "string",
    "strategy_evaluation_report_path": "string",
    "promotion_report_path": "string",
    "rollout_report_path": "string",
    "final_decision_packet_path": "string",
    "audit_report_path": "string",
    "replay_manifest_path": "string"
  }
}
```

## Replay Manifest Schema

```json
{
  "mission_id": "string",
  "scenario_name": "string",
  "timeline_events": [],
  "transcript": [],
  "band_events": [],
  "phases": [],
  "metrics": {},
  "approval": {},
  "approval_lifecycle": {},
  "operator_actions": [],
  "policy": {},
  "promotion": {},
  "rollout": {},
  "band_transport": {},
  "queue_status": "string",
  "repair_iterations": [],
  "repair_summary": {}
}
```

## Operator Action Schema

```json
{
  "mission_id": "string",
  "action_type": "assigned | review_requested | approved | rejected | commented | replayed",
  "acting_operator": "string",
  "assigned_operator": "string",
  "operator_display_name": "string",
  "reason": "string",
  "timestamp": "YYYY-MM-DD HH:MM:SS UTC",
  "metadata": {}
}
```

## Decision Packet Schema

```json
{
  "mission_id": "string",
  "room_id": "string",
  "band_transport_mode": "string",
  "band_transport_status": "string",
  "approval_mode": "string",
  "approval_state": "string",
  "operator_decision": "string",
  "repair_iterations": [],
  "failure_shape": "string",
  "winning_strategy": "string",
  "promotion_status": "string",
  "release_risk_level": "string",
  "rollout_status": "string",
  "target_environment": "string",
  "audit_hash": "sha256"
}
```

## Screenshot Slots

Use these named screenshots for the final submission package:

- `home`
- `mission-running`
- `operator-review`
- `promotion-rollout`
- `final-summary`
- `artifact-tabs`
- `history-replay`
