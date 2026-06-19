from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from urllib import request

from agents.base import AgentMessage
from core.audit_log import AuditLog


@dataclass
class BandEventEnvelope:
    event_type: str
    room_id: str
    task_id: str | None
    agent_name: str | None
    mentions: list[str]
    status: str | None
    owner: str | None
    metadata: dict[str, object] | None
    timestamp: str


@dataclass
class BandClientConfig:
    api_key: str = ""
    workspace_id: str = ""
    base_url: str = "https://band.example.local/api/v1"
    timeout_seconds: float = 3.0
    retry_budget: int = 1
    dry_run: bool = True

    @classmethod
    def from_env(cls) -> "BandClientConfig":
        dry_run_raw = os.getenv("BAND_DRY_RUN", "true").strip().lower()
        timeout_raw = os.getenv("BAND_TIMEOUT_SECONDS", "3.0")
        retry_raw = os.getenv("BAND_RETRY_BUDGET", "1")
        try:
            timeout_seconds = float(timeout_raw)
        except ValueError:
            timeout_seconds = 3.0
        try:
            retry_budget = max(int(retry_raw), 0)
        except ValueError:
            retry_budget = 1
        return cls(
            api_key=os.getenv("BAND_API_KEY", ""),
            workspace_id=os.getenv("BAND_WORKSPACE_ID", ""),
            base_url=os.getenv("BAND_BASE_URL", "https://band.example.local/api/v1").rstrip("/"),
            timeout_seconds=timeout_seconds,
            retry_budget=retry_budget,
            dry_run=dry_run_raw not in {"0", "false", "no"},
        )

    def is_configured(self) -> bool:
        return bool(self.api_key and self.workspace_id)


@dataclass(frozen=True)
class RoomCreateRequest:
    workspace_id: str
    mission_name: str
    source: str


@dataclass(frozen=True)
class RoomCreateResponse:
    room_id: str
    accepted: bool = True
    dry_run: bool = False
    degraded_fallback: bool = False
    room_status: str = "open"


@dataclass(frozen=True)
class MessagePostRequest:
    workspace_id: str
    room_id: str
    agent_name: str
    message: str
    mentions: list[str]
    payload: dict[str, object]


@dataclass(frozen=True)
class MessagePostResponse:
    accepted: bool = True
    dry_run: bool = False
    degraded_fallback: bool = False


@dataclass(frozen=True)
class TaskStateUpdateRequest:
    workspace_id: str
    room_id: str
    task_id: str
    status: str
    owner: str
    metadata: dict[str, object]


@dataclass(frozen=True)
class TaskStateUpdateResponse:
    accepted: bool = True
    dry_run: bool = False
    degraded_fallback: bool = False


@dataclass(frozen=True)
class RoomCloseRequest:
    workspace_id: str
    room_id: str
    final_status: str
    metadata: dict[str, object]


@dataclass(frozen=True)
class RoomCloseResponse:
    accepted: bool = True
    dry_run: bool = False
    degraded_fallback: bool = False
    room_status: str = "closed"


@dataclass(frozen=True)
class BandTransportOutcome:
    request_id: str
    method: str
    path: str
    status: str
    fallback_used: bool
    request_payload: dict[str, object]
    response_payload: dict[str, object]
    error: str
    timestamp: str


