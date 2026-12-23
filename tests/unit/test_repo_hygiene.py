"""Credential protection checks over every file that would be committed.

`git ls-files --cached --others --exclude-standard` lists tracked files plus untracked files
that are not ignored, i.e. everything `git add -A` would stage. Ignored files (.env, .venv)
are never opened.
"""

from __future__ import annotations

import re
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None or not (REPO_ROOT / ".git").exists(),
    reason="requires a git checkout",
)

SECRET_PATTERNS = {
    "langfuse_key": re.compile(r"\b[sp]k-lf-[0-9a-f]{8}-[0-9a-f]{4}"),
    "private_key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "azure_account_key": re.compile(r"AccountKey=[A-Za-z0-9+/]{20,}"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    "generic_assignment": re.compile(
        r"(?i)\b(secret|password|api_key|access_key)\s*[:=]\s*['\"][A-Za-z0-9/+_\-]{16,}['\"]"
    ),
}


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    ).stdout


def _commit_candidates() -> list[str]:
    return [
        p for p in _git("ls-files", "--cached", "--others", "--exclude-standard").splitlines() if p
    ]


def test_env_file_is_ignored():
    result = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=REPO_ROOT, check=False)
    assert result.returncode == 0, ".env must be matched by .gitignore"


def test_env_file_is_not_tracked_or_committable():
    assert ".env" not in _git("ls-files").splitlines()
    assert ".env" not in _commit_candidates()


def test_env_example_is_committable():
    assert ".env.example" in _commit_candidates()


def test_no_secret_patterns_in_commit_candidates():
    findings = []
    for rel in _commit_candidates():
        path = REPO_ROOT / rel
        if not path.is_file() or path.suffix in {".docx", ".png", ".jpg", ".pdf"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for name, pattern in SECRET_PATTERNS.items():
            if pattern.search(text):
                findings.append(f"{rel}: {name}")  # never echo the matched value
    assert not findings, f"possible secrets: {findings}"
