from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class PromotionDecision:
    promotion_status: str
    promotion_recommendation: str
    promotion_reasons: list[str]
    release_risk_score: int
    release_risk_level: str

    def as_dict(self) -> dict[str, object]:
        return asdict(self)

