"""Exporta o histórico em CSV (RF07)."""
from __future__ import annotations

import csv
import io
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Event, Execution

EXECUTION_COLUMNS = [
    "id", "process", "mode", "status", "result_type", "dataset_label", "expected_outcome",
    "verified", "started_at", "finished_at", "duration_seconds", "error_message",
    "validation_message", "evidence_path", "input_data",
]
EVENT_COLUMNS = [
    "id", "execution_id", "timestamp", "step_order", "action", "category",
    "status", "duration_seconds", "details",
]


def csv_safe(value: Any) -> Any:
    """Evita fórmula em planilha."""
    if isinstance(value, str) and value and value[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _to_csv(columns: list[str], rows: list[list[Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([csv_safe("" if v is None else v) for v in row])
    return buffer.getvalue()


def executions_csv(db: Session, dataset_label: Optional[str] = None) -> str:
    stmt = select(Execution).order_by(Execution.id)
    if dataset_label:
        stmt = stmt.where(Execution.dataset_label == dataset_label)
    rows = [
        [
            e.id, e.process.name, e.mode, e.status, e.result_type, e.dataset_label,
            e.expected_outcome, e.verified, e.started_at.isoformat() if e.started_at else "",
            e.finished_at.isoformat() if e.finished_at else "", e.duration_seconds,
            e.error_message, e.validation_message, e.evidence_path, e.input_data,
        ]
        for e in db.scalars(stmt)
    ]
    return _to_csv(EXECUTION_COLUMNS, rows)


def events_csv(db: Session, dataset_label: Optional[str] = None) -> str:
    stmt = select(Event).join(Execution).order_by(Event.execution_id, Event.step_order, Event.id)
    if dataset_label:
        stmt = stmt.where(Execution.dataset_label == dataset_label)
    rows = [
        [
            ev.id, ev.execution_id, ev.timestamp.isoformat() if ev.timestamp else "", ev.step_order,
            ev.action, ev.category, ev.status, ev.duration_seconds, ev.details,
        ]
        for ev in db.scalars(stmt)
    ]
    return _to_csv(EVENT_COLUMNS, rows)
