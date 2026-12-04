"""Indicadores e recomendação por regras (sem IA)."""
from __future__ import annotations

import statistics
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import STATUS_FAILURE, STATUS_RUNNING, STATUS_SUCCESS, Execution


def _rate(part: int, total: int) -> float:
    return round(part / total * 100, 1) if total else 0.0


def duration_stats(durations: list[float]) -> dict[str, Optional[float]]:
    if not durations:
        return {"mean": None, "median": None, "min": None, "max": None, "pstdev": None}
    return {
        "mean": round(statistics.fmean(durations), 3),
        "median": round(statistics.median(durations), 3),
        "min": round(min(durations), 3),
        "max": round(max(durations), 3),
        "pstdev": round(statistics.pstdev(durations), 3),
    }


def compute_metrics(
    db: Session, mode: Optional[str] = None, dataset_label: Optional[str] = None
) -> dict[str, Any]:
    stmt = select(Execution)
    if mode:
        stmt = stmt.where(Execution.mode == mode)
    if dataset_label:
        stmt = stmt.where(Execution.dataset_label == dataset_label)
    executions = list(db.scalars(stmt.order_by(Execution.started_at.desc(), Execution.id.desc())))

    finished = [e for e in executions if e.status != STATUS_RUNNING]
    total = len(finished)
    successes = sum(1 for e in finished if e.status == STATUS_SUCCESS)
    failures = sum(1 for e in finished if e.status == STATUS_FAILURE)
    verified = sum(1 for e in finished if e.verified)
    expected_met = sum(1 for e in finished if e.matched_expectation)
    durations = [e.duration_seconds for e in finished if e.duration_seconds is not None]
    stats = duration_stats(durations)

    metrics: dict[str, Any] = {
        "total": total,
        "running": len(executions) - total,
        "success": successes,
        "failure": failures,
        "verified": verified,
        "success_rate": _rate(successes, total),
        "verification_rate": _rate(verified, total),
        "expected_rate": _rate(expected_met, total),
        "avg_duration": stats["mean"],
        "duration": stats,
        "by_mode": {
            "simulated": sum(1 for e in finished if e.mode == "simulated"),
            "real": sum(1 for e in finished if e.mode == "real"),
        },
        "recent": executions[:10],
    }
    metrics["recommendation"] = build_recommendation(metrics)
    return metrics


def build_recommendation(m: dict[str, Any]) -> str:
    total = m["total"]
    if total == 0:
        return ("Nenhuma execução registrada. Rode o processo em modo simulado para validar o fluxo "
                "e, em seguida, em modo real.")
    failure_rate = _rate(m["failure"], total)
    if failure_rate >= 30:
        return (f"Taxa de falha de {failure_rate:g}%. Abra a última execução com falha, veja em qual "
                "etapa ela parou e confira o fluxo JSON e o foco da janela.")
    if m["success"] > m["verified"]:
        return "Há execuções concluídas sem verificação da saída. Revise a etapa de validação."
    if m["by_mode"]["real"] == 0:
        return "Só há execuções simuladas. Execute o modo real para validar a interação com a interface."
    if m["failure"] > 0:
        return (f"{m['failure']} falha(s) registrada(s). Verifique se foram cenários de falha controlada "
                "ou se indicam instabilidade da interface.")
    return ("Estabilidade temporal confirmada no lote experimental; nenhuma falha de validação "
            "registrada no modo real.")
