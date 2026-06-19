from __future__ import annotations

from pathlib import Path

from agents.base import BaseAgent
from core.report_writer import write_audit_report


class IncidentScribeAgent(BaseAgent):
    name = "IncidentScribeAgent"

    def create_summary_message(self) -> dict[str, object]:
        message = self.say(
            "Compiled mission audit report with transcript, file changes, and final decision."
        )
        return {"message": message}

    def write_report(self, output_path: Path, payload: dict[str, object]) -> dict[str, object]:
        write_audit_report(output_path, payload)
        return {"path": str(output_path)}
