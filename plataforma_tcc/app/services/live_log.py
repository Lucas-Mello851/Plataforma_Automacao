"""Registro em tempo real (Figura 4): uma linha por etapa."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..models import STATUS_FAILURE, STATUS_RUNNING, STATUS_SUCCESS, Execution

FIELD_LABELS = {"nome": "Nome", "email": "E-mail", "documento": "Documento"}


def _field(name: str) -> str:
    return FIELD_LABELS.get(name, name.capitalize())


def _interface_name(execution: Execution) -> str:
    evidence = Path(execution.evidence_path or "").name
    if execution.mode == "simulated":
        return "Abrindo interface gráfica (modo simulado)"
    if "portal" in evidence:
        return "Abrindo portal web no navegador"
    return "Abrindo interface gráfica Tkinter"


def build_log(execution: Execution) -> dict[str, Any]:
    lines: list[dict[str, str]] = []
    evidence = Path(execution.evidence_path).name if execution.evidence_path else "arquivo de saída"
    typed = {}
    for event in execution.events:
        action, ok = event.action, event.status == STATUS_SUCCESS
        if action == "load_workflow":
            label = "Carregando fluxo JSON"
        elif action == "open_app":
            label = _interface_name(execution)
        elif action == "type_field":
            field = event.details.split("'")[1] if "'" in event.details else ""
            label = f"Preenchendo campo {_field(field)}" if field else "Preenchendo campo"
            typed[event.step_order] = label
        elif action == "confirm":
            label = "Confirmando registro"
        elif action == "verify_output":
            label = f"Validando {evidence}"
        elif ok:
            continue  # espera e foco ficam fora
        else:
            label = f"Etapa {action}"
        if ok:
            lines.append({"text": label, "state": "ok", "tag": "OK"})
        else:
            lines.append({"text": f"{label} - FALHA: {event.details}", "state": "fail", "tag": "FALHA"})

    if execution.status == STATUS_SUCCESS and execution.verified:
        lines = [ln for ln in lines if not ln["text"].startswith(("Confirmando registro", "Validando "))]
        seconds = f"{execution.duration_seconds:.2f}" if execution.duration_seconds is not None else "—"
        lines.append({
            "text": f"Confirmando registro e validando {evidence} - VERIFIED ({seconds}s)",
            "state": "ok", "tag": "VERIFIED",
        })
    elif execution.status == STATUS_FAILURE and not any(ln["state"] == "fail" for ln in lines):
        lines.append({"text": f"Execução encerrada com falha: {execution.error_message or ''}",
                      "state": "fail", "tag": "FALHA"})

    return {
        "execution_id": execution.id,
        "status": execution.status,
        "running": execution.status == STATUS_RUNNING,
        "verified": execution.verified,
        "result_type": execution.result_type,
        "duration_seconds": execution.duration_seconds,
        "error_message": execution.error_message,
        "lines": [{"n": i, **ln} for i, ln in enumerate(lines, start=1)],
    }
