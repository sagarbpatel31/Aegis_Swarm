from __future__ import annotations

from dataclasses import asdict
import json
import time
from pathlib import Path

import streamlit as st

from core.band_client import current_band_mode_label
from core.demo_ops import (
    SCREENSHOT_SLOTS,
    collect_demo_readiness,
    find_fallback_replay_mission,
    find_hero_mission,
    judge_demo_profile,
    seed_demo_dataset,
)
from core.history import (
    MissionPersistence,
    band_mode_display,
    compare_history_records,
    compare_mission_postures,
    compare_routing_checkpoints,
    derive_attempted_strategy_summary,
    derive_checkpoint_agent,
    derive_checkpoint_phase,
    derive_checkpoint_summary,
    derive_failure_shape,
    derive_fallback_used,
    derive_last_patch_strategy,
    derive_routing_lane,
    derive_routing_checkpoint,
    diff_policy_rule_snapshots,
    derive_queue_status,
    explain_single_mission,
    explain_mission_differences,
    filter_history_records,
    find_related_mission,
    summarize_related_missions,
    summarize_mission_posture,
    summarize_queue,
    summarize_history,
)
from core.policy_store import default_policy_config, load_policy_config, save_policy_config
from core.workflow import AegisSwarmWorkflow


APP_ROOT = Path(__file__).resolve().parent
DISPLAY_PHASE_LABELS = {
    "sabotage": "Fault Injected",
    "telemetry": "Failure Detected",
    "patch": "Patch Proposed",
    "risk gate": "Risk Gate Reviewing",
    "approval gate": "Operator Approval",
    "audit": "Tests Passed",
    "promotion gate": "Promotion Review",
    "rollout gate": "Rollout Simulation",
    "final report": "Mission Resolved",
}


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _read_json(path: Path) -> str:
    if not path.exists():
        return "{}"
    return json.dumps(json.loads(path.read_text(encoding="utf-8")), indent=2)


def _status_badge(label: str, tone: str = "neutral") -> str:
    palette = {
        "success": ("#d7f7e3", "#0b6b37"),
        "warning": ("#fff0c2", "#8a5a00"),
        "danger": ("#ffe0dc", "#a1260d"),
        "neutral": ("#e7edf5", "#294866"),
    }
    background, foreground = palette[tone]
    return (
        f"<span style='display:inline-block;padding:0.25rem 0.6rem;border-radius:999px;"
        f"background:{background};color:{foreground};font-size:0.8rem;font-weight:700;'>{label}</span>"
    )


def _readiness_tone(is_ready: bool) -> str:
    return "success" if is_ready else "warning"


def _render_demo_readiness_strip(readiness: dict[str, object]) -> None:
    cards = [
        ("Band Mode", str(readiness["band_mode"]), True),
        ("Hero Scenario", str(readiness["judge_profile"]["scenario"]), True),
        ("Hero Mission", str(readiness["latest_mission_id"] or "unavailable"), bool(readiness["hero_mission_available"])),
        ("Fallback Replay", str(readiness["fallback_replay_mission_id"] or "unavailable"), bool(readiness["fallback_replay_mission_id"])),
        (
            "Screenshots",
            f"{int(readiness['screenshot_count'])}/{len(SCREENSHOT_SLOTS)}",
            bool(readiness["screenshots_present"]),
        ),
        ("Artifacts", "validated" if readiness["artifact_validation_passed"] else "attention needed", bool(readiness["artifact_validation_passed"])),
    ]
    markup = "".join(
        f"""
        <div style="flex:1;min-width:150px;padding:0.85rem 0.9rem;background:#ffffff;border:1px solid #d8e3ef;border-radius:16px;">
          <div style="font-size:0.78rem;color:#5c7088;font-weight:700;">{label}</div>
          <div style="margin-top:0.35rem;color:#10263f;font-weight:850;word-break:break-word;">{value}</div>
          <div style="margin-top:0.55rem;">{_status_badge('READY' if ready else 'CHECK', _readiness_tone(ready))}</div>
        </div>
        """
        for label, value, ready in cards
    )
    st.markdown(
        (
            "<div style='background:linear-gradient(180deg,#ffffff 0%,#f8fbfd 100%);border:1px solid #d8e3ef;"
            "border-radius:22px;padding:1rem 1.05rem;box-shadow:0 12px 28px rgba(18,38,63,0.06);margin:0.35rem 0 1rem 0;'>"
            "<div style='font-size:1.05rem;color:#10263f;font-weight:900;'>Demo Readiness</div>"
            "<div style='margin-top:0.3rem;color:#486581;'>Judge-mode status for the hosted or local demo path.</div>"
            f"<div style='display:flex;gap:0.75rem;flex-wrap:wrap;margin-top:0.85rem;'>{markup}</div>"
            "</div>"
        ),
        unsafe_allow_html=True,
    )


def _open_history_bundle_in_console(persistence: MissionPersistence, mission_id: str, *, replay: bool) -> None:
    if replay:
        persistence.log_replay_action(
            mission_id,
            acting_operator=operator_name,
            reason="Operator opened replay from Demo Readiness.",
        )
        st.session_state.history_replay_logged_for = mission_id
    else:
        st.session_state.history_replay_logged_for = None
    st.session_state.history_selected_id = mission_id
    st.session_state.history_replay_toggle = replay
    st.session_state.mission_result = persistence.load_mission_bundle(mission_id)


def _phase_card(phase: dict[str, str], index: int) -> str:
    display_name = DISPLAY_PHASE_LABELS.get(phase["name"], phase["name"].title())
    tone = "success" if phase["status"] == "complete" else "warning"
    return f"""
    <div style="background:linear-gradient(180deg,#ffffff 0%,#f7fafc 100%);border:1px solid #d8e3ef;
    border-radius:18px;padding:1rem;min-height:132px;box-shadow:0 10px 25px rgba(18,38,63,0.05);">
      <div style="font-size:0.8rem;color:#5c7088;font-weight:700;letter-spacing:0.04em;">PHASE {index}</div>
      <div style="font-size:1.15rem;color:#10263f;font-weight:800;margin-top:0.35rem;">{display_name}</div>
      <div style="margin-top:0.75rem;">{_status_badge(phase['status'].upper(), tone)}</div>
    </div>
    """


def _timeline_markup(phases: list[dict[str, str]], checkpoint_phase: str = "") -> str:
    blocks = []
    for index, phase in enumerate(phases, start=1):
        is_checkpoint = phase["name"] == checkpoint_phase
        tone = "#8a5a00" if is_checkpoint else "#5c7088"
        marker = (
            "<span style='display:inline-block;margin-left:0.45rem;padding:0.12rem 0.45rem;border-radius:999px;"
            "background:#fff0c2;color:#8a5a00;font-size:0.72rem;font-weight:800;'>DECISIVE</span>"
            if is_checkpoint
            else ""
        )
        blocks.append(
            f"""
            <div style="display:flex;align-items:center;gap:0.8rem;">
              <div style="width:40px;height:40px;border-radius:50%;background:#0f766e;color:#fff;
              display:flex;align-items:center;justify-content:center;font-weight:800;">{index}</div>
              <div>
                <div style="font-size:0.8rem;color:{tone};font-weight:700;">{phase['status'].upper()}</div>
                <div style="font-size:1rem;color:#10263f;font-weight:700;">{DISPLAY_PHASE_LABELS.get(phase['name'], phase['name'].title())}{marker}</div>
              </div>
            </div>
            """
        )
    return (
        "<div style='display:flex;flex-direction:column;gap:1rem;padding:1rem 0;'>"
        + "<div style='width:3px;background:linear-gradient(180deg,#9bd3c8 0%,#0f766e 100%);position:absolute;left:19px;top:48px;bottom:28px;'></div>"
        + "".join(f"<div style='position:relative;padding-left:0.1rem;'>{block}</div>" for block in blocks)
        + "</div>"
    )


def _transcript_card(entry: dict[str, object]) -> str:
    display_names = {
        "SaboteurAgent": "SaboteurAgent",
        "TelemetryMonitorAgent": "TelemetryMonitor",
        "PatchEngineerAgent": "PatchEngineer",
        "RiskGateAgent": "RiskGate",
        "PromotionGateAgent": "PromotionGate",
        "RolloutGateAgent": "RolloutGate",
        "RegressionAuditorAgent": "RegressionAuditor",
        "IncidentScribeAgent": "IncidentScribe",
        "OperatorConsole": "OperatorConsole",
    }
    route = ""
    if entry["mentions"]:
        route = f"{display_names.get(str(entry['agent']), str(entry['agent']))} → @{display_names.get(str(entry['mentions'][0]), str(entry['mentions'][0]))}"
    return f"""
    <div style="background:#0f172a;border-radius:18px;padding:1rem 1rem 0.9rem 1rem;border:1px solid #1e293b;">
      <div style="display:flex;justify-content:space-between;gap:1rem;align-items:center;">
        <div style="color:#f8fafc;font-weight:800;">{route or entry['agent']}</div>
        <div style="color:#94a3b8;font-size:0.8rem;">{entry['timestamp']}</div>
      </div>
      <div style="color:#cbd5e1;margin-top:0.65rem;line-height:1.55;">{entry['message']}</div>
    </div>
    """


def _packet_tone(status: str) -> str:
    if status == "APPROVED":
        return "success"
    if status == "REJECTED":
        return "danger"
    return "warning"


def _promotion_tone(status: str) -> str:
    if status == "promote_ready":
        return "success"
    if status == "blocked":
        return "danger"
    return "warning"


def _rollout_tone(status: str) -> str:
    if status == "canary_ready":
        return "success"
    if status == "hold_rollout":
        return "danger"
    return "warning"


def _repair_outcome_badge(packet: dict[str, object]) -> str:
    outcome = str(packet.get("repair_outcome", "unknown"))
    label_map = {
        "first_pass_recovery": "First-Pass Recovery",
        "recovered_after_retry": "Recovered After Retry",
        "failed_after_max_iterations": "Failed After Max Iterations",
        "no_repair_attempt": "No Repair Attempt",
    }
    tone = "success" if outcome in {"first_pass_recovery", "recovered_after_retry"} else "danger"
    return _status_badge(label_map.get(outcome, outcome.replace("_", " ").title()), tone)


def _repair_outcome_label(outcome: str) -> str:
    mapping = {
        "first_pass_recovery": "First-Pass Recovery",
        "recovered_after_retry": "Recovered After Retry",
        "failed_after_max_iterations": "Failed After Max Iterations",
        "no_repair_attempt": "No Repair Attempt",
    }
    return mapping.get(outcome, outcome.replace("_", " ").title())


def _build_executive_summary(result: dict[str, object]) -> dict[str, str]:
    metrics = result["metrics"]
    packet = result["decision_packet"]
    repair_report = packet.get("repair_report", {})
    return {
        "Time to detect": f"{metrics['time_to_detect_seconds']:.1f}s",
        "Time to patch": f"{metrics['time_to_patch_seconds']:.1f}s",
        "Tests before": packet["tests_before"]["summary"],
        "Tests after": packet["tests_after"]["summary"],
        "Risk decision": packet["risk_gate_status"],
        "Repair outcome": packet.get("repair_outcome", "unknown"),
        "Successful iteration": str(packet.get("successful_iteration") or "n/a"),
        "Winning strategy": str(packet.get("winning_strategy") or repair_report.get("last_patch_strategy") or "unknown"),
        "Failure shape": str(packet.get("failure_shape") or "unknown"),
        "Fallback used": "Yes" if bool(packet.get("fallback_used")) else "No",
        "Promotion status": str(packet.get("promotion_status") or "unknown"),
        "Release risk": f"{packet.get('release_risk_level', 'unknown')} ({packet.get('release_risk_score', 'n/a')})",
        "Rollout status": str(packet.get("rollout_status") or "unknown"),
        "Environment": str(packet.get("target_environment") or "unknown"),
        "Policy outcome": packet.get("policy_outcome", "passthrough"),
        "Approval path": "Operator Approved" if packet["approval_mode"] == "manual-review-required" else "Autonomous Approval",
        "Final status": packet["approval_status"],
    }


def _executive_summary_card(summary: dict[str, str]) -> str:
    rows = "".join(
        f"""
        <div style="display:flex;justify-content:space-between;gap:1rem;padding:0.55rem 0;border-bottom:1px solid #e7eef5;">
          <div style="color:#5c7088;font-weight:700;">{label}</div>
          <div style="color:#10263f;font-weight:800;text-align:right;">{value}</div>
        </div>
        """
        for label, value in summary.items()
    )
    return f"""
    <div style="background:linear-gradient(180deg,#ffffff 0%,#f9fbfd 100%);border:1px solid #d8e3ef;border-radius:22px;
    padding:1.1rem 1.2rem;box-shadow:0 12px 28px rgba(18,38,63,0.06);">
      <div style="font-size:1.05rem;color:#10263f;font-weight:900;">Judge Summary</div>
      <div style="margin-top:0.65rem;">{rows}</div>
    </div>
    """


