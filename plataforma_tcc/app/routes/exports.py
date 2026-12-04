"""Exporta o histórico em CSV."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..deps import get_db
from ..services.exporter import events_csv, executions_csv

router = APIRouter(prefix="/export", tags=["Exportação"])


def _csv_response(content: str, filename: str) -> Response:
    return Response(
        content="﻿" + content,  # BOM: o Excel abre os acentos
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/executions.csv")
def export_executions(dataset_label: Optional[str] = None, db: Session = Depends(get_db)):
    return _csv_response(executions_csv(db, dataset_label), "execucoes.csv")


@router.get("/events.csv")
def export_events(dataset_label: Optional[str] = None, db: Session = Depends(get_db)):
    return _csv_response(events_csv(db, dataset_label), "eventos.csv")
