"""Conferência da saída gravada (RF05), trocável."""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from .csv_store import read_rows
from .errors import VerificationError


class OutputVerifier(ABC):
    @abstractmethod
    def snapshot(self, evidence: Path) -> int:
        """Estado antes da execução."""

    @abstractmethod
    def verify(
        self,
        evidence: Path,
        fields: list[str],
        input_data: dict[str, Any],
        baseline: int,
        timeout: float,
    ) -> str:
        """Compara a saída com a entrada."""


def field_value(input_data: dict[str, Any], field: str) -> str:
    value = input_data.get(field)
    return "" if value is None else str(value).strip()


class CsvOutputVerifier(OutputVerifier):
    def snapshot(self, evidence: Path) -> int:
        return len(read_rows(evidence))

    def verify(self, evidence, fields, input_data, baseline, timeout):
        path = Path(evidence)
        deadline = time.monotonic() + timeout
        last_problem = f"Nenhum registro novo em {path.name} após a confirmação"

        while True:
            rows = read_rows(path)
            new_rows = len(rows) - baseline
            if new_rows < 0:
                raise VerificationError(f"O arquivo {path.name} perdeu registros durante a execução")
            if new_rows > 1:
                raise VerificationError(
                    f"{new_rows} registros novos em {path.name}; esperado exatamente 1 (possível duplicidade)"
                )
            if new_rows == 1:
                saved = rows[-1]
                diverging = [
                    f for f in fields
                    if (saved.get(f) or "").strip() != field_value(input_data, f)
                ]
                if not diverging:
                    return f"Registro {len(rows)} de {path.name} confere com a entrada ({', '.join(fields)})"
                last_problem = "Registro persistido diverge da entrada nos campos: " + ", ".join(diverging)
            if time.monotonic() >= deadline:
                raise VerificationError(last_problem)
            time.sleep(0.1)
