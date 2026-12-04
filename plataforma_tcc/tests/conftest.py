import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import BASE_DIR, Settings
from app.main import create_app

DEFAULT_WORKFLOW = "fluxo_cadastro_clientes.json"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    workflows = tmp_path / "workflows"
    workflows.mkdir()
    for source in (BASE_DIR / "workflows").glob("*.json"):
        shutil.copy(source, workflows / source.name)
    return Settings(data_dir=tmp_path / "data", workflows_dir=workflows, failsafe=False)


@pytest.fixture
def client(settings: Settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def write_workflow(settings: Settings):
    def _write(name: str, content) -> str:
        text = content if isinstance(content, str) else json.dumps(content)
        (settings.workflows_dir / name).write_text(text, encoding="utf-8")
        return name
    return _write


@pytest.fixture
def make_process(client: TestClient):
    def _make(name: str, workflow_file: str) -> int:
        resp = client.post("/api/processes", json={"name": name, "workflow_file": workflow_file})
        assert resp.status_code == 201, resp.text
        return resp.json()["id"]
    return _make


def run_api(client: TestClient, process_id: int, **extra) -> dict:
    payload = {"process_id": process_id, "mode": "simulated", **extra}
    resp = client.post("/api/executions", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()
