from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class RolloutDecision:
    target_environment: str
    rollout_profile: str
    rollout_status: str
    rollout_recommendation: str
    rollout_reasons: list[str]
    rollout_stage_plan: list[str]
    rollback_readiness: str

    def as_dict(self) -> dict[str, object]:
        return asdict(self)