class BandClient(ABC):
    mode_label = "Unknown Band Mode"

    def __init__(self, audit_log: AuditLog, config: BandClientConfig | None = None) -> None:
        self.audit_log = audit_log
        self.config = config or BandClientConfig.from_env()
        self._transport_status = "local-simulation"
        self._transport_mode = "local-simulation"
        self._transport_outcome = "local-simulation"
        self._last_error = ""
        self._request_count = 0
        self._response_count = 0
        self._fallback_triggered = False
        self._request_outcomes: list[dict[str, object]] = []
        self._room_closure_status = "not-started"
        self._room_closure_response: dict[str, object] = {}
        self._room_closed_with_promotion_status = ""
        self._final_release_risk_level = ""
        self._room_closed_with_rollout_status = ""
        self._final_target_environment = ""
        self._final_rollout_profile = ""

    @abstractmethod
    def create_room(self, mission_name: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def post_message(
        self,
        room_id: str,
        agent_name: str,
        message: str,
        mentions: list[str] | None = None,
        payload: dict[str, object] | None = None,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def update_task_state(
        self,
        room_id: str,
        task_id: str,
        status: str,
        owner: str,
        metadata: dict[str, object] | None = None,
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def close_room(self, room_id: str, final_status: str, metadata: dict[str, object] | None = None) -> None:
        raise NotImplementedError

    def transport_summary(self) -> dict[str, object]:
        return {
            "mode_label": self.mode_label,
            "mode": self._transport_mode,
            "status": self._transport_status,
            "outcome": self._transport_outcome,
            "dry_run": self.config.dry_run,
            "base_url": self.config.base_url,
            "workspace_id": self.config.workspace_id,
            "request_count": self._request_count,
            "response_count": self._response_count,
            "last_error": self._last_error,
            "fallback_triggered": self._fallback_triggered,
            "request_outcomes": list(self._request_outcomes),
            "room_closure_status": self._room_closure_status,
            "room_closure_response": dict(self._room_closure_response),
            "room_closed_with_promotion_status": self._room_closed_with_promotion_status,
            "final_release_risk_level": self._final_release_risk_level,
            "room_closed_with_rollout_status": self._room_closed_with_rollout_status,
            "final_target_environment": self._final_target_environment,
            "final_rollout_profile": self._final_rollout_profile,
        }

    def _mark_transport(
        self,
        *,
        status: str,
        mode: str | None = None,
        outcome: str | None = None,
        last_error: str = "",
        fallback_triggered: bool | None = None,
    ) -> None:
        self._transport_status = status
        if mode is not None:
            self._transport_mode = mode
        if outcome is not None:
            self._transport_outcome = outcome
        self._last_error = last_error
        if fallback_triggered is not None:
            self._fallback_triggered = fallback_triggered

    def _record_request_outcome(
        self,
        *,
        request_id: str,
        method: str,
        path: str,
        status: str,
        fallback_used: bool,
        request_payload: dict[str, object],
        response_payload: dict[str, object],
        error: str = "",
    ) -> None:
        self._request_outcomes.append(
            asdict(
                BandTransportOutcome(
                    request_id=request_id,
                    method=method,
                    path=path,
                    status=status,
                    fallback_used=fallback_used,
                    request_payload=request_payload,
                    response_payload=response_payload,
                    error=error,
                    timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
                )
            )
        )


class LocalBandSimulator(BandClient):
    mode_label = "Local Band Simulation Mode"

    def __init__(self, audit_log: AuditLog, config: BandClientConfig | None = None) -> None:
        super().__init__(audit_log, config)
        self._mark_transport(status="local-simulation", mode="local-simulation", outcome="local-simulation")

    def create_room(self, mission_name: str) -> str:
        room_id = f"local-room-{_stamp_token()}"
        envelope = _envelope(
            event_type="room_created",
            room_id=room_id,
            metadata={"mission_name": mission_name, "mode": self.mode_label},
        )
        self._record(envelope)
        return room_id

    def post_message(
        self,
        room_id: str,
        agent_name: str,
        message: str,
        mentions: list[str] | None = None,
        payload: dict[str, object] | None = None,
    ) -> None:
        self.audit_log.record(
            AgentMessage(agent=agent_name, message=message, mentions=mentions or [], payload=payload),
            room_id=room_id,
            payload=payload,
        )
        self._record(
            _envelope(
                event_type="message_posted",
                room_id=room_id,
                agent_name=agent_name,
                mentions=mentions or [],
                metadata=payload,
            )
        )

    def update_task_state(
        self,
        room_id: str,
        task_id: str,
        status: str,
        owner: str,
        metadata: dict[str, object] | None = None,
    ) -> None:
        self._record(
            _envelope(
                event_type="task_state_updated",
                room_id=room_id,
                task_id=task_id,
                status=status,
                owner=owner,
                metadata=metadata,
            )
        )

    def close_room(self, room_id: str, final_status: str, metadata: dict[str, object] | None = None) -> None:
        self._room_closure_status = "closed"
        self._room_closed_with_promotion_status = str((metadata or {}).get("promotion_status", ""))
        self._final_release_risk_level = str((metadata or {}).get("release_risk_level", ""))
        self._room_closed_with_rollout_status = str((metadata or {}).get("rollout_status", ""))
        self._final_target_environment = str((metadata or {}).get("target_environment", ""))
        self._final_rollout_profile = str((metadata or {}).get("rollout_profile", ""))
        self._record(
            _envelope(
                event_type="room_closed",
                room_id=room_id,
                status=final_status,
                metadata={"mode": self.mode_label, **(metadata or {})},
            )
        )

    def _record(self, envelope: BandEventEnvelope) -> None:
        self.audit_log.record_band_event(**asdict(envelope))


class RealBandClient(BandClient):
    mode_label = "Real Band API Mode"

    def __init__(self, audit_log: AuditLog, config: BandClientConfig | None = None) -> None:
        super().__init__(audit_log, config)
        self._degraded_local_only = not self._base_url_is_valid(self.config.base_url)
        if self._degraded_local_only:
            self._mark_transport(
                status="degraded-fallback",
                mode="real-api",
                outcome="degraded-fallback",
                last_error="Band base URL is invalid; using deterministic local fallback.",
                fallback_triggered=True,
            )
        else:
            self._mark_transport(
                status="dry-run" if self.config.dry_run else "ready",
                mode="real-api",
                outcome="dry-run" if self.config.dry_run else "ready",
            )

    def create_room(self, mission_name: str) -> str:
        request_payload = asdict(
            RoomCreateRequest(
                workspace_id=self.config.workspace_id,
                mission_name=mission_name,
                source="aegis-swarm",
            )
        )
        response_payload = self._send(
            "POST",
            "/rooms",
            request_payload,
            fallback=asdict(RoomCreateResponse(room_id=f"band-room-{_stamp_token()}")),
        )
        room_id = str(response_payload.get("room_id") or f"band-room-{_stamp_token()}")
        self._record(
            _envelope(
                event_type="room_created",
                room_id=room_id,
                metadata={"request": request_payload, "response": response_payload, "transport_status": self._transport_status},
            )
        )
        return room_id

    def post_message(
        self,
        room_id: str,
        agent_name: str,
        message: str,
        mentions: list[str] | None = None,
        payload: dict[str, object] | None = None,
    ) -> None:
        request_payload = asdict(
            MessagePostRequest(
                workspace_id=self.config.workspace_id,
                room_id=room_id,
                agent_name=agent_name,
                message=message,
                mentions=mentions or [],
                payload=payload or {},
            )
        )
        self.audit_log.record(
            AgentMessage(agent=agent_name, message=message, mentions=mentions or [], payload=payload),
            room_id=room_id,
            payload=payload,
        )
        response_payload = self._send(
            "POST",
            "/messages",
            request_payload,
            fallback=asdict(MessagePostResponse()),
        )
        self._record(
            _envelope(
                event_type="message_posted",
                room_id=room_id,
                agent_name=agent_name,
                mentions=mentions or [],
                metadata={"request": request_payload, "response": response_payload, "transport_status": self._transport_status},
            )
        )

    def update_task_state(
        self,
        room_id: str,
        task_id: str,
        status: str,
        owner: str,
        metadata: dict[str, object] | None = None,
    ) -> None:
        request_payload = asdict(
            TaskStateUpdateRequest(
                workspace_id=self.config.workspace_id,
                room_id=room_id,
                task_id=task_id,
                status=status,
                owner=owner,
                metadata=metadata or {},
            )
        )
        response_payload = self._send(
            "POST",
            "/tasks/state",
            request_payload,
            fallback=asdict(TaskStateUpdateResponse()),
        )
        self._record(
            _envelope(
                event_type="task_state_updated",
                room_id=room_id,
                task_id=task_id,
                status=status,
                owner=owner,
                metadata={"request": request_payload, "response": response_payload, "transport_status": self._transport_status},
            )
        )

    def close_room(self, room_id: str, final_status: str, metadata: dict[str, object] | None = None) -> None:
        request_payload = asdict(
            RoomCloseRequest(
                workspace_id=self.config.workspace_id,
                room_id=room_id,
                final_status=final_status,
                metadata=metadata or {},
            )
        )
        response_payload = self._send(
            "POST",
            "/rooms/close",
            request_payload,
            fallback=asdict(RoomCloseResponse()),
        )
        self._room_closure_status = str(response_payload.get("room_status") or "closed")
        self._room_closure_response = dict(response_payload)
        self._room_closed_with_promotion_status = str((metadata or {}).get("promotion_status", ""))
        self._final_release_risk_level = str((metadata or {}).get("release_risk_level", ""))
        self._room_closed_with_rollout_status = str((metadata or {}).get("rollout_status", ""))
        self._final_target_environment = str((metadata or {}).get("target_environment", ""))
        self._final_rollout_profile = str((metadata or {}).get("rollout_profile", ""))
        self._record(
            _envelope(
                event_type="room_closed",
                room_id=room_id,
                status=final_status,
                metadata={"request": request_payload, "response": response_payload, "transport_status": self._transport_status},
            )
        )

    def _send(self, method: str, path: str, payload: dict[str, object], *, fallback: dict[str, object]) -> dict[str, object]:
        request_id = f"band-req-{_stamp_token()}"
        self._request_count += 1
        if self._degraded_local_only:
            response_payload = {"accepted": False, "degraded_fallback": True, "path": path, "request_id": request_id, **fallback}
            self._response_count += 1
            self._mark_transport(
                status="degraded-fallback",
                mode="real-api",
                outcome="degraded-fallback",
                last_error=self._last_error or "Band transport validation failed; using local fallback.",
                fallback_triggered=True,
            )
            self._record_request_outcome(
                request_id=request_id,
                method=method,
                path=path,
                status="degraded-fallback",
                fallback_used=True,
                request_payload=payload,
                response_payload=response_payload,
                error=self._last_error or "Band transport validation failed; using local fallback.",
            )
            return response_payload
        if self.config.dry_run:
            response_payload = {"accepted": True, "dry_run": True, "path": path, "request_id": request_id, **fallback}
            self._response_count += 1
            self._mark_transport(status="dry-run", mode="real-api", outcome="dry-run", fallback_triggered=False)
            self._record_request_outcome(
                request_id=request_id,
                method=method,
                path=path,
                status="dry-run",
                fallback_used=False,
                request_payload=payload,
                response_payload=response_payload,
            )
            return response_payload

        try:
            response_payload = self._perform_request(method, path, payload)
            self._response_count += 1
            self._mark_transport(status="connected", mode="real-api", outcome="connected", fallback_triggered=False)
            self._record_request_outcome(
                request_id=request_id,
                method=method,
                path=path,
                status="connected",
                fallback_used=False,
                request_payload=payload,
                response_payload=response_payload,
            )
            return response_payload
        except Exception as exc:  # pragma: no cover - exercised by contract tests via monkeypatch.
            response_payload = {"accepted": False, "degraded_fallback": True, "error": str(exc), "path": path, "request_id": request_id, **fallback}
            self._response_count += 1
            self._mark_transport(
                status="degraded-fallback",
                mode="real-api",
                outcome="degraded-fallback",
                last_error=str(exc),
                fallback_triggered=True,
            )
            self._record_request_outcome(
                request_id=request_id,
                method=method,
                path=path,
                status="degraded-fallback",
                fallback_used=True,
                request_payload=payload,
                response_payload=response_payload,
                error=str(exc),
            )
            return response_payload

    def _perform_request(self, method: str, path: str, payload: dict[str, object]) -> dict[str, object]:
        url = f"{self.config.base_url}{path}"
        body = json.dumps(payload).encode("utf-8")
        req = request.Request(
            url,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
                "X-Band-Workspace": self.config.workspace_id,
            },
        )
        with request.urlopen(req, timeout=self.config.timeout_seconds) as response:
            raw = response.read().decode("utf-8")
        if not raw.strip():
            return {"accepted": True}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Invalid Band API response: {exc}") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("Band API response must be a JSON object.")
        return parsed

    def _record(self, envelope: BandEventEnvelope) -> None:
        self.audit_log.record_band_event(**asdict(envelope))

    @staticmethod
    def _base_url_is_valid(base_url: str) -> bool:
        return base_url.startswith("https://") or base_url.startswith("http://")


def build_band_client(audit_log: AuditLog, config: BandClientConfig | None = None) -> BandClient:
    resolved = config or BandClientConfig.from_env()
    if resolved.is_configured():
        return RealBandClient(audit_log, resolved)
    return LocalBandSimulator(audit_log, resolved)


def current_band_mode_label(config: BandClientConfig | None = None) -> str:
    resolved = config or BandClientConfig.from_env()
    if resolved.is_configured():
        if not RealBandClient._base_url_is_valid(resolved.base_url):
            return "Real Band API Mode (degraded fallback)"
        if resolved.dry_run:
            return "Real Band API Mode (dry run)"
        return "Real Band API Mode (connected)"
    return LocalBandSimulator.mode_label


BandTransportConfig = BandClientConfig


def _envelope(
    *,
    event_type: str,
    room_id: str,
    task_id: str | None = None,
    agent_name: str | None = None,
    mentions: list[str] | None = None,
    status: str | None = None,
    owner: str | None = None,
    metadata: dict[str, object] | None = None,
) -> BandEventEnvelope:
    return BandEventEnvelope(
        event_type=event_type,
        room_id=room_id,
        task_id=task_id,
        agent_name=agent_name,
        mentions=mentions or [],
        status=status,
        owner=owner,
        metadata=metadata,
        timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
    )


def _stamp_token() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
