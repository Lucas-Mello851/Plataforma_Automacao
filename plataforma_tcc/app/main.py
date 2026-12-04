"""Cria a aplicação FastAPI (python run.py)."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import Settings
from .database import build_engine, build_session_factory, create_tables
from .models import (
    RESULT_INTERRUPTED,
    STATUS_FAILURE,
    STATUS_RUNNING,
    Execution,
    Process,
    utcnow,
)
from .routes import api, exports, web
from .services.engine import AutomationEngine

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_PROCESS_NAME = "Cadastro de Clientes (Tkinter GUI)"
LEGACY_PROCESS_NAMES = {"Cadastro de clientes (demonstração)": DEFAULT_PROCESS_NAME,
                        "Cadastro no portal web fictício (extensão)": "Cadastro no Portal Web Fictício (extensão)"}
LEGACY_WORKFLOWS = {"cadastro_cliente.json": "fluxo_cadastro_clientes.json",
                    "cadastro_portal_web.json": "fluxo_cadastro_portal_web.json"}
PORTAL_PROCESS_NAME = "Cadastro no Portal Web Fictício (extensão)"


def seed_default_process(db: Session) -> None:
    # banco antigo: renomeia
    for process in db.scalars(select(Process)):
        if process.name in LEGACY_PROCESS_NAMES and LEGACY_PROCESS_NAMES[process.name] != process.name:
            if db.scalar(select(Process.id).where(Process.name == LEGACY_PROCESS_NAMES[process.name])) is None:
                process.name = LEGACY_PROCESS_NAMES[process.name]
        if process.workflow_file in LEGACY_WORKFLOWS:
            process.workflow_file = LEGACY_WORKFLOWS[process.workflow_file]
    db.commit()
    seeds = [
        (DEFAULT_PROCESS_NAME, "Cadastro de cliente (nome, e-mail e documento) na interface Tkinter controlada.",
         "fluxo_cadastro_clientes.json"),
        (PORTAL_PROCESS_NAME, "Extensão: o mesmo cadastro num portal web fictício aberto no navegador.",
         "fluxo_cadastro_portal_web.json"),
    ]
    for name, description, workflow_file in seeds:  # a ordem importa: o processo do artigo é sempre o #1
        if db.scalar(select(Process.id).where(Process.name == name)) is None:
            db.add(Process(name=name, description=description, workflow_file=workflow_file))
            db.commit()


def recover_interrupted(db: Session) -> int:
    result = db.execute(
        update(Execution)
        .where(Execution.status == STATUS_RUNNING)
        .values(
            status=STATUS_FAILURE,
            result_type=RESULT_INTERRUPTED,
            error_message="Execução interrompida: o servidor foi reiniciado antes do término",
            finished_at=utcnow(),
        )
    )
    db.commit()
    return result.rowcount or 0


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_dirs()

    engine = build_engine(settings.database_url)
    create_tables(engine)
    session_factory = build_session_factory(engine)

    with session_factory() as db:
        recover_interrupted(db)
        seed_default_process(db)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        engine.dispose()

    app = FastAPI(
        title="Plataforma de Automação e Monitoramento",
        description="Automação de processos administrativos digitais em interfaces gráficas, "
                    "com telemetria, verificação de saída e dashboard.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.automation = AutomationEngine(settings)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(web.router)
    app.include_router(api.router, prefix="/api")
    app.include_router(exports.router)

    @app.get("/health", tags=["Sistema"])
    def health():
        return {"status": "ok", "version": app.version}

    return app
