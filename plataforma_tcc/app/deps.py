"""Funções das rotas."""
from __future__ import annotations

from typing import Iterator, Optional

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .models import Execution, Process
from .schemas import RunIn
from .services import sample_data
from .services.engine import AutomationEngine
from .services.workflow import resolve_workflow_path
from .services.errors import WorkflowError


def get_db(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as db:
        yield db


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_engine(request: Request) -> AutomationEngine:
    return request.app.state.automation


def workflow_exists(settings: Settings, workflow_file: str) -> bool:
    try:
        resolve_workflow_path(settings.workflows_dir, workflow_file)
    except WorkflowError:
        return False
    return True


def resolve_input(payload: RunIn) -> tuple[dict, str]:
    if payload.input_data is not None:
        input_data = payload.input_data
    elif payload.scenario == "campo_vazio":
        input_data = sample_data.make_invalid_input()
    else:
        input_data = sample_data.make_input()
    expected: str = payload.expected_outcome or ("failure" if payload.scenario == "campo_vazio" else "success")
    return input_data, expected


def run_from_request(
    db: Session, engine: AutomationEngine, process: Process, payload: RunIn
) -> Execution:
    input_data, expected = resolve_input(payload)
    return engine.run(
        db, process, payload.mode, input_data,
        dataset_label=payload.dataset_label, expected_outcome=expected,
    )


def find_process(db: Session, process_id: int) -> Optional[Process]:
    return db.scalar(select(Process).where(Process.id == process_id))
