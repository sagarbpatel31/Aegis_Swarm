from __future__ import annotations

from dataclasses import dataclass


PayloadDict = dict[str, object]


@dataclass
class AgentMessage:
    agent: str
    message: str
    mentions: list[str]
    payload: PayloadDict | None = None


class BaseAgent:
    """Base agent interface for deterministic local-first workflow steps."""

    name = "BaseAgent"

    def say(
        self,
        message: str,
        mentions: list[str] | None = None,
        payload: PayloadDict | None = None,
    ) -> AgentMessage:
        return AgentMessage(agent=self.name, message=message, mentions=mentions or [], payload=payload)
