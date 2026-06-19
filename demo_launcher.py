from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from core.demo_ops import (
    collect_demo_readiness,
    ensure_demo_dataset,
    write_submission_readiness_report,
)


APP_ROOT = Path(__file__).resolve().parent


def _print_readiness(readiness: dict[str, object]) -> None:
    print("Aegis Swarm Demo Readiness")
    print(f"band_mode: {readiness['band_mode']}")
    print(f"band_config_valid: {readiness['band_config_valid']}")
    print(f"sample_repo_ready: {readiness['sample_repo_ready']}")
    print(f"outputs_writable: {readiness['outputs_writable']}")
    print(f"history_ready: {readiness['history_ready']}")
    print(f"hero_mission_available: {readiness['hero_mission_available']}")
    print(f"fallback_replay_mission_id: {readiness['fallback_replay_mission_id'] or 'none'}")
    print(f"artifact_validation_passed: {readiness['artifact_validation_passed']}")
    print(f"screenshots_present: {readiness['screenshots_present']}")
    print(f"latest_mission_id: {readiness['latest_mission_id'] or 'none'}")
    print(f"missing_screenshot_slots: {', '.join(readiness['missing_screenshot_slots']) or 'none'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Launch or validate the Aegis Swarm judge demo path.")
    parser.add_argument("--seed-demo", action="store_true", help="Seed the deterministic demo dataset before launching.")
    parser.add_argument("--ensure-demo", action="store_true", help="Seed the canonical demo dataset only when the hero mission is missing.")
    parser.add_argument("--operator-name", default="Aegis Operator", help="Operator name used for seeded missions.")
    parser.add_argument("--check-only", action="store_true", help="Print readiness status and exit without launching Streamlit.")
    parser.add_argument("--json", action="store_true", help="Print readiness as JSON.")
    parser.add_argument("--hosted", action="store_true", help="Launch Streamlit with hosted-friendly headless settings.")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8501")), help="Port for hosted or local launch.")
    parser.add_argument("--tests-green", action="store_true", help="Mark the submission readiness report as test-verified.")
    args = parser.parse_args()

    if args.seed_demo:
        seeded = ensure_demo_dataset(APP_ROOT, operator_name=args.operator_name)
        print(f"Seeded demo dataset. Hero mission: {seeded['hero_mission_id']}")
    elif args.ensure_demo:
        ensured = ensure_demo_dataset(APP_ROOT, operator_name=args.operator_name)
        if ensured["hero_mission_id"]:
            print(f"Demo dataset ready. Hero mission: {ensured['hero_mission_id']}")

    readiness = collect_demo_readiness(APP_ROOT)
    readiness_report = write_submission_readiness_report(
        APP_ROOT,
        tests_green=args.tests_green,
        notes=[
            "Hosted launcher keeps the default submission posture on Local Band Simulation Mode.",
            "Real Band dry-run verification is skipped when credentials are absent.",
        ],
    )
    readiness_payload = {
        **readiness.__dict__,
        "submission_readiness": readiness_report.__dict__,
    }
    if args.json:
        print(json.dumps(readiness_payload, indent=2))
    else:
        _print_readiness(readiness_payload)

    if args.check_only:
        return 0 if readiness.artifact_validation_passed and readiness.sample_repo_ready and readiness.outputs_writable else 1

    streamlit_cmd = [sys.executable, "-m", "streamlit", "run", "app.py"]
    if args.hosted:
        streamlit_cmd.extend(
            [
                "--server.headless",
                "true",
                "--browser.gatherUsageStats",
                "false",
                "--server.port",
                str(args.port),
                "--server.address",
                "0.0.0.0",
            ]
        )
    subprocess.run(streamlit_cmd, cwd=APP_ROOT, check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
