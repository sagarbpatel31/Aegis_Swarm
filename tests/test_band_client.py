from __future__ import annotations

from core.audit_log import AuditLog
from core.band_client import (
    BandClientConfig,
    LocalBandSimulator,
    MessagePostRequest,
    RealBandClient,
    RoomCloseRequest,
    RoomCreateRequest,
    TaskStateUpdateRequest,
    build_band_client,
)


def _exercise_client(client) -> dict[str, object]:
    room_id = client.create_room("mission-demo")
    client.post_message(room_id, "SaboteurAgent", "Injected fault", mentions=["TelemetryMonitorAgent"], payload={"phase": "sabotage"})
    client.update_task_state(room_id, "sabotage", "complete", "SaboteurAgent", metadata={"changed": True})
    client.close_room(
        room_id,
        "APPROVED",
        metadata={
            "audit_hash": "hash",
            "promotion_status": "promote_ready",
            "release_risk_level": "low",
            "rollout_status": "canary_ready",
            "target_environment": "staging",
            "rollout_profile": "balanced-rollout",
        },
    )
    return client.audit_log.band_events_as_list()[0]


def test_local_band_client_emits_typed_event_envelope() -> None:
    audit_log = AuditLog()
    client = LocalBandSimulator(audit_log)
    envelope = _exercise_client(client)
    assert set(envelope) == {
        "timestamp",
        "event_type",
        "room_id",
        "task_id",
        "agent_name",
        "mentions",
        "status",
        "owner",
        "metadata",
    }


def test_real_band_client_emits_same_event_shape(monkeypatch) -> None:
    monkeypatch.setenv("BAND_API_KEY", "test-key")
    monkeypatch.setenv("BAND_WORKSPACE_ID", "workspace-1")
    audit_log = AuditLog()
    client = RealBandClient(audit_log)
    envelope = _exercise_client(client)
    assert set(envelope) == {
        "timestamp",
        "event_type",
        "room_id",
        "task_id",
        "agent_name",
        "mentions",
        "status",
        "owner",
        "metadata",
    }


def test_build_band_client_falls_back_to_local_when_config_missing() -> None:
    audit_log = AuditLog()
    client = build_band_client(audit_log, BandClientConfig())
    assert isinstance(client, LocalBandSimulator)


def test_real_band_client_dry_run_records_transport_metadata() -> None:
    audit_log = AuditLog()
    client = RealBandClient(
        audit_log,
        BandClientConfig(api_key="key", workspace_id="workspace-1", dry_run=True),
    )
    _exercise_client(client)
    summary = client.transport_summary()
    assert summary["status"] == "dry-run"
    assert summary["room_closure_status"] == "closed"
    assert summary["room_closed_with_promotion_status"] == "promote_ready"
    assert summary["final_release_risk_level"] == "low"
    assert summary["room_closed_with_rollout_status"] == "canary_ready"
    assert summary["final_target_environment"] == "staging"
    assert summary["final_rollout_profile"] == "balanced-rollout"
    assert summary["mode"] == "real-api"
    assert summary["outcome"] == "dry-run"
    assert summary["fallback_triggered"] is False
    assert summary["room_closure_response"]["room_status"] == "closed"
    assert len(summary["request_outcomes"]) == 4
    assert {"request_id", "method", "path", "status", "fallback_used", "request_payload", "response_payload", "error", "timestamp"} == set(summary["request_outcomes"][0])


def test_real_band_client_request_contract(monkeypatch) -> None:
    audit_log = AuditLog()
    client = RealBandClient(
        audit_log,
        BandClientConfig(
            api_key="key",
            workspace_id="workspace-1",
            base_url="https://band.example.test/api/v1",
            dry_run=False,
        ),
    )
    captured: list[tuple[str, str, dict[str, object]]] = []

    def fake_perform(method: str, path: str, payload: dict[str, object]) -> dict[str, object]:
        captured.append((method, path, payload))
        if path == "/rooms":
            return {"room_id": "band-room-123", "accepted": True}
        if path == "/rooms/close":
            return {"accepted": True, "room_status": "closed"}
        return {"accepted": True}

    client._perform_request = fake_perform  # type: ignore[method-assign]
    _exercise_client(client)

    assert captured[0] == (
        "POST",
        "/rooms",
        {"workspace_id": "workspace-1", "mission_name": "mission-demo", "source": "aegis-swarm"},
    )
    assert captured[1][1] == "/messages"
    assert captured[2][1] == "/tasks/state"
    assert captured[3][1] == "/rooms/close"
    assert client.transport_summary()["status"] == "connected"
    assert captured[0][2] == RoomCreateRequest(workspace_id="workspace-1", mission_name="mission-demo", source="aegis-swarm").__dict__
    assert captured[1][2] == MessagePostRequest(
        workspace_id="workspace-1",
        room_id="band-room-123",
        agent_name="SaboteurAgent",
        message="Injected fault",
        mentions=["TelemetryMonitorAgent"],
        payload={"phase": "sabotage"},
    ).__dict__
    assert captured[2][2] == TaskStateUpdateRequest(
        workspace_id="workspace-1",
        room_id="band-room-123",
        task_id="sabotage",
        status="complete",
        owner="SaboteurAgent",
        metadata={"changed": True},
    ).__dict__
    assert captured[3][2] == RoomCloseRequest(
        workspace_id="workspace-1",
        room_id="band-room-123",
        final_status="APPROVED",
        metadata={
            "audit_hash": "hash",
            "promotion_status": "promote_ready",
            "release_risk_level": "low",
            "rollout_status": "canary_ready",
            "target_environment": "staging",
            "rollout_profile": "balanced-rollout",
        },
    ).__dict__
    assert client.transport_summary()["request_outcomes"][-1]["response_payload"]["room_status"] == "closed"


def test_real_band_client_invalid_config_uses_degraded_fallback() -> None:
    audit_log = AuditLog()
    client = RealBandClient(
        audit_log,
        BandClientConfig(api_key="key", workspace_id="workspace-1", base_url="band://bad-url", dry_run=False),
    )
    _exercise_client(client)
    summary = client.transport_summary()
    assert summary["status"] == "degraded-fallback"
    assert summary["mode"] == "real-api"
    assert summary["outcome"] == "degraded-fallback"
    assert summary["fallback_triggered"] is True
    assert summary["request_outcomes"][0]["fallback_used"] is True
