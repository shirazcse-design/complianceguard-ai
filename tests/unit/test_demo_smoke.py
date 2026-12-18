"""Phase 9 demo smoke test (offline): every module and artifact the demo script references exists,
CLI entry points parse --help, and the proposed infrastructure files are present and secret-free."""

from __future__ import annotations

import importlib
import re

import pytest

from tests.conftest import REPO_ROOT

DEMO = (REPO_ROOT / "demo/README.md").read_text()


def test_demo_modules_import_and_accept_help():
    modules = sorted(set(re.findall(r"python -m (complianceguard[\w.]+)", DEMO)))
    assert len(modules) >= 5
    for name in modules:
        module = importlib.import_module(name)
        with pytest.raises(SystemExit) as exc:
            module.main(["--help"])
        assert exc.value.code == 0, name


def test_demo_artifacts_exist():
    for rel in re.findall(r"`((?:docs|data|complianceguard)/[\w./-]+\.(?:md|json|py))`", DEMO):
        if rel.endswith("release-report.md"):
            continue  # produced by the one-time release run
        assert (REPO_ROOT / rel).exists(), rel


def test_infrastructure_proposal_is_present_and_secret_free():
    files = ["infra/main.bicep", "infra/main.bicepparam", "docker/api.Dockerfile",
             "docker/ui.Dockerfile", ".dockerignore", "docs/deployment-proposal.md"]  # fmt: skip
    pattern = re.compile(r"(sk-lf-|pk-lf-|AccountKey=|BEGIN [A-Z ]*PRIVATE KEY|services\.ai\.azure"
                         r"\.com|openai\.azure\.com)")  # fmt: skip
    for rel in files:
        text = (REPO_ROOT / rel).read_text()
        assert not pattern.search(text), rel
    ignore = (REPO_ROOT / ".dockerignore").read_text().splitlines()
    assert {".env", "data/private/"} <= set(ignore)
    bicep = (REPO_ROOT / "infra/main.bicep").read_text()
    assert (
        "minReplicas: 0" in bicep and "unauthenticatedClientAction: 'RedirectToLoginPage'" in bicep
    )
    assert "external: false" in bicep  # the API is internal-only
