# Demo Checklist

## Before Recording

- Run `python demo_launcher.py --seed-demo --check-only`
- Or use the hosted-safe wrapper: `./start_demo.sh`
- Confirm `sample_repo` is ready and `outputs/` is writable
- Confirm Band mode is the intended demo mode:
  - `Local Band Simulation Mode` by default
  - `Real Band API Mode (dry run)` only if explicitly prepared
- Confirm at least one approved hero mission exists
- Confirm fallback replay mission is available
- Confirm example artifacts and latest artifacts validate cleanly
- Confirm screenshots exist for the named slots in `docs/images/`
- Confirm `outputs/submission_readiness.json` reflects the current freeze status

## Before Submission

- Run `python -m pytest`
- Refresh latest outputs with one successful hero mission
- Refresh example outputs if schemas changed
- Refresh screenshots and submission readiness with `python3 freeze_submission_assets.py`
- Verify `README.md`, `docs/demo_script.md`, and `docs/submission_pitch.md` match the implemented flow
- Verify the opening line states that Aegis Swarm is a Band-powered multi-agent continuous repair system
- Verify the closing line states that the product is local-first today and shaped for real Band-coordinated operator workflows

## If Band Credentials Are Absent

- Use `Local Band Simulation Mode`
- Keep the demo focused on the shared Band contract: room creation, mentions, task-state updates, and mission closure
- Do not switch modes during the recording unless remote transport is already verified

## If Live Mission Execution Is Slow

- Click `Open Hero Mission`
- Use `Replay Approved Mission`
- Show `Mission Queue` and `Mission History` to prove the system persists, replays, and compares missions without rerunning the workflow

## Judge Click Order

1. Show `Demo Readiness`
2. Show `Judge Mode`
3. Run `Start Swarm Mission` or open the hero mission
4. Show Band transcript and task handoffs
5. Show approval, promotion, and rollout posture
6. Open artifact tabs
7. Open mission history
8. Replay a stored mission
