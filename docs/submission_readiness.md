# Submission Readiness

This checklist is the final submission lock for Aegis Swarm.

## Required Checks

- `tests green`: run `env PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q`
- `screenshots present`: all named slots exist in `docs/images/`
- `hero mission seeded`: an approved `payment_idempotency_regression` mission exists in history
- `fallback replay available`: a replay-safe mission can be opened without running a new mission
- `artifact validation passed`: latest outputs, example outputs, and the hero mission bundle all validate
- `docs aligned`: `README.md`, `docs/demo_script.md`, `docs/submission_pitch.md`, and `docs/demo_checklist.md` match the implemented flow
- `Band mode locked`: submission default stays `Local Band Simulation Mode`

## Canonical Demo Defaults

- scenario: `payment_idempotency_regression`
- approval mode: `auto-approve-safe`
- policy profile: `scenario-default`
- rollout profile: `balanced-rollout`
- operator: `Aegis Operator`

## Accepted Demo Paths

### Primary Live Mission

1. Open the app through `python3 demo_launcher.py --ensure-demo --tests-green`
2. Show the `Demo Readiness` strip and `Judge Mode` card
3. Run the hero mission
4. Show transcript, approval, promotion, rollout, and artifact evidence

### Fallback Replay-First Demo

1. Open the app through `python3 demo_launcher.py --ensure-demo --tests-green`
2. Click `Open Hero Mission`
3. Click `Replay Approved Mission`
4. Show Mission Queue, Mission History, and comparison evidence

## Real Band Boundary

- If Band credentials are absent or unverified, keep the story on `Local Band Simulation Mode`
- Do not expand the hero narrative to live remote transport unless dry-run behavior is proven stable
- If a dry-run verification is performed, treat it as supplemental evidence, not the main demo path
