from __future__ import annotations

from pathlib import Path

from agents.base import BaseAgent
from core.scenarios import SabotageScenario


class SaboteurAgent(BaseAgent):
    name = "SaboteurAgent"

    def inject_bug(self, payment_service_path: Path, scenario: SabotageScenario) -> dict[str, object]:
        source = payment_service_path.read_text(encoding="utf-8")
        if scenario.sabotage_snippet in source:
            message = self.say(
                f"@TelemetryMonitorAgent existing sabotage already present for {scenario.name}; skipping duplicate mutation.",
                mentions=["TelemetryMonitorAgent"],
            )
            return {"changed": False, "message": message, "path": str(payment_service_path)}

        updated = source.replace(scenario.baseline_snippet, scenario.sabotage_snippet)
        payment_service_path.write_text(updated, encoding="utf-8")

        message = self.say(
            f"@TelemetryMonitorAgent injected {scenario.name}: {scenario.injected_bug_behavior}",
            mentions=["TelemetryMonitorAgent"],
        )
        return {"changed": True, "message": message, "path": str(payment_service_path), "scenario": scenario.name}
