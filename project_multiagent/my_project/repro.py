"""Verify the frozen sources before spending tokens."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "framework",
    "data",
    "my_project",
    "tests",
    "tools",
    "docs/concept.md",
    "CLAUDE.md",
    "pyproject.toml",
    "uv.lock",
    "../desk",
)


def frozen_commit() -> str:
    commit = (ROOT / "report/FREEZE_REF").read_text().strip()
    if len(commit) != 40 or any(c not in "0123456789abcdef" for c in commit):
        raise RuntimeError("FREEZE_REF must contain a complete commit hash.")
    subprocess.run(
        ["git", "rev-parse", "--verify", commit + "^{commit}"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "diff", "--exit-code", commit, "--", *SOURCES],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard", "--", *SOURCES],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    if untracked.stdout.strip():
        raise RuntimeError("Commit all source files before the measured run.")
    return commit
