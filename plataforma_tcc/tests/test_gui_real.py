"""Teste com a tela Tkinter real. Rodar: pytest -m gui"""
import os
import sys

import pytest

from tests.conftest import run_api

pytestmark = pytest.mark.gui


@pytest.mark.skipif(sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
                    reason="sem ambiente gráfico")
def test_execucao_real_grava_e_verifica_csv(client, settings):
    ex = run_api(client, 1, mode="real", dataset_label="gui")
    assert ex["status"] == "SUCCESS", ex["error_message"]
    assert ex["verified"] is True
    rows = settings.real_output_csv.read_text(encoding="utf-8").strip().splitlines()
    assert len(rows) == 2
