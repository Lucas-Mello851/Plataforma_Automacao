"""Motor: roda o fluxo, grava eventos e só dá sucesso se o CSV conferir (Figura 2)."""
from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from ..config import Settings
from ..models import (
    EXPECTED_OUTCOMES,
    MODES,
    RESULT_INTERRUPTED,
    RESULT_UNEXPECTED,
    RESULT_VERIFIED,
    STATUS_FAILURE,
    STATUS_RUNNING,
    STATUS_SUCCESS,
    Event,
    Execution,
    Process,
    utcnow,
)
from .drivers import BaseDriver, BrowserDriver, RealDriver, SimulatedDriver
from .errors import (
    AutomationError,
    EngineBusyError,
    StepError,
    UnexpectedStepError,
)
from .verifier import CsvOutputVerifier, OutputVerifier, field_value
from .workflow import CAT_LOAD, CAT_VALIDATE, Step, Workflow, load_workflow

MAX_DETAILS = 2000


@dataclass
class _RunContext:
    workflow: Workflow
    input_data: dict[str, Any]
    driver: BaseDriver
    baseline_rows: int
    verified: bool = False
    validation_message: str = ""


class AutomationEngine:
    def __init__(
        self,
        settings: Settings,
        driver_factory: Optional[Callable[[str, list[str]], BaseDriver]] = None,
        verifier: Optional[OutputVerifier] = None,
    ):
        self.settings = settings
        # verificador trocável (seção 5)
        self.verifier: OutputVerifier = verifier or CsvOutputVerifier()
        self._driver_factory = driver_factory or self._default_driver
        # uma tela só: real não se sobrepõe
        self._real_lock = threading.Lock()

    def run(
        self,
        db: Session,
        process: Process,
        mode: str,
        input_data: dict[str, Any],
        dataset_label: Optional[str] = None,
        expected_outcome: str = "success",
        on_start: Optional[Callable[[int], None]] = None,
    ) -> Execution:
        if mode not in MODES:
            raise ValueError(f"Modo inválido: {mode!r}")
        if expected_outcome not in EXPECTED_OUTCOMES:
            raise ValueError(f"Resultado esperado inválido: {expected_outcome!r}")

        locked = False
        if mode == "real":
            if not self._real_lock.acquire(blocking=False):
                raise EngineBusyError("Já existe uma execução real em andamento")
            locked = True
        try:
            return self._run(db, process, mode, input_data, dataset_label, expected_outcome, on_start)
        finally:
            if locked:
                self._real_lock.release()

    def _make_driver(self, mode: str, workflow: Workflow) -> BaseDriver:
        if self._driver_factory == self._default_driver:
            return self._default_driver(mode, workflow.fields, workflow.target)
        return self._driver_factory(mode, workflow.fields)

    def _default_driver(self, mode: str, fields: list[str], target: str = "tkinter") -> BaseDriver:
        if mode == "real":
            if target == "web_portal":
                return BrowserDriver(self.settings.web_output_csv, self.settings, fields)
            return RealDriver(self.settings.real_output_csv, self.settings, fields)
        return SimulatedDriver(self.settings.simulated_output_csv, fields)

    def _run(
        self,
        db: Session,
        process: Process,
        mode: str,
        input_data: dict[str, Any],
        dataset_label: Optional[str],
        expected_outcome: str,
        on_start: Optional[Callable[[int], None]] = None,
    ) -> Execution:
        execution = Execution(
            process_id=process.id,
            mode=mode,
            status=STATUS_RUNNING,
            dataset_label=dataset_label,
            expected_outcome=expected_outcome,
            input_data=json.dumps(input_data, ensure_ascii=False, default=str),
            started_at=utcnow(),
        )
        db.add(execution)
        db.commit()
        if on_start is not None:
            on_start(execution.id)

        started = time.perf_counter()
        driver: Optional[BaseDriver] = None
        order = 0
        try:
            # 1) fluxo
            order += 1
            t0 = time.perf_counter()
            try:
                workflow = load_workflow(self.settings.workflows_dir, process.workflow_file)
            except AutomationError as exc:
                self._record(db, execution, order, "load_workflow", CAT_LOAD, STATUS_FAILURE, t0, str(exc))
                raise
            self._record(
                db, execution, order, "load_workflow", CAT_LOAD, STATUS_SUCCESS, t0,
                f"Fluxo '{workflow.name}' carregado com {len(workflow.steps)} etapas",
            )

            # 2) driver e linha de base
            driver = self._make_driver(mode, workflow)
            execution.evidence_path = str(driver.output_csv)
            ctx = _RunContext(
                workflow=workflow,
                input_data=input_data,
                driver=driver,
                baseline_rows=self.verifier.snapshot(driver.output_csv),
            )

            # 3) etapas
            for step in workflow.steps:
                order += 1
                self._run_step(db, execution, order, step, ctx)

            # 4) sem verificação não há sucesso
            if not ctx.verified:
                order += 1
                self._run_step(
                    db, execution, order,
                    Step(order=order, action="verify_output", category=CAT_VALIDATE, params={}),
                    ctx, note=" (verificação final imposta pelo motor)",
                )

            execution.status = STATUS_SUCCESS
            execution.result_type = RESULT_VERIFIED
            execution.verified = True
            execution.validation_message = ctx.validation_message
        except AutomationError as exc:
            execution.status = STATUS_FAILURE
            execution.result_type = exc.result_type
            execution.error_message = str(exc)
        except Exception as exc:  # última defesa
            execution.status = STATUS_FAILURE
            execution.result_type = RESULT_UNEXPECTED
            execution.error_message = f"{type(exc).__name__}: {exc}"
        finally:
            if driver is not None:
                try:
                    driver.close()
                except Exception as exc:  # fechar a tela não esconde o resultado
                    if not execution.error_message and execution.status == STATUS_FAILURE:
                        execution.error_message = f"Falha ao fechar a interface: {exc}"
            if execution.status == STATUS_RUNNING:
                execution.status = STATUS_FAILURE
                execution.result_type = RESULT_INTERRUPTED
                execution.error_message = "Execução interrompida antes de terminar"
            execution.finished_at = utcnow()
            execution.duration_seconds = round(time.perf_counter() - started, 4)
            db.commit()
        return execution

    def _run_step(
        self, db: Session, execution: Execution, order: int, step: Step, ctx: _RunContext, note: str = ""
    ) -> None:
        t0 = time.perf_counter()
        try:
            details = self._execute_step(step, ctx)
        except AutomationError as exc:
            self._record(db, execution, order, step.action, step.category, STATUS_FAILURE, t0, str(exc))
            raise
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            self._record(db, execution, order, step.action, step.category, STATUS_FAILURE, t0, message)
            raise UnexpectedStepError(message) from exc
        self._record(db, execution, order, step.action, step.category, STATUS_SUCCESS, t0, details + note)

    def _execute_step(self, step: Step, ctx: _RunContext) -> str:
        action, params, driver = step.action, step.params, ctx.driver
        if action == "open_app":
            return driver.open_app()
        if action == "wait":
            return driver.wait(float(params["seconds"]))
        if action == "focus_field":
            return driver.focus_field(params["field"])
        if action == "type_field":
            field = params["field"]
            value = field_value(ctx.input_data, field)
            if not value:
                raise StepError(f"Campo obrigatório vazio: {field}")
            return driver.type_text(field, value)
        if action == "press_key":
            return driver.press_key(params["key"])
        if action == "confirm":
            return driver.confirm()
        if action == "verify_output":
            return self._verify_output(ctx, params.get("timeout"), driver.mode)
        raise StepError(f"Ação sem implementação: {action}")  # pragma: no cover

    def _verify_output(self, ctx: _RunContext, timeout: Optional[float], mode: str) -> str:
        limit = self.settings.verify_timeout_real if mode == "real" else self.settings.verify_timeout_simulated
        if timeout:
            limit = float(timeout) if mode == "real" else min(float(timeout), limit)
        message = self.verifier.verify(
            ctx.driver.output_csv, ctx.workflow.fields, ctx.input_data, ctx.baseline_rows, limit
        )
        ctx.verified = True
        ctx.validation_message = message
        return message

    @staticmethod
    def _record(
        db: Session, execution: Execution, order: int, action: str, category: str,
        status: str, t0: float, details: str,
    ) -> None:
        db.add(
            Event(
                execution_id=execution.id,
                timestamp=utcnow(),
                step_order=order,
                action=action,
                category=category,
                status=status,
                duration_seconds=round(time.perf_counter() - t0, 4),
                details=(details or "")[:MAX_DETAILS],
            )
        )
        db.commit()
