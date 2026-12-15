"""Shared pytest fixtures. Every test builds its own fake team directory in tmp_path."""

from __future__ import annotations

import sys
from pathlib import Path

# Team skeleton: make the repository root importable (neuralcompact, backend, frontend).
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.settings import Settings
from tests.fixtures import dev_runs


@pytest.fixture(scope="session")
def _team_template(tmp_path_factory) -> Path:
    """Generate the fixture team directory once per session (PNG rendering is slow)."""
    root = tmp_path_factory.mktemp("team_template") / "team"
    dev_runs.make_dev_environment(root)
    return root


@pytest.fixture()
def team(tmp_path: Path, _team_template: Path) -> dict[str, Path]:
    """A fresh, private copy of the fixture team directory for each test."""
    import shutil

    target = tmp_path / "team"
    shutil.copytree(_team_template, target)
    return {
        "team_dir": target,
        "runs_dir": target / "runs",
        "templates_dir": target / "device_templates",
        "jobs_db": target / "slurm" / "jobs.db",
    }


def make_settings(team_dir: Path, **overrides) -> Settings:
    values = {"COMPACTAI_MODE": "development", "TEAM_DIR": str(team_dir), "AGENT_MODE": "disabled"}
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.fixture()
def settings(team) -> Settings:
    return make_settings(team["team_dir"])


@pytest.fixture()
def client(settings) -> TestClient:
    return TestClient(create_app(settings))


@pytest.fixture()
def make_client(team):
    def factory(**kwargs) -> TestClient:
        agent = kwargs.pop("agent", None)
        gateway = kwargs.pop("gateway", None)
        return TestClient(create_app(make_settings(team["team_dir"], **kwargs), agent=agent, gateway=gateway))

    return factory


COMPLETED = dev_runs.COMPLETED
COMPLETED_MLP = dev_runs.COMPLETED_MLP
RUNNING = dev_runs.RUNNING
RRAM = dev_runs.RRAM
FAILED = dev_runs.FAILED
