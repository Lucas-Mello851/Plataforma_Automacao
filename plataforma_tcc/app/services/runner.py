"""Execução em segundo plano (thread)."""
from __future__ import annotations

import queue
import threading
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..models import Process
from .engine import AutomationEngine

START_TIMEOUT = 15.0


def start_in_background(
    engine: AutomationEngine,
    session_factory: "sessionmaker[Session]",
    process_id: int,
    mode: str,
    input_data: dict[str, Any],
    dataset_label: Optional[str] = None,
    expected_outcome: str = "success",
) -> int:
    box: "queue.Queue[tuple[str, Any]]" = queue.Queue()

    def work() -> None:
        try:
            with session_factory() as db:
                process = db.scalar(select(Process).where(Process.id == process_id))
                engine.run(
                    db, process, mode, input_data,
                    dataset_label=dataset_label,
                    expected_outcome=expected_outcome,
                    on_start=lambda execution_id: box.put(("id", execution_id)),
                )
        except Exception as exc:
            box.put(("error", exc))

    threading.Thread(target=work, name="execucao-em-segundo-plano", daemon=True).start()
    try:
        kind, value = box.get(timeout=START_TIMEOUT)
    except queue.Empty:
        raise TimeoutError("A execução não iniciou a tempo")
    if kind == "error":
        raise value
    return value