def _mission_header_strip(result: dict[str, object]) -> str:
    packet = result["decision_packet"]
    items = [
        ("Scenario", packet["scenario_name"]),
        ("Band Mode", band_mode_display(packet)),
        ("Room ID", packet["room_id"]),
        ("Mission ID", packet["mission_id"]),
        ("Branch", packet["branch_name"]),
        ("Promotion", packet.get("promotion_status", "unknown")),
        ("Rollout", packet.get("rollout_status", "unknown")),
        ("Final Status", packet["approval_status"]),
    ]
    cells = "".join(
        f"""
        <div style="flex:1;min-width:145px;padding:0.8rem 0.9rem;background:#ffffff;border:1px solid #d8e3ef;border-radius:16px;">
          <div style="font-size:0.78rem;color:#5c7088;font-weight:700;">{label}</div>
          <div style="margin-top:0.3rem;color:#10263f;font-weight:800;word-break:break-word;">{value}</div>
        </div>
        """
        for label, value in items
    )
    return f"<div style='display:flex;gap:0.75rem;flex-wrap:wrap;margin:0.25rem 0 0.4rem 0;'>{cells}</div>"


def _mission_metrics_card(result: dict[str, object]) -> str:
    metrics = result["metrics"]
    packet = result["decision_packet"]
    pairs = [
        ("Time to detect", f"{metrics['time_to_detect_seconds']:.1f}s"),
        ("Time to patch", f"{metrics['time_to_patch_seconds']:.1f}s"),
        ("Risk review", f"{metrics['time_in_risk_review_seconds']:.1f}s"),
        ("Total mission", f"{metrics['total_mission_duration_seconds']:.1f}s"),
        ("Retry count", str(packet["retry_count"])),
        ("Total iterations", str(packet.get("repair_report", {}).get("total_iterations", packet["retry_count"] + 1))),
    ]
    rows = "".join(
        f"<div style='display:flex;justify-content:space-between;gap:1rem;padding:0.5rem 0;border-bottom:1px solid #e7eef5;'><div style='color:#5c7088;font-weight:700;'>{label}</div><div style='color:#10263f;font-weight:800;'>{value}</div></div>"
        for label, value in pairs
    )
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;box-shadow:0 12px 26px rgba(18,38,63,0.05);">
      <div style="font-size:1rem;color:#10263f;font-weight:900;">Mission Metrics</div>
      <div style="margin-top:0.55rem;">{rows}</div>
    </div>
    """


def _repair_summary_card(packet: dict[str, object]) -> str:
    repair_report = packet.get("repair_report", {})
    attempted = repair_report.get("all_attempted_strategies", [])
    attempted_list = (
        "".join(f"<li style='margin:0.2rem 0;'>{strategy}</li>" for strategy in attempted)
        if attempted
        else "<li style='margin:0.2rem 0;'>No patch strategies recorded.</li>"
    )
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;box-shadow:0 12px 26px rgba(18,38,63,0.05);">
      <div style="display:flex;justify-content:space-between;gap:1rem;align-items:center;">
        <div style="font-size:1rem;color:#10263f;font-weight:900;">Repair Strategy</div>
        <div>{_repair_outcome_badge(packet)}</div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.7rem 1rem;margin-top:0.75rem;">
        <div style="color:#334e68;"><strong>Successful iteration:</strong> {packet.get('successful_iteration') or 'n/a'}</div>
        <div style="color:#334e68;"><strong>Total iterations:</strong> {repair_report.get('total_iterations', packet.get('retry_count', 0) + 1)}</div>
        <div style="color:#334e68;"><strong>Repair confidence:</strong> {packet.get('repair_confidence', 'unknown')}</div>
        <div style="color:#334e68;"><strong>Retry count:</strong> {packet.get('retry_count', 0)}</div>
        <div style="color:#334e68;"><strong>Failure shape:</strong> {packet.get('failure_shape', 'unknown')}</div>
        <div style="color:#334e68;"><strong>Fallback used:</strong> {'Yes' if packet.get('fallback_used') else 'No'}</div>
      </div>
      <div style="margin-top:0.7rem;color:#334e68;"><strong>Winning strategy:</strong> {packet.get('winning_strategy', repair_report.get('last_patch_strategy', 'unknown'))}</div>
      <div style="margin-top:0.45rem;color:#334e68;"><strong>Fallback strategy:</strong> {repair_report.get('iterations', [{}])[-1].get('fallback_strategy', 'same_as_primary') if repair_report.get('iterations') else 'same_as_primary'}</div>
      <div style="margin-top:0.55rem;color:#334e68;"><strong>Attempted strategy chain:</strong></div>
      <ul style="margin:0.35rem 0 0 1.1rem;color:#334e68;line-height:1.5;padding-left:0.3rem;">{attempted_list}</ul>
    </div>
    """


def _mission_control_card(phases: list[dict[str, str]], demo_mode: bool) -> str:
    active_index = 0 if demo_mode else max(len(phases) - 1, 0)
    cards = []
    for idx, phase in enumerate(phases):
        active = idx == active_index
        tone = "success" if phase["status"] == "complete" else "warning"
        cards.append(
            f"""
            <div style="padding:0.85rem 0.95rem;border-radius:16px;border:1px solid {'#0f766e' if active else '#d8e3ef'};
            background:{'#ecfdf5' if active else '#ffffff'};min-width:130px;">
              <div style="font-size:0.78rem;color:#5c7088;font-weight:700;">STEP {idx + 1}</div>
              <div style="margin-top:0.3rem;color:#10263f;font-weight:800;">{DISPLAY_PHASE_LABELS.get(phase['name'], phase['name'].title())}</div>
              <div style="margin-top:0.45rem;">{_status_badge(phase['status'].upper(), tone)}</div>
            </div>
            """
        )
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;box-shadow:0 10px 24px rgba(18,38,63,0.05);">
      <div style="font-size:0.85rem;color:#5c7088;font-weight:700;letter-spacing:0.04em;">MISSION CONTROL</div>
      <div style="display:flex;gap:0.8rem;flex-wrap:wrap;margin-top:0.9rem;">{''.join(cards)}</div>
    </div>
    """


def _progress_timeline(phases: list[dict[str, str]]) -> str:
    items = []
    for phase in phases:
        tone = "#0f766e" if phase["status"] == "complete" else "#f59e0b"
        items.append(
            f"""
            <div style="flex:1;min-width:120px;">
              <div style="height:8px;border-radius:999px;background:{tone};"></div>
              <div style="margin-top:0.55rem;font-size:0.82rem;color:#5c7088;font-weight:700;">{phase['status'].upper()}</div>
              <div style="margin-top:0.2rem;font-size:0.98rem;color:#10263f;font-weight:800;">{DISPLAY_PHASE_LABELS.get(phase['name'], phase['name'].title())}</div>
            </div>
            """
        )
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;box-shadow:0 10px 24px rgba(18,38,63,0.05);">
      <div style="font-size:0.85rem;color:#5c7088;font-weight:700;letter-spacing:0.04em;">MISSION PROGRESS</div>
      <div style="display:flex;gap:0.8rem;align-items:flex-start;margin-top:0.9rem;flex-wrap:wrap;">{''.join(items)}</div>
    </div>
    """


def _effective_scenario_policy(config: dict[str, object], scenario: dict[str, object]) -> dict[str, object]:
    override = dict(config.get("scenario_overrides", {}).get(str(scenario["name"]), {}))
    return {
        "recommended_policy_profile": str(override.get("recommended_policy_profile", scenario["recommended_policy_profile"])),
        "recommended_promotion_profile": str(override.get("recommended_promotion_profile", scenario["recommended_promotion_profile"])),
        "recommended_rollout_profile": str(override.get("recommended_rollout_profile", scenario["recommended_rollout_profile"])),
        "recommended_environment": str(override.get("recommended_environment", scenario["recommended_environment"])),
        "policy_notes": str(override.get("policy_notes", scenario["policy_notes"])),
        "promotion_notes": str(override.get("promotion_notes", scenario["promotion_notes"])),
        "default_release_risk_level": str(override.get("default_release_risk_level", scenario["default_release_risk_level"])),
        "rollout_notes": str(override.get("rollout_notes", scenario["rollout_notes"])),
        "default_rollout_path": str(override.get("default_rollout_path", scenario["default_rollout_path"])),
        "auto_approve_on_first_pass": bool(override.get("auto_approve_on_first_pass", scenario["auto_approve_on_first_pass"])),
        "manual_review_on_retry_recovery": bool(
            override.get("manual_review_on_retry_recovery", scenario["manual_review_on_retry_recovery"])
        ),
    }


