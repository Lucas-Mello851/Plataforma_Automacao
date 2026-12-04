"""Páginas HTML."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import Settings
from ..deps import find_process, get_db, get_engine, get_settings, run_from_request, workflow_exists
from ..models import Execution, Process
from ..schemas import ProcessIn, RunIn
from ..services.engine import AutomationEngine
from ..services.errors import EngineBusyError
from ..services.live_log import build_log
from ..services.metrics import compute_metrics

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
PAGE_SIZE = 25

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

_STATUS = {"SUCCESS": "Sucesso", "FAILURE": "Falha", "RUNNING": "Em execução"}
_MODE = {"simulated": "Simulado", "real": "Real"}


def _dt(value) -> str:
    return value.strftime("%d/%m/%Y %H:%M:%S") if value else "—"


def _secs(value) -> str:
    return "—" if value is None else f"{value:.3f}".replace(".", ",") + " s"


def _rate(value) -> str:
    return f"{value:.1f}".replace(".", ",") + "%"


def _stamp(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else "—"


templates.env.filters.update(
    dt=_dt,
    stamp=_stamp,
    secs=_secs,
    rate=_rate,
    status_label=lambda v: _STATUS.get(v, v),
    mode_label=lambda v: _MODE.get(v, v),
)

router = APIRouter(include_in_schema=False)


def _redirect(path: str, message: str, kind: str = "info") -> RedirectResponse:
    return RedirectResponse(f"{path}?{urlencode({'msg': message, 'kind': kind})}", status_code=303)


def _render(request: Request, name: str, context: dict[str, Any], status_code: int = 200) -> HTMLResponse:
    context.setdefault("msg", request.query_params.get("msg"))
    context.setdefault("kind", request.query_params.get("kind", "info"))
    return templates.TemplateResponse(request, name, context, status_code=status_code)


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    metrics = compute_metrics(db)
    recent = metrics["recent"]
    chart = [e for e in reversed(recent) if e.duration_seconds is not None]
    max_duration = max([e.duration_seconds for e in chart] or [0]) or 1
    return _render(
        request, "dashboard.html",
        {"metrics": metrics, "recent": recent, "chart": chart, "max_duration": max_duration},
    )


@router.get("/processes", response_class=HTMLResponse)
def processes_page(
    request: Request, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)
):
    rows = []
    for process in db.scalars(select(Process).order_by(Process.id)):
        count = db.scalar(select(func.count(Execution.id)).where(Execution.process_id == process.id))
        rows.append({
            "process": process,
            "executions": count or 0,
            "exists": workflow_exists(settings, process.workflow_file),
        })
    last = db.scalar(select(Execution).order_by(Execution.id.desc()))
    return _render(
        request, "processes.html",
        {"rows": rows, "log": build_log(last) if last is not None else None},
    )


@router.post("/processes")
def create_process_form(
    name: str = Form(""),
    description: str = Form(""),
    workflow_file: str = Form(""),
    db: Session = Depends(get_db),
):
    try:
        payload = ProcessIn(name=name, description=description, workflow_file=workflow_file)
    except ValidationError as exc:
        first = exc.errors()[0]
        return _redirect("/processes", f"Dados inválidos ({first['loc'][-1]}): {first['msg']}", "erro")
    db.add(Process(**payload.model_dump()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return _redirect("/processes", "Já existe um processo com esse nome.", "erro")
    return _redirect("/processes", "Processo cadastrado.", "ok")


@router.get("/executions", response_class=HTMLResponse)
def executions_page(
    request: Request,
    mode: Optional[str] = None,
    status: Optional[str] = None,
    dataset_label: Optional[str] = None,
    page: int = 1,
    db: Session = Depends(get_db),
):
    page = max(page, 1)
    stmt = select(Execution)
    count_stmt = select(func.count(Execution.id))
    for column, value in ((Execution.mode, mode), (Execution.status, status), (Execution.dataset_label, dataset_label)):
        if value:
            stmt = stmt.where(column == value)
            count_stmt = count_stmt.where(column == value)
    total = db.scalar(count_stmt) or 0
    pages = max((total + PAGE_SIZE - 1) // PAGE_SIZE, 1)
    page = min(page, pages)
    items = list(
        db.scalars(stmt.order_by(Execution.id.desc()).limit(PAGE_SIZE).offset((page - 1) * PAGE_SIZE))
    )
    labels = [
        v for v in db.scalars(
            select(Execution.dataset_label).where(Execution.dataset_label.is_not(None)).distinct()
        )
    ]
    base_query = {k: v for k, v in (("mode", mode), ("status", status), ("dataset_label", dataset_label)) if v}
    return _render(
        request, "executions.html",
        {
            "items": items, "total": total, "page": page, "pages": pages, "labels": labels,
            "filters": {"mode": mode or "", "status": status or "", "dataset_label": dataset_label or ""},
            "query": urlencode(base_query),
        },
    )


@router.get("/executions/{execution_id}", response_class=HTMLResponse)
def execution_detail(request: Request, execution_id: int, db: Session = Depends(get_db)):
    execution = db.get(Execution, execution_id)
    if execution is None:
        return _render(
            request, "message.html",
            {"title": "Execução não encontrada", "text": f"Não existe a execução #{execution_id}."},
            status_code=404,
        )
    return _render(request, "execution_detail.html", {"e": execution})


@router.post("/executions/run")
def run_form(
    process_id: int = Form(...),
    mode: str = Form("simulated"),
    scenario: str = Form("normal"),
    dataset_label: str = Form(""),
    db: Session = Depends(get_db),
    engine: AutomationEngine = Depends(get_engine),
):
    try:
        payload = RunIn(process_id=process_id, mode=mode, scenario=scenario, dataset_label=dataset_label)
    except ValidationError as exc:
        first = exc.errors()[0]
        return _redirect("/", f"Dados inválidos ({first['loc'][-1]}): {first['msg']}", "erro")
    process = find_process(db, payload.process_id)
    if process is None:
        return _redirect("/", "Processo não encontrado.", "erro")
    if not process.active:
        return _redirect("/", "Esse processo está inativo.", "erro")
    try:
        execution = run_from_request(db, engine, process, payload)
    except EngineBusyError as exc:
        return _redirect("/", str(exc), "erro")
    return RedirectResponse(f"/executions/{execution.id}", status_code=303)
