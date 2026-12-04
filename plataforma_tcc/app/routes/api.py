"""API REST (JSON)."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import Settings
from ..deps import (
    find_process, get_db, get_engine, get_settings, resolve_input, run_from_request, workflow_exists,
)
from ..models import Event, Execution, Process
from ..schemas import (
    EventOut,
    ExecutionDetail,
    ExecutionOut,
    ProcessIn,
    ProcessOut,
    RunIn,
    serialize_event,
    serialize_execution,
)
from ..services.engine import AutomationEngine
from ..services.errors import EngineBusyError
from ..services.live_log import build_log
from ..services.runner import start_in_background
from ..services.metrics import compute_metrics

router = APIRouter(tags=["API"])


def _process_out(process: Process, settings: Settings) -> dict[str, Any]:
    return {
        "id": process.id, "name": process.name, "description": process.description,
        "workflow_file": process.workflow_file, "active": process.active,
        "created_at": process.created_at,
        "workflow_exists": workflow_exists(settings, process.workflow_file),
    }


@router.get("/processes", response_model=list[ProcessOut])
def list_processes(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    processes = db.scalars(select(Process).order_by(Process.id))
    return [_process_out(p, settings) for p in processes]


@router.post("/processes", response_model=ProcessOut, status_code=201)
def create_process(
    payload: ProcessIn, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    process = Process(**payload.model_dump())
    db.add(process)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Já existe um processo com esse nome")
    return _process_out(process, settings)


@router.get("/processes/{process_id}", response_model=ProcessOut)
def get_process(
    process_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    process = find_process(db, process_id)
    if process is None:
        raise HTTPException(status_code=404, detail="Processo não encontrado")
    return _process_out(process, settings)


@router.post("/executions", response_model=ExecutionDetail, status_code=201)
def run_execution(
    payload: RunIn,
    db: Session = Depends(get_db),
    engine: AutomationEngine = Depends(get_engine),
):
    process = find_process(db, payload.process_id)
    if process is None:
        raise HTTPException(status_code=404, detail="Processo não encontrado")
    if not process.active:
        raise HTTPException(status_code=409, detail="Processo inativo")
    try:
        execution = run_from_request(db, engine, process, payload)
    except EngineBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return serialize_execution(execution, with_events=True)


@router.post("/executions/async", status_code=202)
def run_execution_async(
    payload: RunIn,
    request: Request,
    db: Session = Depends(get_db),
    engine: AutomationEngine = Depends(get_engine),
):
    process = find_process(db, payload.process_id)
    if process is None:
        raise HTTPException(status_code=404, detail="Processo não encontrado")
    if not process.active:
        raise HTTPException(status_code=409, detail="Processo inativo")
    input_data, expected = resolve_input(payload)
    try:
        execution_id = start_in_background(
            engine, request.app.state.session_factory, process.id, payload.mode, input_data,
            dataset_label=payload.dataset_label, expected_outcome=expected,
        )
    except EngineBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"execution_id": execution_id}


@router.get("/executions/{execution_id}/log")
def execution_log(execution_id: int, db: Session = Depends(get_db)):
    execution = db.get(Execution, execution_id)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada")
    return build_log(execution)


@router.get("/executions", response_model=list[ExecutionOut])
def list_executions(
    mode: Optional[str] = None,
    status: Optional[str] = None,
    dataset_label: Optional[str] = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    stmt = select(Execution)
    if mode:
        stmt = stmt.where(Execution.mode == mode)
    if status:
        stmt = stmt.where(Execution.status == status.upper())
    if dataset_label:
        stmt = stmt.where(Execution.dataset_label == dataset_label)
    stmt = stmt.order_by(Execution.id.desc()).limit(limit).offset(offset)
    return [serialize_execution(e) for e in db.scalars(stmt)]


@router.get("/executions/{execution_id}", response_model=ExecutionDetail)
def get_execution(execution_id: int, db: Session = Depends(get_db)):
    execution = db.get(Execution, execution_id)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada")
    return serialize_execution(execution, with_events=True)


@router.get("/executions/{execution_id}/events", response_model=list[EventOut])
def list_events(execution_id: int, db: Session = Depends(get_db)):
    if db.get(Execution, execution_id) is None:
        raise HTTPException(status_code=404, detail="Execução não encontrada")
    stmt = select(Event).where(Event.execution_id == execution_id).order_by(Event.step_order, Event.id)
    return [serialize_event(e) for e in db.scalars(stmt)]


@router.get("/metrics")
def get_metrics(
    mode: Optional[str] = None, dataset_label: Optional[str] = None, db: Session = Depends(get_db)
):
    metrics = compute_metrics(db, mode=mode, dataset_label=dataset_label)
    metrics["recent"] = [serialize_execution(e) for e in metrics["recent"]]
    return metrics