def _scenario_card(scenario: dict[str, object], config: dict[str, object]) -> str:
    effective_policy = _effective_scenario_policy(config, scenario)
    tests = "".join(f"<li><code>{test_name}</code></li>" for test_name in scenario["expected_failing_tests"])
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1.1rem 1.15rem;box-shadow:0 10px 25px rgba(18,38,63,0.05);">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:1rem;">
        <div style="font-size:1.15rem;color:#10263f;font-weight:800;">{scenario['name']}</div>
        <div>{_status_badge(str(scenario['risk_category']).upper(), 'warning')}</div>
      </div>
      <div style="margin-top:0.5rem;color:#334e68;line-height:1.55;">{scenario['description']}</div>
      <div style="margin-top:0.85rem;color:#10263f;"><strong>Injected bug:</strong> {scenario['injected_bug_behavior']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Patch strategy:</strong> {scenario['patch_strategy']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Risk notes:</strong> {scenario['risk_notes']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Recommended policy:</strong> {effective_policy['recommended_policy_profile']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Policy notes:</strong> {effective_policy['policy_notes']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Recommended promotion profile:</strong> {effective_policy['recommended_promotion_profile']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Promotion notes:</strong> {effective_policy['promotion_notes']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Default release risk:</strong> {effective_policy['default_release_risk_level']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Recommended rollout profile:</strong> {effective_policy['recommended_rollout_profile']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Recommended environment:</strong> {effective_policy['recommended_environment']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Default rollout path:</strong> {effective_policy['default_rollout_path']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Rollout notes:</strong> {effective_policy['rollout_notes']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Rollback:</strong> {scenario['recommended_rollback']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Business impact:</strong> {scenario['business_impact']}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Target file:</strong> <code>{scenario['target_file']}</code></div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Expected failing tests:</strong><ul style="margin:0.3rem 0 0 1.2rem;">{tests}</ul></div>
    </div>
    """


def _policy_dashboard_card(selected_profile: str, scenario: dict[str, object], config: dict[str, object]) -> str:
    effective_policy = _effective_scenario_policy(config, scenario)
    effective_profile = effective_policy["recommended_policy_profile"] if selected_profile == "scenario-default" else selected_profile
    first_pass_mode = "manual-review-required" if not effective_policy["auto_approve_on_first_pass"] and selected_profile == "scenario-default" else "auto-approve-safe"
    retry_mode = "manual-review-required" if effective_policy["manual_review_on_retry_recovery"] else first_pass_mode
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1.1rem 1.15rem;box-shadow:0 10px 25px rgba(18,38,63,0.05);">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:1rem;">
        <div style="font-size:1.05rem;color:#10263f;font-weight:900;">Policy Dashboard</div>
        <div>{_status_badge(effective_profile.upper(), 'neutral')}</div>
      </div>
      <div style="margin-top:0.55rem;color:#334e68;"><strong>Selected profile:</strong> {selected_profile}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Effective profile:</strong> {effective_profile}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Scenario recommendation:</strong> {effective_policy['recommended_policy_profile']}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Promotion recommendation:</strong> {effective_policy['recommended_promotion_profile']}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Default release risk:</strong> {effective_policy['default_release_risk_level']}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Rollout profile:</strong> {effective_policy['recommended_rollout_profile']}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Environment target:</strong> {effective_policy['recommended_environment']}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Default rollout path:</strong> {effective_policy['default_rollout_path']}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>First-pass path:</strong> {first_pass_mode if selected_profile == 'scenario-default' else 'Policy-specific evaluation'}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Retry recovery path:</strong> {retry_mode if selected_profile == 'scenario-default' else 'Policy-specific evaluation'}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Scenario notes:</strong> {effective_policy['policy_notes']}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Promotion notes:</strong> {effective_policy['promotion_notes']}</div>
      <div style="margin-top:0.35rem;color:#334e68;"><strong>Rollout notes:</strong> {effective_policy['rollout_notes']}</div>
    </div>
    """


def _default_operator_decision(
    *,
    approval_mode: str,
    policy_profile: str,
    scenario: dict[str, object],
    config: dict[str, object],
) -> tuple[str, str, str]:
    effective_policy = _effective_scenario_policy(config, scenario)
    if approval_mode == "manual-review-required":
        return "pending", "Mission queued for operator review.", "mission-control"
    if policy_profile == "strict-review":
        return "pending", "Mission queued for operator review by strict policy.", "mission-control"
    if policy_profile == "scenario-default" and not effective_policy["auto_approve_on_first_pass"]:
        return "pending", "Mission queued for operator review by scenario-default policy.", "mission-control"
    return "approved", "", "system:auto-approve"


def _render_policy_editor(project_root: Path, config: dict[str, object]) -> dict[str, object]:
    st.sidebar.markdown("### Policy Config")
    editable = json.loads(json.dumps(config))
    with st.sidebar.expander("Edit Local Policy Rules", expanded=False):
        profile_to_edit = st.selectbox(
            "Profile Rule Set",
            options=["balanced-demo", "strict-review"],
            index=0,
            key="policy_editor_profile",
        )
        profile_rules = editable["profiles"][profile_to_edit]
        profile_rules["first_pass_auto_approve"] = st.checkbox(
            "First-pass auto approve",
            value=bool(profile_rules["first_pass_auto_approve"]),
            key=f"{profile_to_edit}-first-pass",
        )
        profile_rules["require_manual_review_on_retry_recovery"] = st.checkbox(
            "Retry recovery requires manual review",
            value=bool(profile_rules["require_manual_review_on_retry_recovery"]),
            key=f"{profile_to_edit}-retry-review",
        )
        profile_rules["block_on_failed_after_max_iterations"] = st.checkbox(
            "Block on max iterations exhausted",
            value=bool(profile_rules["block_on_failed_after_max_iterations"]),
            key=f"{profile_to_edit}-block-failed",
        )
        profile_rules["financial_integrity_requires_manual_review"] = st.checkbox(
            "Financial integrity requires manual review",
            value=bool(profile_rules["financial_integrity_requires_manual_review"]),
            key=f"{profile_to_edit}-financial-review",
        )
        profile_rules["hold_retry_recoveries_for_promotion"] = st.checkbox(
            "Hold retry recoveries for promotion",
            value=bool(profile_rules["hold_retry_recoveries_for_promotion"]),
            key=f"{profile_to_edit}-promotion-retry-hold",
        )
        profile_rules["hold_financial_integrity_for_promotion"] = st.checkbox(
            "Hold financial integrity for promotion",
            value=bool(profile_rules["hold_financial_integrity_for_promotion"]),
            key=f"{profile_to_edit}-promotion-financial-hold",
        )
        profile_rules["hold_fallback_recoveries_for_promotion"] = st.checkbox(
            "Hold fallback recoveries for promotion",
            value=bool(profile_rules["hold_fallback_recoveries_for_promotion"]),
            key=f"{profile_to_edit}-promotion-fallback-hold",
        )

        scenario_to_edit = st.selectbox(
            "Scenario Override",
            options=sorted(editable["scenario_overrides"].keys()),
            index=0,
            key="policy_editor_scenario",
        )
        scenario_override = editable["scenario_overrides"][scenario_to_edit]
        scenario_override["recommended_policy_profile"] = st.selectbox(
            "Scenario recommended profile",
            options=AegisSwarmWorkflow.available_policy_profiles(),
            index=AegisSwarmWorkflow.available_policy_profiles().index(str(scenario_override["recommended_policy_profile"])),
            key=f"{scenario_to_edit}-recommended-profile",
        )
        scenario_override["recommended_promotion_profile"] = st.selectbox(
            "Scenario promotion profile",
            options=AegisSwarmWorkflow.available_policy_profiles(),
            index=AegisSwarmWorkflow.available_policy_profiles().index(str(scenario_override["recommended_promotion_profile"])),
            key=f"{scenario_to_edit}-promotion-profile",
        )
        scenario_override["auto_approve_on_first_pass"] = st.checkbox(
            "Scenario auto-approve on first pass",
            value=bool(scenario_override["auto_approve_on_first_pass"]),
            key=f"{scenario_to_edit}-scenario-first-pass",
        )
        scenario_override["manual_review_on_retry_recovery"] = st.checkbox(
            "Scenario manual review on retry recovery",
            value=bool(scenario_override["manual_review_on_retry_recovery"]),
            key=f"{scenario_to_edit}-scenario-retry-review",
        )
        scenario_override["policy_notes"] = st.text_area(
            "Scenario policy notes",
            value=str(scenario_override["policy_notes"]),
            key=f"{scenario_to_edit}-scenario-notes",
            height=100,
        )
        scenario_override["promotion_notes"] = st.text_area(
            "Scenario promotion notes",
            value=str(scenario_override["promotion_notes"]),
            key=f"{scenario_to_edit}-scenario-promotion-notes",
            height=100,
        )
        scenario_override["default_release_risk_level"] = st.selectbox(
            "Scenario release risk",
            options=["low", "medium", "high"],
            index=["low", "medium", "high"].index(str(scenario_override["default_release_risk_level"])),
            key=f"{scenario_to_edit}-scenario-release-risk",
        )

        action_cols = st.columns(2)
        with action_cols[0]:
            if st.button("Save Policy Config", use_container_width=True, key="save-policy-config"):
                save_policy_config(project_root, editable)
                st.session_state.policy_config = editable
                st.rerun()
        with action_cols[1]:
            if st.button("Reset Policy Config", use_container_width=True, key="reset-policy-config"):
                reset = default_policy_config()
                save_policy_config(project_root, reset)
                st.session_state.policy_config = reset
                st.rerun()
    return editable


def _render_transcript_panel(transcript: list[dict[str, object]], demo_mode: bool, key_prefix: str) -> None:
    canonical_routes = [
        "SaboteurAgent → @TelemetryMonitor",
        "TelemetryMonitor → @PatchEngineer",
        "PatchEngineer → @RiskGate",
        "RiskGate → @ApprovalGate",
        "ApprovalGate → @RegressionAuditor",
        "RegressionAuditor → @PromotionGate",
        "PromotionGate → @RolloutGate",
        "RolloutGate → @IncidentScribe",
    ]
    st.markdown("  \n".join(f"- `{route}`" for route in canonical_routes))
    transcript_placeholder = st.container()
    if demo_mode:
        rendered: list[dict[str, object]] = []
        with transcript_placeholder:
            status_placeholder = st.empty()
            cards_placeholder = st.empty()
        for entry in transcript:
            rendered.append(entry)
            payload = entry.get("payload") or {}
            phase_key = str(payload.get("phase", "")).replace("_", " ")
            iteration_number = payload.get("iteration_number")
            iteration_suffix = f" | Iteration {iteration_number}" if iteration_number else ""
            with transcript_placeholder:
                status_placeholder.markdown(
                    f"**Live Status**: {DISPLAY_PHASE_LABELS.get(phase_key, 'Agent Update')}{iteration_suffix}"
                )
                cards_placeholder.markdown(
                    "".join(_transcript_card(item) for item in rendered),
                    unsafe_allow_html=True,
                )
            time.sleep(0.5)
    else:
        for entry in transcript:
            st.markdown(_transcript_card(entry), unsafe_allow_html=True)


def _render_artifact_tabs(result: dict[str, object]) -> None:
    decision_packet = result["decision_packet"]
    diagnostic_path = Path(result["diagnostic_report_path"])
    risk_gate_path = Path(result["risk_gate_report_path"])
    repair_report_path = Path(result["repair_report_path"])
    strategy_evaluation_path = Path(result["strategy_evaluation_report_path"])
    promotion_report_path = Path(result["promotion_report_path"])
    rollout_report_path = Path(result["rollout_report_path"])
    audit_path = Path(result["audit_report_path"])
    packet_path = Path(result["decision_packet_path"])

    tabs = st.tabs(["Decision Packet", "Diagnostic Report", "Risk Gate Report", "Repair Report", "Strategy Evaluation", "Promotion Report", "Rollout Report", "Audit Report", "Git Diffs"])
    with tabs[0]:
        st.download_button(
            "Download final_decision_packet.json",
            data=_read_json(packet_path),
            file_name="final_decision_packet.json",
            mime="application/json",
            use_container_width=True,
        )
        st.code(_read_json(packet_path), language="json")
    with tabs[1]:
        st.download_button(
            "Download diagnostic_report.json",
            data=_read_json(diagnostic_path),
            file_name="diagnostic_report.json",
            mime="application/json",
            use_container_width=True,
        )
        st.code(_read_json(diagnostic_path), language="json")
    with tabs[2]:
        st.download_button(
            "Download risk_gate_report.json",
            data=_read_json(risk_gate_path),
            file_name="risk_gate_report.json",
            mime="application/json",
            use_container_width=True,
        )
        st.code(_read_json(risk_gate_path), language="json")
    with tabs[3]:
        st.download_button(
            "Download repair_report.json",
            data=_read_json(repair_report_path),
            file_name="repair_report.json",
            mime="application/json",
            use_container_width=True,
        )
        st.code(_read_json(repair_report_path), language="json")
    with tabs[4]:
        st.download_button(
            "Download strategy_evaluation_report.json",
            data=_read_json(strategy_evaluation_path),
            file_name="strategy_evaluation_report.json",
            mime="application/json",
            use_container_width=True,
        )
        st.code(_read_json(strategy_evaluation_path), language="json")
    with tabs[5]:
        st.download_button(
            "Download promotion_report.json",
            data=_read_json(promotion_report_path),
            file_name="promotion_report.json",
            mime="application/json",
            use_container_width=True,
        )
        st.code(_read_json(promotion_report_path), language="json")
    with tabs[6]:
        st.download_button(
            "Download rollout_report.json",
            data=_read_json(rollout_report_path),
            file_name="rollout_report.json",
            mime="application/json",
            use_container_width=True,
        )
        st.code(_read_json(rollout_report_path), language="json")
    with tabs[7]:
        st.download_button(
            "Download audit_report.md",
            data=_read_text(audit_path),
            file_name="audit_report.md",
            mime="text/markdown",
            use_container_width=True,
        )
        st.code(_read_text(audit_path), language="markdown")
    with tabs[8]:
        st.markdown(f"**Sabotage Commit**: `{decision_packet['sabotage_commit']['hash']}`")
        st.code(decision_packet["sabotage_commit"]["diff"], language="diff")
        st.markdown(f"**Patch Commit**: `{decision_packet['patch_commit']['hash']}`")
        st.code(decision_packet["patch_commit"]["diff"], language="diff")


def _approval_review_card(packet: dict[str, object]) -> str:
    if packet["operator_decision"] in {"approve", "approved"}:
        tone = "success"
    elif packet["operator_decision"] == "reject":
        tone = "danger"
    else:
        tone = "warning"
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;box-shadow:0 10px 24px rgba(18,38,63,0.05);">
      <div style="font-size:0.85rem;color:#5c7088;font-weight:700;letter-spacing:0.04em;">APPROVAL REVIEW</div>
      <div style="margin-top:0.55rem;">{_status_badge(packet['operator_decision'].upper(), tone)}</div>
      <div style="margin-top:0.75rem;color:#10263f;"><strong>Mode:</strong> {packet['approval_mode']}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Policy profile:</strong> {packet.get('policy_profile', 'disabled')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Policy outcome:</strong> {packet.get('policy_outcome', 'passthrough')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Resolved approval mode:</strong> {packet.get('resolved_approval_mode', packet['approval_mode'])}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Approval state:</strong> {packet.get('approval_state', 'unknown')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Ready for review:</strong> {packet.get('ready_for_operator_review', False)}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Review requested:</strong> {packet.get('review_requested_at') or 'n/a'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Review completed:</strong> {packet.get('review_completed_at') or 'n/a'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Reviewer:</strong> {packet['approved_by'] or 'n/a'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Assigned operator:</strong> {packet.get('assigned_operator') or 'unassigned'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Acting operator:</strong> {packet.get('acting_operator') or 'n/a'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Last operator action:</strong> {packet.get('operator_action') or 'n/a'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Action reason:</strong> {packet.get('operator_action_reason') or 'none'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Approved at:</strong> {packet['approved_at'] or 'n/a'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Patch summary:</strong> {packet['patch_summary']}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Blocking reasons:</strong> {', '.join(packet['blocking_reasons']) if packet['blocking_reasons'] else 'none'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Rollback plan:</strong> {packet['rollback_plan']}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Changed files:</strong> {', '.join(packet['changed_files']) if packet['changed_files'] else 'none'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Operator notes:</strong> {packet['operator_notes'] or 'none'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Policy reasons:</strong> {', '.join(packet.get('policy_reasons', [])) or 'none'}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Band transport:</strong> {packet.get('band_transport_status', 'unknown')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Transport outcome:</strong> {packet.get('band_transport_outcome', 'unknown')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Fallback triggered:</strong> {'Yes' if packet.get('band_fallback_triggered') else 'No'}</div>
    </div>
    """


def _operator_action_log_card(packet: dict[str, object]) -> str:
    actions = packet.get("operator_actions", [])
    markup = (
        "".join(
            f"""
            <div style="border:1px solid #d8e3ef;border-radius:14px;padding:0.75rem 0.85rem;background:#ffffff;">
              <div style="display:flex;justify-content:space-between;gap:1rem;">
                <div style="color:#10263f;font-weight:900;">{action.get('action_type', 'unknown')}</div>
                <div style="color:#5c7088;font-size:0.8rem;">{action.get('timestamp', 'n/a')}</div>
              </div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Acting:</strong> {action.get('acting_operator', 'n/a')}</div>
              <div style="color:#334e68;"><strong>Assigned:</strong> {action.get('assigned_operator', 'unassigned') or 'unassigned'}</div>
              <div style="color:#334e68;"><strong>Reason:</strong> {action.get('reason', 'n/a')}</div>
            </div>
            """
            for action in actions
        )
        if actions
        else "<div style='color:#5c7088;'>No operator actions recorded.</div>"
    )
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;">
      <div style="font-size:0.85rem;color:#5c7088;font-weight:700;letter-spacing:0.04em;">OPERATOR ACTION LOG</div>
      <div style="display:flex;flex-direction:column;gap:0.7rem;margin-top:0.85rem;">{markup}</div>
    </div>
    """


def _promotion_decision_card(packet: dict[str, object]) -> str:
    reasons = packet.get("promotion_reasons", [])
    reason_markup = (
        "".join(f"<li style='margin:0.2rem 0;'>{reason}</li>" for reason in reasons)
        if reasons
        else "<li style='margin:0.2rem 0;'>No promotion holds were recorded.</li>"
    )
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;box-shadow:0 10px 24px rgba(18,38,63,0.05);">
      <div style="font-size:0.85rem;color:#5c7088;font-weight:700;letter-spacing:0.04em;">PROMOTION DECISION</div>
      <div style="margin-top:0.55rem;">{_status_badge(str(packet.get('promotion_status', 'unknown')).upper(), _promotion_tone(str(packet.get('promotion_status', 'unknown'))))}</div>
      <div style="margin-top:0.75rem;color:#10263f;"><strong>Recommendation:</strong> {packet.get('promotion_recommendation', 'n/a')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Release risk:</strong> {packet.get('release_risk_level', 'unknown')} ({packet.get('release_risk_score', 'n/a')})</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Rollback plan:</strong> {packet['rollback_plan']}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Changed files:</strong> {', '.join(packet['changed_files']) if packet['changed_files'] else 'none'}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Promotion reasons:</strong></div>
      <ul style="margin:0.25rem 0 0 1.1rem;color:#334e68;line-height:1.5;padding-left:0.3rem;">{reason_markup}</ul>
    </div>
    """


def _rollout_decision_card(packet: dict[str, object]) -> str:
    reasons = packet.get("rollout_reasons", [])
    stages = packet.get("rollout_stage_plan", [])
    reason_markup = (
        "".join(f"<li style='margin:0.2rem 0;'>{reason}</li>" for reason in reasons)
        if reasons
        else "<li style='margin:0.2rem 0;'>No rollout blockers were recorded.</li>"
    )
    stage_markup = (
        "".join(f"<li style='margin:0.2rem 0;'>{stage}</li>" for stage in stages)
        if stages
        else "<li style='margin:0.2rem 0;'>No rollout stages were recorded.</li>"
    )
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;box-shadow:0 10px 24px rgba(18,38,63,0.05);">
      <div style="font-size:0.85rem;color:#5c7088;font-weight:700;letter-spacing:0.04em;">ROLLOUT DECISION</div>
      <div style="margin-top:0.55rem;">{_status_badge(str(packet.get('rollout_status', 'unknown')).upper(), _rollout_tone(str(packet.get('rollout_status', 'unknown'))))}</div>
      <div style="margin-top:0.75rem;color:#10263f;"><strong>Environment:</strong> {packet.get('target_environment', 'unknown')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Rollout profile:</strong> {packet.get('rollout_profile', 'unknown')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Recommendation:</strong> {packet.get('rollout_recommendation', 'n/a')}</div>
      <div style="margin-top:0.35rem;color:#10263f;"><strong>Rollback readiness:</strong> {packet.get('rollback_readiness', 'n/a')}</div>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Rollout reasons:</strong></div>
      <ul style="margin:0.25rem 0 0 1.1rem;color:#334e68;line-height:1.5;padding-left:0.3rem;">{reason_markup}</ul>
      <div style="margin-top:0.45rem;color:#10263f;"><strong>Stage plan:</strong></div>
      <ul style="margin:0.25rem 0 0 1.1rem;color:#334e68;line-height:1.5;padding-left:0.3rem;">{stage_markup}</ul>
    </div>
    """


def _iteration_timeline_card(packet: dict[str, object]) -> str:
    cards = []
    for iteration in packet.get("repair_iterations", []):
        selected_strategy = iteration.get("selected_strategy") or iteration.get("patch_strategy_used") or "unknown"
        candidate_strategies = iteration.get("candidate_strategies") or []
        candidate_markup = "".join(f"<li style='margin:0.2rem 0;'>{strategy}</li>" for strategy in candidate_strategies)
        cards.append(
            f"""
            <div style="border:1px solid #d8e3ef;border-radius:16px;padding:0.85rem 0.95rem;background:#ffffff;">
              <div style="display:flex;justify-content:space-between;gap:1rem;">
                <div style="color:#10263f;font-weight:900;">Iteration {iteration['iteration_number']}</div>
                <div>{_status_badge(str(iteration['iteration_result']).replace('_', ' ').upper(), 'success' if iteration['iteration_result'] == 'approved' else 'warning')}</div>
              </div>
              <div style="margin-top:0.45rem;color:#334e68;"><strong>Trigger:</strong> {iteration['trigger_reason']}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Failure shape:</strong> {iteration.get('failure_shape', 'unknown')}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Selected strategy:</strong> {selected_strategy}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Selection reason:</strong> {iteration.get('selection_reason', 'n/a')}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Strategy rank:</strong> {iteration.get('strategy_rank', 'n/a')}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Fallback used:</strong> {'Yes' if int(iteration.get('strategy_rank', 1)) > 1 else 'No'}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Patch result:</strong> {iteration.get('patch_result', 'unknown')}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Confidence:</strong> {iteration['confidence_label']}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Diagnostic:</strong> {iteration['diagnostic_summary']}</div>
              <div style="margin-top:0.35rem;color:#334e68;"><strong>Candidate strategies:</strong></div>
              <ul style="margin:0.25rem 0 0 1.05rem;color:#334e68;line-height:1.45;padding-left:0.3rem;">{candidate_markup or '<li style="margin:0.2rem 0;">No candidates recorded.</li>'}</ul>
            </div>
            """
        )
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;">
      <div style="font-size:0.85rem;color:#5c7088;font-weight:700;letter-spacing:0.04em;">ITERATION TIMELINE</div>
      <div style="display:flex;flex-direction:column;gap:0.75rem;margin-top:0.9rem;">{''.join(cards) or '<div style="color:#5c7088;">No repair iterations recorded.</div>'}</div>
    </div>
    """


def _routing_checkpoint_card(checkpoint: dict[str, str]) -> str:
    return f"""
    <div style="background:linear-gradient(135deg,#fffdf5 0%,#fff7d6 100%);border:1px solid #f0df9a;
    border-radius:22px;padding:1rem 1.1rem;">
      <div style="display:flex;justify-content:space-between;gap:1rem;align-items:center;">
        <div style="color:#8a5a00;font-size:0.82rem;font-weight:800;letter-spacing:0.04em;">ROUTING CHECKPOINT</div>
        <div>{_status_badge(checkpoint['phase'].upper(), 'warning')}</div>
      </div>
      <div style="color:#10263f;font-size:1.05rem;font-weight:900;margin-top:0.35rem;">{checkpoint['summary']}</div>
      <div style="color:#6b4f00;line-height:1.5;margin-top:0.45rem;">{checkpoint['detail']}</div>
      <div style="color:#7c6b2d;margin-top:0.55rem;font-size:0.84rem;">
        <strong>Agent:</strong> {checkpoint['agent']} &nbsp;&nbsp;
        <strong>Timestamp:</strong> {checkpoint['timestamp'] or 'not captured'}
      </div>
    </div>
    """


def _mission_posture_card(posture: dict[str, str]) -> str:
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;">
      <div style="display:flex;justify-content:space-between;gap:1rem;align-items:center;">
        <div style="color:#5c7088;font-size:0.82rem;font-weight:800;letter-spacing:0.04em;">MISSION POSTURE</div>
        <div>{_status_badge(posture['routing_lane'].upper(), 'neutral')}</div>
      </div>
      <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.7rem 1rem;margin-top:0.75rem;">
        <div style="color:#334e68;"><strong>Queue status:</strong> {posture['queue_status']}</div>
        <div style="color:#334e68;"><strong>Approval state:</strong> {posture['approval_state']}</div>
        <div style="color:#334e68;"><strong>Policy outcome:</strong> {posture['policy_outcome']}</div>
        <div style="color:#334e68;"><strong>Repair outcome:</strong> {posture['repair_outcome']}</div>
        <div style="color:#334e68;"><strong>Approval mode:</strong> {posture['resolved_approval_mode']}</div>
        <div style="color:#334e68;"><strong>Promotion status:</strong> {posture['promotion_status']}</div>
        <div style="color:#334e68;"><strong>Release risk:</strong> {posture['release_risk_level']}</div>
        <div style="color:#334e68;"><strong>Rollout status:</strong> {posture['rollout_status']}</div>
        <div style="color:#334e68;"><strong>Environment:</strong> {posture['target_environment']}</div>
        <div style="color:#334e68;"><strong>Rollout profile:</strong> {posture['rollout_profile']}</div>
        <div style="color:#334e68;"><strong>Checkpoint phase:</strong> {posture['checkpoint_phase']}</div>
      </div>
      <div style="margin-top:0.7rem;color:#334e68;"><strong>Checkpoint summary:</strong> {posture['checkpoint_summary']}</div>
      <div style="color:#334e68;"><strong>Checkpoint agent:</strong> {posture['checkpoint_agent']}</div>
    </div>
    """


def _live_scenario_evidence_card(packet: dict[str, object], routing_checkpoint: dict[str, str]) -> str:
    posture = summarize_mission_posture(packet, packet, packet.get("timeline_events", []))
    return f"""
    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;">
      <div style="display:flex;justify-content:space-between;gap:1rem;align-items:center;">
        <div style="color:#5c7088;font-size:0.82rem;font-weight:800;letter-spacing:0.04em;">SCENARIO EVIDENCE</div>
        <div>{_status_badge(str(packet['risk_category']).upper(), 'warning')}</div>
      </div>
      <div style="color:#10263f;font-size:1.05rem;font-weight:900;margin-top:0.35rem;">{packet['scenario_name']}</div>
      <div style="color:#334e68;line-height:1.5;margin-top:0.45rem;">{packet['scenario_description']}</div>
      <div style="margin-top:0.6rem;color:#334e68;"><strong>Business impact:</strong> {packet['business_impact']}</div>
      <div style="color:#334e68;"><strong>Failure class:</strong> {packet['failure_classification']}</div>
      <div style="color:#334e68;"><strong>Queue status:</strong> {posture['queue_status']}</div>
      <div style="color:#334e68;"><strong>Routing lane:</strong> {posture['routing_lane']}</div>
      <div style="color:#334e68;"><strong>Policy outcome:</strong> {posture['policy_outcome']}</div>
      <div style="color:#334e68;"><strong>Repair outcome:</strong> {posture['repair_outcome']}</div>
      <div style="color:#334e68;"><strong>Approval mode:</strong> {posture['resolved_approval_mode']}</div>
      <div style="color:#334e68;"><strong>Recommended patch strategy:</strong> {packet['recommended_patch_strategy']}</div>
      <div style="color:#334e68;"><strong>Failure shape:</strong> {packet.get('failure_shape', 'unknown')}</div>
      <div style="color:#334e68;"><strong>Winning strategy:</strong> {packet.get('winning_strategy', 'unknown')}</div>
      <div style="color:#334e68;"><strong>Fallback used:</strong> {'Yes' if packet.get('fallback_used') else 'No'}</div>
      <div style="color:#334e68;"><strong>Promotion status:</strong> {packet.get('promotion_status', 'unknown')}</div>
      <div style="color:#334e68;"><strong>Release risk:</strong> {packet.get('release_risk_level', 'unknown')} ({packet.get('release_risk_score', 'n/a')})</div>
      <div style="color:#334e68;"><strong>Rollout status:</strong> {packet.get('rollout_status', 'unknown')}</div>
      <div style="color:#334e68;"><strong>Environment:</strong> {packet.get('target_environment', 'unknown')}</div>
      <div style="color:#334e68;"><strong>Checkpoint phase:</strong> {posture['checkpoint_phase']}</div>
      <div style="color:#334e68;"><strong>Checkpoint summary:</strong> {posture['checkpoint_summary']}</div>
    </div>
    """


def _render_mission_console(result: dict[str, object], *, demo_mode: bool, transcript_key: str) -> None:
    decision_packet = result["decision_packet"]
    routing_checkpoint = derive_routing_checkpoint(
        decision_packet,
        decision_packet,
        result.get("timeline_events", decision_packet.get("timeline_events", [])),
    )
    st.markdown(_mission_header_strip(result), unsafe_allow_html=True)

    top_left, top_mid, top_right = st.columns([1.4, 1.2, 1.2])
    with top_left:
        st.markdown(
            f"""
            <div style="background:linear-gradient(135deg,#10263f 0%,#163e63 100%);padding:1.25rem;border-radius:22px;
            box-shadow:0 18px 44px rgba(16,38,63,0.22);">
              <div style="color:#9ec5e6;font-size:0.82rem;font-weight:700;letter-spacing:0.05em;">MISSION STATUS</div>
              <div style="color:#ffffff;font-size:2rem;font-weight:900;margin-top:0.35rem;">{decision_packet['mission_status']}</div>
              <div style="margin-top:0.85rem;">{_status_badge(decision_packet['approval_status'], _packet_tone(decision_packet['approval_status']))}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with top_mid:
        st.metric("Tests Before", decision_packet["tests_before"]["summary"])
    with top_right:
        st.metric("Tests After", decision_packet["tests_after"]["summary"])

    branch_cols = st.columns([1, 1, 1])
    with branch_cols[0]:
        st.markdown(f"**Mission Branch**  \n`{decision_packet['branch_name']}`")
    with branch_cols[1]:
        st.markdown(f"**Audit Hash**  \n`{decision_packet['audit_hash']}`")
    with branch_cols[2]:
        st.markdown(f"**Rollback Plan**  \n{decision_packet['rollback_plan']}")

    st.markdown(_executive_summary_card(_build_executive_summary(result)), unsafe_allow_html=True)
    control_cols = st.columns([1.05, 0.85, 0.95])
    with control_cols[0]:
        st.markdown(_mission_control_card(result["phases"], demo_mode), unsafe_allow_html=True)
    with control_cols[1]:
        st.markdown(_mission_metrics_card(result), unsafe_allow_html=True)
    with control_cols[2]:
        st.markdown(_approval_review_card(decision_packet), unsafe_allow_html=True)

    promotion_cols = st.columns([1.05, 0.95])
    with promotion_cols[0]:
        st.markdown(_promotion_decision_card(decision_packet), unsafe_allow_html=True)
    with promotion_cols[1]:
        st.markdown(_rollout_decision_card(decision_packet), unsafe_allow_html=True)

    rollout_cols = st.columns([1, 1])
    with rollout_cols[0]:
        st.markdown(_repair_summary_card(decision_packet), unsafe_allow_html=True)
    with rollout_cols[1]:
        st.markdown(_routing_checkpoint_card(routing_checkpoint), unsafe_allow_html=True)

    evidence_cols = st.columns([1, 1, 1])
    with evidence_cols[0]:
        st.markdown(_live_scenario_evidence_card(decision_packet, routing_checkpoint), unsafe_allow_html=True)
    with evidence_cols[1]:
        st.markdown(_mission_metrics_card(result), unsafe_allow_html=True)
    with evidence_cols[2]:
        st.markdown(_operator_action_log_card(decision_packet), unsafe_allow_html=True)

    st.markdown(_progress_timeline(result["phases"]), unsafe_allow_html=True)

    st.subheader("Phase Cards")
    phase_cols = st.columns(len(result["phases"]))
    for index, (column, phase) in enumerate(zip(phase_cols, result["phases"], strict=False), start=1):
        with column:
            st.markdown(_phase_card(phase, index), unsafe_allow_html=True)

    left_col, right_col = st.columns([1, 1.15])
    with left_col:
        st.subheader("Mission Timeline")
        st.markdown(
            f"<div style='position:relative;background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.25rem;'>"
            f"{_timeline_markup(result['phases'], routing_checkpoint['phase'])}</div>",
            unsafe_allow_html=True,
        )

    with right_col:
        st.subheader("Band Transcript Panel")
        _render_transcript_panel(result["transcript"], demo_mode, transcript_key)

    st.subheader("Iteration Timeline")
    st.markdown(_iteration_timeline_card(decision_packet), unsafe_allow_html=True)

    st.subheader("Final Decision Packet")
    packet_cols = st.columns(2)
    with packet_cols[0]:
        st.markdown(
            f"""
            <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem 1.1rem;">
              <div style="font-size:0.82rem;color:#5c7088;font-weight:700;">APPROVAL STATUS</div>
              <div style="margin-top:0.35rem;">{_status_badge(decision_packet['approval_status'], _packet_tone(decision_packet['approval_status']))}</div>
              <div style="font-size:0.82rem;color:#5c7088;font-weight:700;margin-top:1rem;">OPERATOR DECISION</div>
              <div style="margin-top:0.35rem;">{_status_badge(decision_packet['operator_decision'].upper(), 'success' if decision_packet['operator_decision'] in ('approve', 'approved') else 'warning')}</div>
              <div style="font-size:0.82rem;color:#5c7088;font-weight:700;margin-top:1rem;">AUDIT HASH</div>
              <div style="margin-top:0.35rem;font-family:monospace;color:#10263f;word-break:break-all;">{decision_packet['audit_hash']}</div>
              <div style="font-size:0.82rem;color:#5c7088;font-weight:700;margin-top:1rem;">REPAIR OUTCOME</div>
              <div style="margin-top:0.35rem;">{_repair_outcome_badge(decision_packet)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with packet_cols[1]:
        st.code(json.dumps(decision_packet, indent=2), language="json")

    st.subheader("Git Diffs")
    with st.expander("Sabotage Diff", expanded=False):
        st.markdown(f"**Commit**: `{decision_packet['sabotage_commit']['hash']}`")
        st.code(decision_packet["sabotage_commit"]["diff"], language="diff")
    with st.expander("Patch Diff", expanded=False):
        st.markdown(f"**Commit**: `{decision_packet['patch_commit']['hash']}`")
        st.code(decision_packet["patch_commit"]["diff"], language="diff")

    st.subheader("Artifact Evidence")
    _render_artifact_tabs(result)


def _history_dashboard(records: list[dict[str, object]]) -> None:
    summary = summarize_history(records)
    cols = st.columns(5)
    cols[0].metric("Total Missions", summary["total_missions"])
    cols[1].metric("Approval Rate", f"{summary['approval_rate']:.1f}%")
    cols[2].metric("Avg Detect", f"{summary['average_time_to_detect']:.1f}s")
    cols[3].metric("Avg Patch", f"{summary['average_time_to_patch']:.1f}s")
    cols[4].metric("Avg Retries", f"{summary['average_retry_count']:.1f}")
    extra_cols = st.columns(4)
    extra_cols[0].metric("Avg Iterations", f"{summary['average_iterations']:.1f}")
    extra_cols[1].metric("First-Pass Rate", f"{summary['first_pass_recovery_rate']:.1f}%")
    extra_cols[2].metric("Recovered After Retry", f"{summary['recovered_after_retry_rate']:.1f}%")
    extra_cols[3].metric("Fallback Used", f"{summary['fallback_used_rate']:.1f}%")

    promotion_cols = st.columns(4)
    promotion_cols[0].metric("Promotion Ready", f"{summary['promotion_ready_rate']:.1f}%")
    promotion_cols[1].metric("Hold For Review", f"{summary['hold_for_review_rate']:.1f}%")
    promotion_cols[2].metric("Promotion Blocked", f"{summary['blocked_for_promotion_rate']:.1f}%")
    promotion_cols[3].metric("Avg Release Risk", f"{summary['average_release_risk_score']:.1f}")

    rollout_metrics = st.columns(4)
    rollout_metrics[0].metric("Canary Ready", f"{summary['canary_ready_rate']:.1f}%")
    rollout_metrics[1].metric("Staged Rollout", f"{summary['staged_rollout_rate']:.1f}%")
    rollout_metrics[2].metric("Hold Rollout", f"{summary['hold_rollout_rate']:.1f}%")
    rollout_metrics[3].metric(
        "Top Environment",
        next(iter(summary["environment_counts"].keys()), "n/a"),
    )

    trend_cols = st.columns(2)
    trend_cols[0].metric("Failed Max Iterations", f"{summary['failed_after_max_iterations_rate']:.1f}%")
    top_failure_shape = next(iter(summary["failure_shape_summary"].items()), None)
    trend_cols[1].metric("Top Failure Shape", top_failure_shape[0] if top_failure_shape else "n/a")

    if summary["routing_lanes"]:
        st.markdown("**Routing Lane Summary**")
        lane_cols = st.columns(max(1, min(len(summary["routing_lanes"]), 5)))
        for column, (lane, count) in zip(lane_cols, summary["routing_lanes"].items(), strict=False):
            with column:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:1rem;min-height:120px;">
                      <div style="color:#10263f;font-weight:900;">{lane.title()}</div>
                      <div style="margin-top:0.55rem;color:#334e68;font-size:1.4rem;font-weight:900;">{count}</div>
                      <div style="color:#5c7088;">{summary['routing_lane_rates'].get(lane, 0.0):.1f}% of missions</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    if summary["checkpoint_phases"]:
        st.markdown("**Checkpoint Phase Summary**")
        checkpoint_cols = st.columns(max(1, min(len(summary["checkpoint_phases"]), 2)))
        for column, (checkpoint, count) in zip(checkpoint_cols, summary["checkpoint_phases"].items(), strict=False):
            with column:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:1rem;min-height:120px;">
                      <div style="color:#10263f;font-weight:900;">{checkpoint.title()}</div>
                      <div style="margin-top:0.55rem;color:#334e68;font-size:1.4rem;font-weight:900;">{count}</div>
                      <div style="color:#5c7088;">{summary['checkpoint_phase_rates'].get(checkpoint, 0.0):.1f}% of missions</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    if summary["strategy_summary"]:
        st.markdown("**Winning Repair Strategies**")
        strategy_items = list(summary["strategy_summary"].items())[:3]
        strategy_cols = st.columns(max(1, min(len(strategy_items), 3)))
        for column, (strategy, stats) in zip(strategy_cols, strategy_items, strict=False):
            with column:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:1rem;min-height:180px;">
                      <div style="color:#10263f;font-weight:900;">{strategy}</div>
                      <div style="margin-top:0.55rem;color:#334e68;">Missions: {stats['missions']}</div>
                      <div style="color:#334e68;">First pass: {stats['first_pass']} ({stats['first_pass_rate']:.1f}%)</div>
                      <div style="color:#334e68;">Recovered: {stats['recovered']} ({stats['recovered_rate']:.1f}%)</div>
                      <div style="color:#334e68;">Failed: {stats['failed']} ({stats['failed_rate']:.1f}%)</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    if summary["failure_shape_summary"]:
        st.markdown("**Top Failure Shapes**")
        failure_shape_items = list(summary["failure_shape_summary"].items())[:3]
        failure_shape_cols = st.columns(max(1, min(len(failure_shape_items), 3)))
        for column, (failure_shape, stats) in zip(failure_shape_cols, failure_shape_items, strict=False):
            with column:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:1rem;min-height:180px;">
                      <div style="color:#10263f;font-weight:900;">{failure_shape}</div>
                      <div style="margin-top:0.55rem;color:#334e68;">Missions: {stats['missions']}</div>
                      <div style="color:#334e68;">First pass: {stats['first_pass']} ({stats['first_pass_rate']:.1f}%)</div>
                      <div style="color:#334e68;">Recovered: {stats['recovered']} ({stats['recovered_rate']:.1f}%)</div>
                      <div style="color:#334e68;">Failed: {stats['failed']} ({stats['failed_rate']:.1f}%)</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

    if summary["per_scenario"]:
        st.markdown("**Per-Scenario Summary**")
        scenario_cols = st.columns(max(1, min(len(summary["per_scenario"]), 3)))
        for column, (scenario, stats) in zip(scenario_cols, summary["per_scenario"].items(), strict=False):
            top_strategy = next(iter(stats["strategy_summary"].items()), None)
            with column:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:1rem;">
                      <div style="color:#10263f;font-weight:900;">{scenario}</div>
                      <div style="margin-top:0.5rem;color:#334e68;">Approved: {stats['approved']}</div>
                      <div style="color:#334e68;">Blocked: {stats['blocked']}</div>
                      <div style="color:#334e68;">First pass: {stats['first_pass']}</div>
                      <div style="color:#334e68;">Recovered: {stats['recovered']}</div>
                      <div style="color:#334e68;">Failed: {stats['failed']}</div>
                      <div style="margin-top:0.65rem;color:#10263f;font-weight:800;">Routing lanes</div>
                      <div style="color:#334e68;">Autonomous: {stats['routing_lanes']['autonomous path']} ({stats['routing_lane_rates']['autonomous path']:.1f}%)</div>
                      <div style="color:#334e68;">Retry recovery: {stats['routing_lanes']['recovered after retry']} ({stats['routing_lane_rates']['recovered after retry']:.1f}%)</div>
                      <div style="color:#334e68;">Approval escalation: {stats['routing_lanes']['approval escalation']} ({stats['routing_lane_rates']['approval escalation']:.1f}%)</div>
                      <div style="color:#334e68;">Operator rejection: {stats['routing_lanes']['operator rejection']} ({stats['routing_lane_rates']['operator rejection']:.1f}%)</div>
                      <div style="color:#334e68;">Risk gate block: {stats['routing_lanes']['risk gate block']} ({stats['routing_lane_rates']['risk gate block']:.1f}%)</div>
                      <div style="margin-top:0.65rem;color:#10263f;font-weight:800;">Checkpoint phases</div>
                      <div style="color:#334e68;">Risk gate: {stats['checkpoint_phases']['risk gate']} ({stats['checkpoint_phase_rates']['risk gate']:.1f}%)</div>
                      <div style="color:#334e68;">Approval gate: {stats['checkpoint_phases']['approval gate']} ({stats['checkpoint_phase_rates']['approval gate']:.1f}%)</div>
                      <div style="margin-top:0.65rem;color:#10263f;font-weight:800;">Top strategy</div>
                      <div style="color:#334e68;">{top_strategy[0] if top_strategy else 'none'}</div>
                      <div style="color:#334e68;">First pass: {top_strategy[1]['first_pass'] if top_strategy else 0} | Recovered: {top_strategy[1]['recovered'] if top_strategy else 0} | Failed: {top_strategy[1]['failed'] if top_strategy else 0}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


def _queue_group_cards(records: list[dict[str, object]], persistence: MissionPersistence) -> None:
    grouped: dict[str, list[dict[str, object]]] = {
        "pending_assignment": [],
        "assigned_for_review": [],
        "approved": [],
        "rejected": [],
        "blocked": [],
    }
    for record in records:
        grouped.setdefault(derive_queue_status(record), []).append(record)

    for status, items in grouped.items():
        st.markdown(f"### {status.replace('_', ' ').title()}")
        if not items:
            st.caption("No missions in this state.")
            continue
        for record in items[:6]:
            bundle = persistence.load_mission_bundle(record["mission_id"])
            routing_lane = derive_routing_lane(record)
            checkpoint_phase = derive_checkpoint_phase(record)
            checkpoint_summary = derive_checkpoint_summary(record)
            checkpoint_agent = derive_checkpoint_agent(record)
            card_cols = st.columns([1.35, 1.05, 1.2])
            with card_cols[0]:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:1rem;">
                      <div style="color:#10263f;font-weight:900;">{record['scenario']}</div>
                      <div style="margin-top:0.35rem;color:#334e68;"><strong>Mission:</strong> {record['mission_id']}</div>
                      <div style="color:#334e68;"><strong>Room ID:</strong> {record['room_id']}</div>
                      <div style="color:#334e68;"><strong>Started:</strong> {record['started_at']}</div>
                      <div style="color:#334e68;"><strong>Branch:</strong> {record['branch_name']}</div>
                      <div style="color:#334e68;"><strong>Routing:</strong> {routing_lane}</div>
                      <div style="color:#334e68;"><strong>Checkpoint:</strong> {checkpoint_phase}</div>
                      <div style="color:#334e68;"><strong>Checkpoint agent:</strong> {checkpoint_agent}</div>
                      <div style="color:#334e68;"><strong>Checkpoint summary:</strong> {checkpoint_summary}</div>
                      <div style="color:#334e68;"><strong>Failure shape:</strong> {derive_failure_shape(record)}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with card_cols[1]:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:1rem;">
                      <div>{_status_badge(status.upper(), 'warning' if status in {'pending_assignment', 'assigned_for_review'} else ('success' if status == 'approved' else 'danger' if status == 'rejected' else 'neutral'))}</div>
                      <div style="margin-top:0.5rem;color:#334e68;"><strong>Assigned operator:</strong> {record.get('assigned_operator') or 'unassigned'}</div>
                      <div style="color:#334e68;"><strong>Last action:</strong> {record.get('operator_action') or 'n/a'}</div>
                      <div style="color:#334e68;"><strong>Action at:</strong> {record.get('operator_action_at') or 'n/a'}</div>
                      <div style="margin-top:0.5rem;">{_status_badge(_repair_outcome_label(str(record.get('repair_outcome', 'unknown'))).upper(), 'success' if str(record.get('repair_outcome')) in ('first_pass_recovery', 'recovered_after_retry') else 'danger')}</div>
                      <div style="margin-top:0.5rem;color:#334e68;"><strong>Band:</strong> {band_mode_display(record)}</div>
                      <div style="color:#334e68;"><strong>Room closure:</strong> {record['room_closure_status']}</div>
                      <div style="color:#334e68;"><strong>Transport:</strong> {record['band_transport_status']}</div>
                      <div style="color:#334e68;"><strong>Transport outcome:</strong> {record.get('band_transport_outcome', 'unknown')}</div>
                      <div style="color:#334e68;"><strong>Approval:</strong> {record['approval_mode']}</div>
                      <div style="color:#334e68;"><strong>Policy:</strong> {record.get('policy_outcome', 'passthrough')}</div>
                      <div style="color:#334e68;"><strong>Promotion:</strong> {record.get('promotion_status', 'unknown')}</div>
                      <div style="color:#334e68;"><strong>Release risk:</strong> {record.get('release_risk_level', 'unknown')} ({record.get('release_risk_score', 'n/a')})</div>
                      <div style="color:#334e68;"><strong>Rollout:</strong> {record.get('rollout_status', 'unknown')}</div>
                      <div style="color:#334e68;"><strong>Environment:</strong> {record.get('target_environment', 'unknown')}</div>
                      <div style="color:#334e68;"><strong>Rollout profile:</strong> {record.get('rollout_profile', 'unknown')}</div>
                      <div style="color:#334e68;"><strong>Repair:</strong> {record.get('repair_outcome', 'unknown')}</div>
                      <div style="color:#334e68;"><strong>Successful iteration:</strong> {record.get('successful_iteration') or 'n/a'}</div>
                      <div style="color:#334e68;"><strong>Winning strategy:</strong> {derive_last_patch_strategy(record)}</div>
                      <div style="color:#334e68;"><strong>Fallback used:</strong> {'Yes' if derive_fallback_used(record) else 'No'}</div>
                      <div style="color:#334e68;"><strong>Route label:</strong> {routing_lane}</div>
                      <div style="color:#334e68;"><strong>Decisive gate:</strong> {checkpoint_phase}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            with card_cols[2]:
                if st.button("Open Mission Detail", key=f"open-{record['mission_id']}", use_container_width=True):
                    st.session_state.history_selected_id = record["mission_id"]
                if st.button("Replay Mission", key=f"replay-{record['mission_id']}", use_container_width=True):
                    persistence.log_replay_action(
                        record["mission_id"],
                        acting_operator=operator_name,
                        reason="Operator replayed mission from Mission Queue.",
                    )
                    st.session_state.history_selected_id = record["mission_id"]
                    st.session_state.history_replay_toggle = True
                related = find_related_mission(
                    records,
                    mission_id=record["mission_id"],
                    scenario=record["scenario"],
                    allowed_queue_statuses={"approved", "blocked", "rejected"},
                )
                if related:
                    st.caption(
                        f"Same-scenario compare target: `{related['mission_id']}` | {derive_routing_lane(related)} | {derive_checkpoint_phase(related)} | {derive_checkpoint_agent(related)}"
                    )
                if st.button("Compare Same Scenario", key=f"compare-{record['mission_id']}", use_container_width=True):
                    st.session_state.compare_left = record["mission_id"]
                    st.session_state.compare_right = related["mission_id"] if related else record["mission_id"]
                if status == "pending_assignment":
                    if st.button("Assign To Me", key=f"assign-{record['mission_id']}", use_container_width=True):
                        updated = persistence.assign_manual_review(
                            record["mission_id"],
                            assigned_operator=operator_name,
                            acting_operator=operator_name,
                            reason="Operator claimed mission from Mission Queue.",
                        )
                        st.session_state.history_selected_id = updated["mission_id"]
                if status in {"pending_assignment", "assigned_for_review"}:
                    if st.button("Approve Mission", key=f"approve-{record['mission_id']}", use_container_width=True):
                        updated = persistence.update_manual_review(
                            record["mission_id"],
                            operator_decision="approve",
                            operator_notes=f"{operator_name} approved pending mission from Mission Queue.",
                            approved_by=operator_name,
                        )
                        st.session_state.history_selected_id = updated["mission_id"]
                    if st.button("Reject Mission", key=f"reject-{record['mission_id']}", use_container_width=True):
                        updated = persistence.update_manual_review(
                            record["mission_id"],
                            operator_decision="reject",
                            operator_notes=f"{operator_name} rejected pending mission from Mission Queue.",
                            approved_by=operator_name,
                        )
                        st.session_state.history_selected_id = updated["mission_id"]


def _queue_summary_dashboard(records: list[dict[str, object]]) -> None:
    summary = summarize_queue(records)
    cols = st.columns(5)
    cols[0].metric("Visible Missions", summary["total"])
    cols[1].metric("Pending Assignment", summary["queue_status_counts"]["pending_assignment"])
    cols[2].metric("Assigned Review", summary["queue_status_counts"]["assigned_for_review"])
    cols[3].metric("Approved", summary["queue_status_counts"]["approved"])
    cols[4].metric("Rejected", summary["queue_status_counts"]["rejected"])
    st.metric("Blocked", summary["queue_status_counts"]["blocked"])

    st.markdown("**Queue Routing Mix**")
    lane_cols = st.columns(5)
    lane_order = [
        "autonomous path",
        "recovered after retry",
        "approval escalation",
        "operator rejection",
        "risk gate block",
    ]
    for column, lane in zip(lane_cols, lane_order, strict=False):
        with column:
            st.markdown(
                f"""
                <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:0.9rem;min-height:108px;">
                  <div style="color:#10263f;font-weight:900;">{lane.title()}</div>
                  <div style="margin-top:0.5rem;color:#334e68;font-size:1.35rem;font-weight:900;">{summary['routing_lane_counts'][lane]}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("**Queue Checkpoint Mix**")
    checkpoint_cols = st.columns(2)
    checkpoint_order = ["risk gate", "approval gate"]
    for column, checkpoint in zip(checkpoint_cols, checkpoint_order, strict=False):
        with column:
            st.markdown(
                f"""
                <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:0.9rem;min-height:108px;">
                  <div style="color:#10263f;font-weight:900;">{checkpoint.title()}</div>
                  <div style="margin-top:0.5rem;color:#334e68;font-size:1.35rem;font-weight:900;">{summary['checkpoint_phase_counts'][checkpoint]}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("**Queue Checkpoint Agents**")
    checkpoint_agent_cols = st.columns(2)
    checkpoint_agent_order = ["RiskGateAgent", "ApprovalGateAgent"]
    for column, checkpoint_agent in zip(checkpoint_agent_cols, checkpoint_agent_order, strict=False):
        with column:
            st.markdown(
                f"""
                <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:0.9rem;min-height:108px;">
                  <div style="color:#10263f;font-weight:900;">{checkpoint_agent}</div>
                  <div style="margin-top:0.5rem;color:#334e68;font-size:1.35rem;font-weight:900;">{summary['checkpoint_agent_counts'][checkpoint_agent]}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("**Queue Repair Outcomes**")
    repair_outcome_cols = st.columns(3)
    repair_outcome_order = [
        ("first_pass_recovery", "First Pass Recovery"),
        ("recovered_after_retry", "Recovered After Retry"),
        ("failed_after_max_iterations", "Failed Max Iterations"),
    ]
    for column, (repair_outcome, label) in zip(repair_outcome_cols, repair_outcome_order, strict=False):
        with column:
            st.markdown(
                f"""
                <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:0.9rem;min-height:108px;">
                  <div style="color:#10263f;font-weight:900;">{label}</div>
                  <div style="margin-top:0.5rem;color:#334e68;font-size:1.35rem;font-weight:900;">{summary['repair_outcome_counts'][repair_outcome]}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    if summary["per_scenario"]:
        st.markdown("**Queue Scenario Breakdown**")
        scenario_cols = st.columns(max(1, min(len(summary["per_scenario"]), 3)))
        for column, (scenario, stats) in zip(scenario_cols, summary["per_scenario"].items(), strict=False):
            with column:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:18px;padding:1rem;">
                      <div style="color:#10263f;font-weight:900;">{scenario}</div>
                      <div style="margin-top:0.45rem;color:#334e68;">Visible missions: {stats['total']}</div>
                      <div style="color:#334e68;">Pending assignment: {stats['queue_status_counts']['pending_assignment']}</div>
                      <div style="color:#334e68;">Assigned review: {stats['queue_status_counts']['assigned_for_review']}</div>
                      <div style="color:#334e68;">Approved: {stats['queue_status_counts']['approved']}</div>
                      <div style="color:#334e68;">Rejected: {stats['queue_status_counts']['rejected']}</div>
                      <div style="color:#334e68;">Blocked: {stats['queue_status_counts']['blocked']}</div>
                      <div style="margin-top:0.65rem;color:#10263f;font-weight:800;">Routing lanes</div>
                      <div style="color:#334e68;">Autonomous: {stats['routing_lane_counts']['autonomous path']}</div>
                      <div style="color:#334e68;">Retry recovery: {stats['routing_lane_counts']['recovered after retry']}</div>
                      <div style="color:#334e68;">Approval escalation: {stats['routing_lane_counts']['approval escalation']}</div>
                      <div style="color:#334e68;">Operator rejection: {stats['routing_lane_counts']['operator rejection']}</div>
                      <div style="color:#334e68;">Risk gate block: {stats['routing_lane_counts']['risk gate block']}</div>
                      <div style="margin-top:0.65rem;color:#10263f;font-weight:800;">Checkpoint phases</div>
                      <div style="color:#334e68;">Risk gate: {stats['checkpoint_phase_counts']['risk gate']}</div>
                      <div style="color:#334e68;">Approval gate: {stats['checkpoint_phase_counts']['approval gate']}</div>
                      <div style="margin-top:0.65rem;color:#10263f;font-weight:800;">Checkpoint agents</div>
                      <div style="color:#334e68;">RiskGateAgent: {stats['checkpoint_agent_counts']['RiskGateAgent']}</div>
                      <div style="color:#334e68;">ApprovalGateAgent: {stats['checkpoint_agent_counts']['ApprovalGateAgent']}</div>
                      <div style="margin-top:0.65rem;color:#10263f;font-weight:800;">Repair outcomes</div>
                      <div style="color:#334e68;">First pass: {stats['repair_outcome_counts']['first_pass_recovery']}</div>
                      <div style="color:#334e68;">Recovered after retry: {stats['repair_outcome_counts']['recovered_after_retry']}</div>
                      <div style="color:#334e68;">Failed max iterations: {stats['repair_outcome_counts']['failed_after_max_iterations']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


def _history_table(records: list[dict[str, object]]) -> list[dict[str, object]]:
    rows = [
        {
            "mission_id": record["mission_id"],
            "scenario": record["scenario"],
            "started_at": record["started_at"],
            "queue_status": derive_queue_status(record),
            "routing_lane": derive_routing_lane(record),
            "checkpoint_phase": derive_checkpoint_phase(record),
            "checkpoint_agent": derive_checkpoint_agent(record),
            "checkpoint_summary": derive_checkpoint_summary(record),
            "final_status": record["final_status"],
            "risk_gate_status": record["risk_gate_status"],
            "approval_state": record["approval_state"],
            "approval_mode": record["approval_mode"],
            "assigned_operator": record.get("assigned_operator"),
            "room_id": record["room_id"],
            "operator_action": record.get("operator_action"),
            "policy_profile": record.get("policy_profile"),
            "policy_outcome": record.get("policy_outcome"),
            "operator_decision": record["operator_decision"],
            "promotion_status": record.get("promotion_status"),
            "release_risk_level": record.get("release_risk_level"),
            "release_risk_score": record.get("release_risk_score"),
            "rollout_status": record.get("rollout_status"),
            "target_environment": record.get("target_environment"),
            "rollout_profile": record.get("rollout_profile"),
            "band_mode": band_mode_display(record),
            "band_transport_mode": record.get("band_transport_mode"),
            "band_transport_outcome": record.get("band_transport_outcome"),
            "room_closure_status": record["room_closure_status"],
            "retry_count": record["retry_count"],
            "total_iterations": record.get("total_iterations"),
            "successful_iteration": record.get("successful_iteration"),
            "repair_outcome": record.get("repair_outcome"),
            "last_patch_strategy": derive_last_patch_strategy(record),
            "attempted_strategies": derive_attempted_strategy_summary(record),
            "time_to_detect": record["time_to_detect"],
            "time_to_patch": record["time_to_patch"],
        }
        for record in records
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)
    return rows


st.set_page_config(page_title="Aegis Swarm", page_icon="🛡️", layout="wide")
st.markdown(
    """
    <style>
    .stApp {
      background:
        radial-gradient(circle at top left, rgba(15,118,110,0.10), transparent 26%),
        radial-gradient(circle at top right, rgba(245,158,11,0.12), transparent 28%),
        linear-gradient(180deg, #f8fbfd 0%, #eef4f8 100%);
    }
    div[data-testid="stDownloadButton"] button, div[data-testid="stButton"] button {
      border-radius: 14px;
      font-weight: 700;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("Aegis Swarm: Autonomous Resilience & Patching Engine")
st.caption("Band-powered, local-first resilience console for sabotage, diagnosis, repair, approval, promotion, rollout simulation, and replay.")
st.markdown(f"**Band Mode**  \n{current_band_mode_label()}")
st.markdown(
    """
    <div style="background:linear-gradient(135deg,#10263f 0%,#163e63 100%);padding:1rem 1.1rem;border-radius:20px;
    box-shadow:0 16px 36px rgba(16,38,63,0.16);margin:0.35rem 0 1rem 0;">
      <div style="color:#9ec5e6;font-size:0.8rem;font-weight:800;letter-spacing:0.05em;">BAND COORDINATION LAYER</div>
      <div style="color:#ffffff;font-size:1.18rem;font-weight:900;margin-top:0.3rem;">Rooms, agent mentions, task-state handoffs, operator review, and mission closure all use the same Band contract.</div>
      <div style="color:#d7e6f4;line-height:1.55;margin-top:0.5rem;">The default demo path is tuned for the hackathon: payment idempotency regression, Demo Mode on, local Band simulation, and a replay-safe mission history fallback.</div>
    </div>
    """,
    unsafe_allow_html=True,
)

persistence = MissionPersistence(APP_ROOT)
demo_profile = judge_demo_profile()
if "policy_config" not in st.session_state:
    st.session_state.policy_config = load_policy_config(APP_ROOT)
policy_config = _render_policy_editor(APP_ROOT, st.session_state.policy_config)
available_scenarios = AegisSwarmWorkflow.available_scenarios()
scenario_lookup = {scenario["name"]: scenario for scenario in available_scenarios}
demo_mode = st.sidebar.toggle("Demo Mode", value=True, help="Animate the mission transcript step-by-step for live demos.")
approval_mode = st.sidebar.selectbox(
    "Approval Mode",
    options=["auto-approve-safe", "manual-review-required"],
    index=["auto-approve-safe", "manual-review-required"].index(demo_profile["approval_mode"]),
    help="Choose autonomous approval or deterministic manual operator review.",
)
policy_profile = st.sidebar.selectbox(
    "Policy Profile",
    options=AegisSwarmWorkflow.available_policy_profiles(),
    index=AegisSwarmWorkflow.available_policy_profiles().index(demo_profile["policy_profile"]),
    help="Deterministic approval escalation policy layered on top of risk review and operator mode.",
)
rollout_profile = st.sidebar.selectbox(
    "Rollout Profile",
    options=AegisSwarmWorkflow.available_rollout_profiles(),
    index=AegisSwarmWorkflow.available_rollout_profiles().index(demo_profile["rollout_profile"]),
    help="Deterministic rollout simulation profile layered after promotion readiness.",
)
operator_name = st.sidebar.text_input(
    "Operator Name",
    value=demo_profile["operator_name"],
    help="Local named operator used for assignment, review, and action audit fields.",
).strip() or "Aegis Operator"

if "mission_result" not in st.session_state:
    st.session_state.mission_result = None
if "history_selected_id" not in st.session_state:
    st.session_state.history_selected_id = None
if "history_replay_toggle" not in st.session_state:
    st.session_state.history_replay_toggle = False
if "history_replay_logged_for" not in st.session_state:
    st.session_state.history_replay_logged_for = None

demo_readiness = asdict(collect_demo_readiness(APP_ROOT))
hero_record = None
fallback_record = None

live_tab, queue_tab, history_tab = st.tabs(["Mission Console", "Mission Queue", "Mission History"])

with live_tab:
    records = persistence.load_records()
    hero_record = find_hero_mission(records)
    fallback_record = find_fallback_replay_mission(records)
    readiness_cols = st.columns([1.45, 0.95])
    with readiness_cols[0]:
        _render_demo_readiness_strip(demo_readiness)
    with readiness_cols[1]:
        st.markdown("### Judge Mode")
        st.markdown(
            f"""
            <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:22px;padding:1rem;min-height:250px;">
              <div style="color:#10263f;font-weight:900;">Canonical Demo Profile</div>
              <div style="margin-top:0.55rem;color:#334e68;"><strong>Scenario:</strong> {demo_readiness['judge_profile']['scenario']}</div>
              <div style="color:#334e68;"><strong>Approval:</strong> {demo_readiness['judge_profile']['approval_mode']}</div>
              <div style="color:#334e68;"><strong>Policy:</strong> {demo_readiness['judge_profile']['policy_profile']}</div>
              <div style="color:#334e68;"><strong>Rollout:</strong> {demo_readiness['judge_profile']['rollout_profile']}</div>
              <div style="color:#334e68;"><strong>Operator:</strong> {demo_readiness['judge_profile']['operator_name']}</div>
              <div style="margin-top:0.75rem;color:#334e68;"><strong>Band config:</strong> {'valid' if demo_readiness['band_config_valid'] else 'check env'}</div>
              <div style="color:#334e68;"><strong>Sample repo:</strong> {'ready' if demo_readiness['sample_repo_ready'] else 'missing baseline'}</div>
              <div style="color:#334e68;"><strong>Outputs:</strong> {'writable' if demo_readiness['outputs_writable'] else 'not writable'}</div>
              <div style="color:#334e68;"><strong>History:</strong> {'ready' if demo_readiness['history_ready'] else 'seed recommended'}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        action_cols = st.columns(2)
        with action_cols[0]:
            if st.button("Load Demo Dataset", use_container_width=True):
                seeded = seed_demo_dataset(APP_ROOT, operator_name=operator_name)
                st.session_state.mission_result = persistence.load_mission_bundle(seeded["hero_mission_id"])
                st.session_state.history_selected_id = seeded["hero_mission_id"]
                st.session_state.history_replay_toggle = False
                st.session_state.history_replay_logged_for = None
                st.success(f"Seeded demo dataset. Hero mission: {seeded['hero_mission_id']}")
                st.rerun()
        with action_cols[1]:
            if st.button("Open Hero Mission", use_container_width=True, disabled=hero_record is None):
                _open_history_bundle_in_console(persistence, str(hero_record["mission_id"]), replay=False)
                st.rerun()
        if st.button("Replay Approved Mission", use_container_width=True, disabled=fallback_record is None):
            _open_history_bundle_in_console(persistence, str(fallback_record["mission_id"]), replay=True)
            st.rerun()
        if demo_readiness["missing_screenshot_slots"]:
            st.caption(f"Missing screenshot slots: {', '.join(demo_readiness['missing_screenshot_slots'])}")

    selected_scenario_name = st.selectbox(
        "Sabotage Scenario",
        options=[scenario["name"] for scenario in available_scenarios],
        index=[scenario["name"] for scenario in available_scenarios].index(demo_profile["scenario"]),
        help="Choose which controlled regression the swarm should inject and repair.",
    )
    selected_scenario = scenario_lookup[selected_scenario_name]

    preview_cols = st.columns([1.2, 0.9])
    with preview_cols[0]:
        st.subheader("Scenario Preview")
        st.markdown(_scenario_card(selected_scenario, st.session_state.policy_config), unsafe_allow_html=True)
    with preview_cols[1]:
        st.subheader("Policy Preview")
        st.markdown(_policy_dashboard_card(policy_profile, selected_scenario, st.session_state.policy_config), unsafe_allow_html=True)

    if st.button("Start Swarm Mission", type="primary", use_container_width=True):
        initial_operator_decision, initial_operator_notes, initial_approved_by = _default_operator_decision(
            approval_mode=approval_mode,
            policy_profile=policy_profile,
            scenario=selected_scenario,
            config=st.session_state.policy_config,
        )
        workflow = AegisSwarmWorkflow(
            APP_ROOT,
            approval_mode=approval_mode,
            policy_profile=policy_profile,
            rollout_profile=rollout_profile,
            policy_config=st.session_state.policy_config,
            operator_decision=initial_operator_decision,
            operator_notes=initial_operator_notes,
            approved_by=initial_approved_by,
            operator_display_name=operator_name,
        )
        st.session_state.mission_result = workflow.run(selected_scenario_name)

    result = st.session_state.mission_result
    if result:
        _render_mission_console(result, demo_mode=demo_mode, transcript_key="live")
    else:
        st.info(
            "Start the hero mission to show Band room creation, agent handoffs, approval evidence, promotion posture, rollout simulation, and the persistent artifact trail."
        )

with queue_tab:
    records = persistence.load_records()
    st.subheader("Mission Queue")
    if not records:
        st.info("Mission queue items appear here after the first mission is persisted.")
    else:
        queue_filter_cols = st.columns(6)
        queue_scenario_filter = queue_filter_cols[0].selectbox(
            "Queue Scenario Filter",
            ["All", *sorted({str(record["scenario"]) for record in records})],
        )
        queue_status_filter = queue_filter_cols[1].selectbox(
            "Queue Status Filter",
            ["All", *sorted({derive_queue_status(record) for record in records})],
        )
        queue_routing_filter = queue_filter_cols[2].selectbox(
            "Queue Routing Filter",
            ["All", *sorted({derive_routing_lane(record) for record in records})],
        )
        queue_checkpoint_filter = queue_filter_cols[3].selectbox(
            "Queue Checkpoint Filter",
            ["All", *sorted({derive_checkpoint_phase(record) for record in records})],
        )
        queue_repair_filter = queue_filter_cols[4].selectbox(
            "Queue Repair Filter",
            ["All", *sorted({str(record.get("repair_outcome", "unknown")) for record in records})],
        )
        queue_strategy_filter = queue_filter_cols[5].selectbox(
            "Queue Strategy Filter",
            ["All", *sorted({derive_last_patch_strategy(record) for record in records})],
        )
        filtered_queue_records = filter_history_records(
            records,
            scenario=queue_scenario_filter,
            queue_status=queue_status_filter,
            routing_lane=queue_routing_filter,
            checkpoint_phase=queue_checkpoint_filter,
            repair_outcome=queue_repair_filter,
            winning_strategy=queue_strategy_filter,
        )
        st.caption(f"Showing {len(filtered_queue_records)} of {len(records)} missions in queue view.")
        _queue_summary_dashboard(filtered_queue_records)
        _queue_group_cards(filtered_queue_records, persistence)

with history_tab:
    records = persistence.load_records()
    if not records:
        st.info("Mission history will appear here after the first swarm mission completes.")
    else:
        st.subheader("History Dashboard")
        _history_dashboard(records)

        filter_cols = st.columns(16)
        scenario_filter = filter_cols[0].selectbox(
            "Scenario Filter",
            ["All", *sorted({str(record['scenario']) for record in records})],
        )
        status_filter = filter_cols[1].selectbox(
            "Status Filter",
            ["All", *sorted({str(record['final_status']) for record in records})],
        )
        band_filter = filter_cols[2].selectbox(
            "Band Mode Filter",
            ["All", *sorted({str(record['band_mode']) for record in records})],
        )
        risk_filter = filter_cols[3].selectbox(
            "Risk Filter",
            ["All", *sorted({str(record['risk_gate_status']) for record in records})],
        )
        approval_mode_filter = filter_cols[4].selectbox(
            "Approval Mode Filter",
            ["All", *sorted({str(record['approval_mode']) for record in records})],
        )
        policy_outcome_filter = filter_cols[5].selectbox(
            "Policy Filter",
            ["All", *sorted({str(record.get('policy_outcome', 'passthrough')) for record in records})],
        )
        operator_decision_filter = filter_cols[6].selectbox(
            "Operator Decision Filter",
            ["All", *sorted({str(record['operator_decision']) for record in records})],
        )
        operator_action_filter = filter_cols[7].selectbox(
            "Operator Action Filter",
            ["All", *sorted({str(record.get('operator_action', '')) for record in records if str(record.get('operator_action', ''))})],
        )
        assigned_operator_filter = filter_cols[8].selectbox(
            "Assigned Operator Filter",
            ["All", *sorted({str(record.get('assigned_operator', '')) for record in records if str(record.get('assigned_operator', ''))})],
        )
        band_transport_mode_filter = filter_cols[9].selectbox(
            "Transport Mode Filter",
            ["All", *sorted({str(record.get('band_transport_mode', '')) for record in records if str(record.get('band_transport_mode', ''))})],
        )
        band_transport_outcome_filter = filter_cols[10].selectbox(
            "Transport Outcome Filter",
            ["All", *sorted({str(record.get('band_transport_outcome', '')) for record in records if str(record.get('band_transport_outcome', ''))})],
        )
        queue_filter = filter_cols[11].selectbox(
            "Queue Status Filter",
            ["All", *sorted({derive_queue_status(record) for record in records})],
        )
        routing_filter = filter_cols[12].selectbox(
            "Routing Filter",
            ["All", *sorted({derive_routing_lane(record) for record in records})],
        )
        checkpoint_filter = filter_cols[13].selectbox(
            "Checkpoint Filter",
            ["All", *sorted({derive_checkpoint_phase(record) for record in records})],
        )
        repair_filter = filter_cols[14].selectbox(
            "Repair Outcome Filter",
            ["All", *sorted({str(record.get('repair_outcome', 'unknown')) for record in records})],
        )
        strategy_filter = filter_cols[15].selectbox(
            "Winning Strategy Filter",
            ["All", *sorted({derive_last_patch_strategy(record) for record in records})],
        )

        filtered_records = filter_history_records(
            records,
            scenario=scenario_filter,
            final_status=status_filter,
            band_mode=band_filter,
            risk_gate_status=risk_filter,
            approval_mode=approval_mode_filter,
            policy_outcome=policy_outcome_filter,
            operator_decision=operator_decision_filter,
            operator_action=operator_action_filter,
            assigned_operator=assigned_operator_filter,
            band_transport_mode=band_transport_mode_filter,
            band_transport_outcome=band_transport_outcome_filter,
            queue_status=queue_filter,
            routing_lane=routing_filter,
            checkpoint_phase=checkpoint_filter,
            repair_outcome=repair_filter,
            winning_strategy=strategy_filter,
        )
        st.subheader("Last 10 Missions")
        _history_table(filtered_records[:10])

        if filtered_records:
            mission_options = [record["mission_id"] for record in filtered_records]
            selected_default = st.session_state.history_selected_id if st.session_state.history_selected_id in mission_options else mission_options[0]
            selected_history_id = st.selectbox(
                "Mission Detail",
                options=mission_options,
                index=mission_options.index(selected_default),
                help="Load a stored mission from history without rerunning sabotage or tests.",
            )
            st.session_state.history_selected_id = selected_history_id
            history_bundle = persistence.load_mission_bundle(selected_history_id)
            mission_posture = summarize_mission_posture(
                history_bundle["record"],
                history_bundle["decision_packet"],
                history_bundle["timeline_events"],
            )
            replay_mode = st.toggle(
                "Replay Selected Mission",
                value=st.session_state.history_replay_toggle,
                help="Replay the saved transcript and timeline using the demo animation pattern.",
                key="history_replay_toggle",
            )
            if replay_mode and not st.session_state.get("history_replay_logged_for") == selected_history_id:
                persistence.log_replay_action(
                    selected_history_id,
                    acting_operator=operator_name,
                    reason="Operator replayed mission from Mission History.",
                )
                st.session_state.history_replay_logged_for = selected_history_id
                history_bundle = persistence.load_mission_bundle(selected_history_id)
                mission_posture = summarize_mission_posture(
                    history_bundle["record"],
                    history_bundle["decision_packet"],
                    history_bundle["timeline_events"],
                )
            elif not replay_mode and st.session_state.get("history_replay_logged_for") == selected_history_id:
                st.session_state.history_replay_logged_for = None
            st.subheader("Stored Mission Detail")
            triage_cols = st.columns(3)
            with triage_cols[0]:
                st.markdown(
                    f"**Queue Status**  \n{mission_posture['queue_status']}\n\n**Risk State**  \n{history_bundle['decision_packet']['risk_gate_status']}\n\n**Routing Lane**  \n{mission_posture['routing_lane']}\n\n**Promotion**  \n{mission_posture['promotion_status']}"
                    f"\n\n**Rollout**  \n{mission_posture['rollout_status']}"
                )
            with triage_cols[1]:
                st.markdown(
                    f"**Band Mode**  \n{band_mode_display(history_bundle['record'])}\n\n**Room ID**  \n{history_bundle['record']['room_id']}\n\n**Room Closure**  \n{history_bundle['record']['room_closure_status']}\n\n**Checkpoint Phase**  \n{mission_posture['checkpoint_phase']}\n\n**Release Risk**  \n{mission_posture['release_risk_level']}\n\n**Environment**  \n{mission_posture['target_environment']}"
                )
            with triage_cols[2]:
                st.markdown(
                    f"**Approval State**  \n{mission_posture['approval_state']}\n\n**Ready For Review**  \n{history_bundle['decision_packet']['ready_for_operator_review']}\n\n**Assigned Operator**  \n{history_bundle['decision_packet'].get('assigned_operator') or 'unassigned'}\n\n**Repair Outcome**  \n{mission_posture['repair_outcome']}\n\n**Policy Outcome**  \n{mission_posture['policy_outcome']}\n\n**Rollout Profile**  \n{mission_posture['rollout_profile']}"
                )
            st.markdown(_mission_posture_card(mission_posture), unsafe_allow_html=True)
            st.markdown(_promotion_decision_card(history_bundle["decision_packet"]), unsafe_allow_html=True)
            st.markdown(_rollout_decision_card(history_bundle["decision_packet"]), unsafe_allow_html=True)
            st.markdown(_repair_summary_card(history_bundle["decision_packet"]), unsafe_allow_html=True)
            routing_checkpoint = derive_routing_checkpoint(
                history_bundle["record"],
                history_bundle["decision_packet"],
                history_bundle["timeline_events"],
            )
            st.markdown(
                f"""
                <div style="background:linear-gradient(135deg,#fffdf5 0%,#fff7d6 100%);border:1px solid #f0df9a;
                border-radius:18px;padding:0.95rem 1rem;margin-bottom:1rem;">
                  <div style="color:#8a5a00;font-size:0.8rem;font-weight:800;letter-spacing:0.04em;">ROUTING CHECKPOINT</div>
                  <div style="display:flex;justify-content:space-between;gap:1rem;align-items:center;margin-top:0.35rem;">
                    <div style="color:#10263f;font-size:1.05rem;font-weight:900;">{routing_checkpoint['summary']}</div>
                    <div>{_status_badge(routing_checkpoint['phase'].upper(), 'warning')}</div>
                  </div>
                  <div style="color:#6b4f00;margin-top:0.45rem;line-height:1.5;">{routing_checkpoint['detail']}</div>
                  <div style="color:#7c6b2d;margin-top:0.5rem;font-size:0.85rem;">
                    <strong>Agent:</strong> {routing_checkpoint['agent']} &nbsp;&nbsp;
                    <strong>Timestamp:</strong> {routing_checkpoint['timestamp'] or 'not captured'}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.subheader("Why This Mission Routed This Way")
            mission_explanations = explain_single_mission(history_bundle["record"], history_bundle["decision_packet"])
            for item in mission_explanations:
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:16px;padding:0.85rem 0.95rem;margin-bottom:0.65rem;">
                      <div style="color:#5c7088;font-size:0.8rem;font-weight:700;">{item['category'].upper()}</div>
                      <div style="color:#10263f;font-weight:900;margin-top:0.25rem;">{item['summary']}</div>
                      <div style="color:#334e68;margin-top:0.35rem;line-height:1.5;">{item['detail']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            if derive_queue_status(history_bundle["record"]) in {"pending_assignment", "assigned_for_review"}:
                action_cols = st.columns(3)
                with action_cols[0]:
                    if derive_queue_status(history_bundle["record"]) == "pending_assignment" and st.button("Assign To Me", key=f"history-assign-{selected_history_id}", use_container_width=True):
                        persistence.assign_manual_review(
                            selected_history_id,
                            assigned_operator=operator_name,
                            acting_operator=operator_name,
                            reason="Operator claimed mission from Mission Detail.",
                        )
                        st.rerun()
                with action_cols[1]:
                    if st.button("Approve Pending Mission", key=f"history-approve-{selected_history_id}", use_container_width=True):
                        persistence.update_manual_review(
                            selected_history_id,
                            operator_decision="approve",
                            operator_notes=f"{operator_name} approved pending mission from Mission Detail.",
                            approved_by=operator_name,
                        )
                        st.rerun()
                with action_cols[2]:
                    if st.button("Reject Pending Mission", key=f"history-reject-{selected_history_id}", use_container_width=True):
                        persistence.update_manual_review(
                            selected_history_id,
                            operator_decision="reject",
                            operator_notes=f"{operator_name} rejected pending mission from Mission Detail.",
                            approved_by=operator_name,
                        )
                        st.rerun()
            _render_mission_console(history_bundle, demo_mode=replay_mode, transcript_key="history")

            st.subheader("Scenario-Relative Comparison")
            comparison_rows = summarize_related_missions(
                records,
                mission_id=selected_history_id,
                scenario=history_bundle["record"]["scenario"],
            )
            st.dataframe(comparison_rows, use_container_width=True, hide_index=True)

        if len(records) >= 2:
            st.subheader("Compare Missions")
            compare_cols = st.columns(2)
            left_id = compare_cols[0].selectbox(
                "Left Mission",
                options=[record["mission_id"] for record in records],
                key="compare_left",
            )
            right_id = compare_cols[1].selectbox(
                "Right Mission",
                options=[record["mission_id"] for record in records],
                index=1 if len(records) > 1 else 0,
                key="compare_right",
            )
            left_record = next(record for record in records if record["mission_id"] == left_id)
            right_record = next(record for record in records if record["mission_id"] == right_id)
            comparison = compare_history_records(left_record, right_record)
            compare_rows = [
                {"field": field, left_id: left_value, right_id: right_value}
                for field, (left_value, right_value) in comparison.items()
            ]
            st.dataframe(compare_rows, use_container_width=True, hide_index=True)

            left_bundle = persistence.load_mission_bundle(left_id)
            right_bundle = persistence.load_mission_bundle(right_id)
            left_posture = summarize_mission_posture(
                left_record,
                left_bundle["decision_packet"],
                left_bundle["timeline_events"],
            )
            right_posture = summarize_mission_posture(
                right_record,
                right_bundle["decision_packet"],
                right_bundle["timeline_events"],
            )
            extra_compare = [
                {
                    "field": "Failing tests before",
                    left_id: ", ".join(left_bundle["decision_packet"]["tests_before"]["failing_tests"]) or "none",
                    right_id: ", ".join(right_bundle["decision_packet"]["tests_before"]["failing_tests"]) or "none",
                },
                {
                    "field": "Changed files",
                    left_id: ", ".join(left_bundle["decision_packet"]["changed_files"]) or "none",
                    right_id: ", ".join(right_bundle["decision_packet"]["changed_files"]) or "none",
                },
                {
                    "field": "Patch strategy used",
                    left_id: ", ".join(left_bundle["repair_report"]["all_attempted_strategies"]) or "none",
                    right_id: ", ".join(right_bundle["repair_report"]["all_attempted_strategies"]) or "none",
                },
            ]
            st.dataframe(extra_compare, use_container_width=True, hide_index=True)

            st.subheader("Why These Missions Differed")
            for item in explain_mission_differences(left_record, right_record):
                st.markdown(
                    f"""
                    <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:16px;padding:0.85rem 0.95rem;margin-bottom:0.65rem;">
                      <div style="color:#5c7088;font-size:0.8rem;font-weight:700;">{item['category'].upper()}</div>
                      <div style="color:#10263f;font-weight:900;margin-top:0.25rem;">{item['summary']}</div>
                      <div style="color:#334e68;margin-top:0.35rem;line-height:1.5;">{item['detail']}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            st.subheader("Mission Posture Compare")
            posture_compare = [
                {"field": row["field"], left_id: row["left"], right_id: row["right"]}
                for row in compare_mission_postures(
                    left_record,
                    left_bundle["decision_packet"],
                    left_bundle["timeline_events"],
                    right_record,
                    right_bundle["decision_packet"],
                    right_bundle["timeline_events"],
                )
            ]
            st.dataframe(posture_compare, use_container_width=True, hide_index=True)

            st.subheader("Routing Checkpoint Compare")
            routing_compare = compare_routing_checkpoints(
                left_record,
                left_bundle["decision_packet"],
                left_bundle["timeline_events"],
                right_record,
                right_bundle["decision_packet"],
                right_bundle["timeline_events"],
            )
            routing_compare_rows = [
                {"field": row["field"], left_id: row["left"], right_id: row["right"]}
                for row in routing_compare
            ]
            st.dataframe(routing_compare_rows, use_container_width=True, hide_index=True)

            st.subheader("Policy Rule Snapshot Diffs")
            snapshot_diffs = diff_policy_rule_snapshots(left_bundle["decision_packet"], right_bundle["decision_packet"])
            if snapshot_diffs:
                st.dataframe(snapshot_diffs, use_container_width=True, hide_index=True)
            else:
                st.caption("No policy rule snapshot differences detected between these missions.")

            st.subheader("Why They Differ")
            differences = explain_mission_differences(left_record, right_record)
            if not differences:
                st.caption("No major policy, repair, approval, or outcome deltas detected.")
            else:
                for item in differences:
                    st.markdown(
                        f"""
                        <div style="background:#ffffff;border:1px solid #d8e3ef;border-radius:16px;padding:0.85rem 0.95rem;margin-bottom:0.65rem;">
                          <div style="color:#5c7088;font-size:0.8rem;font-weight:700;">{item['category'].upper()}</div>
                          <div style="color:#10263f;font-weight:900;margin-top:0.25rem;">{item['summary']}</div>
                          <div style="color:#334e68;margin-top:0.35rem;line-height:1.5;">{item['detail']}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
