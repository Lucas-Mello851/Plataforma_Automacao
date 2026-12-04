"""Modelos: Process, Execution e Event."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

STATUS_RUNNING = "RUNNING"
STATUS_SUCCESS = "SUCCESS"
STATUS_FAILURE = "FAILURE"

RESULT_VERIFIED = "VERIFIED_SUCCESS"
RESULT_WORKFLOW = "FAILURE_WORKFLOW"
RESULT_STEP = "FAILURE_STEP"
RESULT_VERIFICATION = "FAILURE_VERIFICATION"
RESULT_UNEXPECTED = "FAILURE_UNEXPECTED"
RESULT_INTERRUPTED = "FAILURE_INTERRUPTED"

MODES = ("simulated", "real")
EXPECTED_OUTCOMES = ("success", "failure")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Process(Base):
    __tablename__ = "processes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    workflow_file: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    executions: Mapped[list["Execution"]] = relationship(
        back_populates="process", cascade="all, delete-orphan"
    )


class Execution(Base):
    __tablename__ = "executions"

    id: Mapped[int] = mapped_column(primary_key=True)
    process_id: Mapped[int] = mapped_column(ForeignKey("processes.id"), index=True)
    mode: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default=STATUS_RUNNING, index=True)
    result_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    dataset_label: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)
    expected_outcome: Mapped[str] = mapped_column(String(20), default="success")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    validation_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    input_data: Mapped[str] = mapped_column(Text, default="{}")

    process: Mapped[Process] = relationship(back_populates="executions")
    events: Mapped[list["Event"]] = relationship(
        back_populates="execution",
        cascade="all, delete-orphan",
        order_by="Event.step_order, Event.id",
    )

    @property
    def input_dict(self) -> dict:
        try:
            value = json.loads(self.input_data or "{}")
        except json.JSONDecodeError:
            return {}
        return value if isinstance(value, dict) else {}

    @property
    def matched_expectation(self) -> Optional[bool]:
        if self.status == STATUS_RUNNING:
            return None
        if self.status == STATUS_SUCCESS:
            return self.expected_outcome == "success"
        return self.expected_outcome == "failure"


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    execution_id: Mapped[int] = mapped_column(ForeignKey("executions.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    step_order: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(60))
    category: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    details: Mapped[str] = mapped_column(Text, default="")

    execution: Mapped[Execution] = relationship(back_populates="events")
