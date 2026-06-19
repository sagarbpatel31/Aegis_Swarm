from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


SAFE_FILES = {
    "payment_service.py",
    "test_payment_service.py",
    ".gitignore",
}
FORBIDDEN_NAMES = {".env", ".env.local", ".env.production", ".env.development", "secrets", "secret", "credentials"}


@dataclass
class MissionGitState:
    branch_name: str
    baseline_commit: str


def validate_repo_surface(sample_repo_dir: Path) -> None:
    for path in sample_repo_dir.rglob("*"):
        if ".git" in path.parts:
            continue
        relative = path.relative_to(sample_repo_dir)
        top = relative.parts[0]
        if top in FORBIDDEN_NAMES or relative.name in FORBIDDEN_NAMES:
            raise RuntimeError(f"Unsafe file detected in sample_repo: {relative}")
        if path.is_file() and relative.as_posix() not in SAFE_FILES and "__pycache__" not in relative.parts:
            raise RuntimeError(f"Unexpected file detected in sample_repo: {relative}")


def snapshot_files(paths: list[Path]) -> dict[str, str]:
    snapshots: dict[str, str] = {}
    for path in paths:
        if path.exists():
            snapshots[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return snapshots


def initialize_repo(sample_repo_dir: Path) -> str:
    if not (sample_repo_dir / ".git").exists():
        _git(sample_repo_dir, "init", "-b", "main")
    _git(sample_repo_dir, "config", "user.name", "Aegis Swarm")
    _git(sample_repo_dir, "config", "user.email", "aegis-swarm@local")

    if not _has_commits(sample_repo_dir):
        _git(sample_repo_dir, "add", "payment_service.py", "test_payment_service.py", ".gitignore")
        _git(sample_repo_dir, "commit", "-m", "chore: initialize sample payment baseline")
    else:
        _checkout_default_branch(sample_repo_dir)
        if _has_safe_file_changes(sample_repo_dir):
            _git(sample_repo_dir, "add", "payment_service.py", "test_payment_service.py", ".gitignore")
            _git(sample_repo_dir, "commit", "-m", "chore: refresh sample payment baseline")

    return get_baseline_commit(sample_repo_dir)


def prepare_clean_mission_repo(sample_repo_dir: Path) -> MissionGitState:
    _assert_safe_repo(sample_repo_dir)
    baseline_commit = get_baseline_commit(sample_repo_dir)
    default_branch = get_default_branch(sample_repo_dir)

    _git(sample_repo_dir, "checkout", default_branch)
    _git(sample_repo_dir, "reset", "--hard", baseline_commit)
    _git(sample_repo_dir, "clean", "-fd", "--", ".")
    _assert_clean(sample_repo_dir)

    branch_name = f"aegis/mission-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')}"
    _git(sample_repo_dir, "checkout", "-B", branch_name, baseline_commit)
    return MissionGitState(branch_name=branch_name, baseline_commit=baseline_commit)


def commit_file(sample_repo_dir: Path, relative_path: str, message: str) -> str:
    _ensure_allowed_relative_path(relative_path)
    _git(sample_repo_dir, "add", relative_path)
    _git(sample_repo_dir, "commit", "-m", message)
    return _git(sample_repo_dir, "rev-parse", "HEAD").strip()


def get_commit_diff(sample_repo_dir: Path, commit_hash: str) -> str:
    return _git(sample_repo_dir, "show", "--format=medium", commit_hash)


def list_changed_files_for_commit(sample_repo_dir: Path, commit_hash: str) -> list[str]:
    output = _git(sample_repo_dir, "show", "--pretty=", "--name-only", commit_hash)
    return [line for line in output.splitlines() if line.strip()]


def get_default_branch(sample_repo_dir: Path) -> str:
    branches = _git(sample_repo_dir, "branch", "--format=%(refname:short)").splitlines()
    if "main" in branches:
        return "main"
    return _git(sample_repo_dir, "rev-parse", "--abbrev-ref", "HEAD").strip()


def get_baseline_commit(sample_repo_dir: Path) -> str:
    default_branch = get_default_branch(sample_repo_dir)
    return _git(sample_repo_dir, "rev-parse", default_branch).strip()


def _has_commits(sample_repo_dir: Path) -> bool:
    try:
        _git(sample_repo_dir, "rev-parse", "--verify", "HEAD")
        return True
    except RuntimeError:
        return False


def _checkout_default_branch(sample_repo_dir: Path) -> None:
    default_branch = get_default_branch(sample_repo_dir)
    current_branch = _git(sample_repo_dir, "rev-parse", "--abbrev-ref", "HEAD").strip()
    if current_branch != default_branch:
        _git(sample_repo_dir, "checkout", default_branch)


def _has_safe_file_changes(sample_repo_dir: Path) -> bool:
    status_lines = _git(sample_repo_dir, "status", "--porcelain").splitlines()
    if not status_lines:
        return False
    for line in status_lines:
        normalized = line[3:].strip()
        if normalized not in SAFE_FILES:
            raise RuntimeError(f"Dirty or untracked unexpected file detected in sample_repo: {normalized}")
    return True


def _assert_safe_repo(sample_repo_dir: Path) -> None:
    validate_repo_surface(sample_repo_dir)
    status = _git(sample_repo_dir, "status", "--porcelain").splitlines()
    for line in status:
        code = line[:2]
        path = line[3:]
        normalized = path.strip()
        if normalized in SAFE_FILES:
            continue
        if "__pycache__" in normalized:
            raise RuntimeError(f"Unexpected generated files detected in sample_repo: {normalized}")
        raise RuntimeError(f"Dirty or untracked unexpected file detected in sample_repo: {normalized}")


def _assert_clean(sample_repo_dir: Path) -> None:
    status = _git(sample_repo_dir, "status", "--porcelain").strip()
    if status:
        raise RuntimeError("sample_repo failed to reset to a clean baseline.")


def _ensure_allowed_relative_path(relative_path: str) -> None:
    normalized = relative_path.replace(os.sep, "/")
    if normalized not in SAFE_FILES:
        raise RuntimeError(f"Refusing to modify non-allowed path: {relative_path}")


def _git(sample_repo_dir: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=sample_repo_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip() or f"git {' '.join(args)} failed")
    return completed.stdout
