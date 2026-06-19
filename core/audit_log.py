from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from agents.base import AgentMessage


@dataclass
class TranscriptEntry:
    timestamp: str
    agent: str
    message: str
    mentions: list[str]
    room_id: str | None
    payload: dict[str, object] | None


@dataclass
class BandEventEntry:
    timestamp: str
    event_type: str
    room_id: str
    task_id: str | None
    agent_name: str | None
    mentions: list[str]
    status: str | None
    owner: str | None
    metadata: dict[str, object] | None


class AuditLog:
    def __init__(self) -> None:
        self._entries: list[TranscriptEntry] = []
        self._band_events: list[BandEventEntry] = []

    def record(self, message: AgentMessage, room_id: str | None = None, payload: dict[str, object] | None = None) -> None:
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self._entries.append(
            TranscriptEntry(
                timestamp=timestamp,
                agent=message.agent,
                message=message.message,
                mentions=message.mentions,
                room_id=room_id,
                payload=payload if payload is not None else message.payload,
            )
        )

    def record_band_event(
        self,
        event_type: str,
        room_id: str,
        task_id: str | None = None,
        agent_name: str | None = None,
        mentions: list[str] | None = None,
        status: str | None = None,
        owner: str | None = None,
        metadata: dict[str, object] | None = None,
        timestamp: str | None = None,
    ) -> None:
        resolved_timestamp = timestamp or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self._band_events.append(
            BandEventEntry(
                timestamp=resolved_timestamp,
                event_type=event_type,
                room_id=room_id,
                task_id=task_id,
                agent_name=agent_name,
                mentions=mentions or [],
                status=status,
                owner=owner,
                metadata=metadata,
            )
        )

    def as_list(self) -> list[dict[str, object]]:
        return [asdict(entry) for entry in self._entries]

    def band_events_as_list(self) -> list[dict[str, object]]:
        return [asdict(entry) for entry in self._band_events]
