"""Esquemas Pydantic."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import Event, Execution


class ProcessIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=2000)
    workflow_file: str = Field(min_length=1, max_length=255)
    active: bool = True

    @field_validator("name", "description", "workflow_file")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("workflow_file")
    @classmethod
    def _json_file(cls, value: str) -> str:
        if "\x00" in value or not value.lower().endswith(".json"):
            raise ValueError("O arquivo de fluxo deve terminar em .json")
        return value


class ProcessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    workflow_file: str
    active: bool
    created_at: datetime
    workflow_exists: bool = False


class RunIn(BaseModel):
    process_id: int
    mode: Literal["simulated", "real"] = "simulated"
    input_data: Optional[dict[str, Any]] = None
    scenario: Literal["normal", "campo_vazio"] = "normal"
    dataset_label: Optional[str] = Field(default=None, max_length=80)
    expected_outcome: Optional[Literal["success", "failure"]] = None

    @field_validator("dataset_label")
    @classmethod
    def _blank_to_none(cls, value: Optional[str]) -> Optional[str]:
        value = (value or "").strip()
        return value or None


class EventOut(BaseModel):
    id: int
    execution_id: int
    timestamp: datetime
    step_order: int
    action: str
    category: str
    status: str
    duration_seconds: float
    details: str


class ExecutionOut(BaseModel):
    id: int
    process_id: int
    process_name: str
    mode: str
    status: str
    result_type: Optional[str]
    dataset_label: Optional[str]
    expected_outcome: str
    matched_expectation: Optional[bool]
    verified: bool
    started_at: datetime
    finished_at: Optional[datetime]
    duration_seconds: Optional[float]
    error_message: Optional[str]
    validation_message: Optional[str]
    evidence_path: Optional[str]
    input_data: dict[str, Any]


class ExecutionDetail(ExecutionOut):
    events: list[EventOut]


def serialize_event(ev: Event) -> dict[str, Any]:
    return {
        "id": ev.id, "execution_id": ev.execution_id, "timestamp": ev.timestamp,
        "step_order": ev.step_order, "action": ev.action, "category": ev.category,
        "status": ev.status, "duration_seconds": ev.duration_seconds, "details": ev.details,
    }


def serialize_execution(ex: Execution, with_events: bool = False) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": ex.id, "process_id": ex.process_id, "process_name": ex.process.name,
        "mode": ex.mode, "status": ex.status, "result_type": ex.result_type,
        "dataset_label": ex.dataset_label, "expected_outcome": ex.expected_outcome,
        "matched_expectation": ex.matched_expectation, "verified": ex.verified,
        "started_at": ex.started_at, "finished_at": ex.finished_at,
        "duration_seconds": ex.duration_seconds, "error_message": ex.error_message,
        "validation_message": ex.validation_message, "evidence_path": ex.evidence_path,
        "input_data": ex.input_dict,
    }
    if with_events:
        data["events"] = [serialize_event(e) for e in ex.events]
    return data
