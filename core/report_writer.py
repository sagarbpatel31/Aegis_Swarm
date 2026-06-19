from __future__ import annotations

import json
from pathlib import Path


def write_audit_report(output_path: Path, payload: dict[str, object]) -> None:
    transcript = payload["transcript"]
    band_events = payload["band_events"]
    changed_files = payload["changed_files"]
    telemetry = payload["telemetry_report"]
    regression = payload["regression_report"]
    decision_packet = payload["decision_packet"]
    repair_report = payload.get("repair_report", {})
    strategy_evaluation_report = payload.get("strategy_evaluation_report", {})
    promotion_report = payload.get("promotion_report", {})
    rollout_report = payload.get("rollout_report", {})
    operator_actions = decision_packet.get("operator_actions", [])

    lines = [
        "# Aegis Swarm Audit Report",
        "",
        f"Final decision: **{payload['final_decision']}**",
        "",
        "## Mission Summary",
        f"- Iterations: {payload['iterations']}",
        f"- Scenario: `{decision_packet['scenario_name']}`",
        f"- Changed files: {len(changed_files)}",
        f"- Telemetry exit code: {telemetry['exit_code']}",
        f"- Regression exit code: {regression['exit_code']}",
        f"- Risk gate: `{decision_packet['risk_gate_status']}`",
        f"- Approval mode: `{decision_packet['approval_mode']}`",
        f"- Policy profile: `{decision_packet.get('policy_profile', 'disabled')}`",
        f"- Policy outcome: `{decision_packet.get('policy_outcome', 'passthrough')}`",
        f"- Operator decision: `{decision_packet['operator_decision']}`",
        f"- Mission id: `{decision_packet['mission_id']}`",
        f"- Band mode: `{decision_packet['band_mode']}`",
        f"- Band room: `{decision_packet['room_id']}`",
        f"- Band transport: `{decision_packet['band_transport_status']}`",
        f"- Mission branch: `{decision_packet['branch_name']}`",
        f"- Audit hash: `{decision_packet['audit_hash']}`",
        "",
        "## Final Decision Packet",
        "```json",
        json.dumps(decision_packet, indent=2),
        "```",
        "",
        "## Git Mission Data",
        f"- Sabotage commit: `{decision_packet['sabotage_commit']['hash']}`",
        f"- Patch commit: `{decision_packet['patch_commit']['hash']}`",
        f"- Retry count: `{decision_packet['retry_count']}`",
        f"- Repair outcome: `{decision_packet.get('repair_outcome', 'unknown')}`",
        f"- Successful iteration: `{decision_packet.get('successful_iteration')}`",
        f"- Blocking reasons: `{', '.join(decision_packet['blocking_reasons']) if decision_packet['blocking_reasons'] else 'none'}`",
        f"- Rollback plan: `{decision_packet['rollback_plan']}`",
        "",
        "### Sabotage Diff",
        "```diff",
        decision_packet["sabotage_commit"]["diff"],
        "```",
        "",
        "### Patch Diff",
        "```diff",
        decision_packet["patch_commit"]["diff"],
        "```",
        "",
        "## Band Room Events",
        *[
            f"- {event['timestamp']} | {event['event_type']} | room={event['room_id']} | task={event['task_id']} | status={event['status']} | owner={event['owner']}"
            for event in band_events
        ],
        "",
            "## Agent Transcript",
    ]

    for entry in transcript:
        lines.extend(
            [
                f"- {entry['timestamp']} | {entry['agent']}",
                f"  {entry['message']}",
            ]
        )

    operator_action_lines = [
        f"- {action['timestamp']} | {action['action_type']} | acting={action['acting_operator']} | assigned={action['assigned_operator']} | {action['reason']}"
        for action in operator_actions
    ] or ["- none"]

    lines.extend(
        [
            "",
            "## Operator Actions",
            *operator_action_lines,
            "",
            "## Changed Files",
            *[f"- {path}" for path in changed_files],
            "",
            "## Telemetry Result",
            "```json",
            json.dumps(telemetry, indent=2),
            "```",
            "",
            "## Regression Result",
            "```json",
            json.dumps(regression, indent=2),
            "```",
            "",
            "## Repair Report",
            "```json",
            json.dumps(repair_report, indent=2),
            "```",
            "",
            "## Strategy Evaluation Report",
            "```json",
            json.dumps(strategy_evaluation_report, indent=2),
            "```",
            "",
            "## Promotion Decision",
            "```json",
            json.dumps(promotion_report, indent=2),
            "```",
            "",
            "## Rollout Decision",
            "```json",
            json.dumps(rollout_report, indent=2),
            "```",
        ]
    )

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
