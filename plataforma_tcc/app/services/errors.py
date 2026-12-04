"""Erros do motor (cada um tem um result_type)."""
from __future__ import annotations

from ..models import (
    RESULT_STEP,
    RESULT_UNEXPECTED,
    RESULT_VERIFICATION,
    RESULT_WORKFLOW,
)


class AutomationError(Exception):
    result_type = RESULT_UNEXPECTED


class WorkflowError(AutomationError):
    result_type = RESULT_WORKFLOW


class StepError(AutomationError):
    result_type = RESULT_STEP


class VerificationError(AutomationError):
    result_type = RESULT_VERIFICATION


class UnexpectedStepError(AutomationError):
    result_type = RESULT_UNEXPECTED


class EngineBusyError(Exception):
    """Já tem execução real rodando."""
