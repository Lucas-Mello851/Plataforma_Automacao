"""Figuras 4 e 5, painel em tempo real e verificador."""
import time
from pathlib import Path

from sqlalchemy import select

from app.main import DEFAULT_PROCESS_NAME, PORTAL_PROCESS_NAME, seed_default_process
from app.models import Process
from app.services.errors import VerificationError
from app.services.verifier import OutputVerifier
from tests.conftest import run_api

PROCESS = 1


def _wait_log(client, execution_id: int, timeout: float = 15.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = client.get(f"/api/executions/{execution_id}/log").json()
        if not data["running"]:
            return data
        time.sleep(0.05)
    raise AssertionError("a execução não terminou a tempo")


def test_pagina_de_processos_como_na_figura_4(client):
    html = client.get("/processes").text
    assert "Gestão de Processos" in html
    assert "Processos Cadastrados" in html
    assert "Arquivo JSON de Fluxo" in html
    assert DEFAULT_PROCESS_NAME in html and "fluxo_cadastro_clientes.json" in html
    assert html.count("Executar Simulação") >= 2 and html.count("Executar Modo Real") >= 2
    assert "Registro de Execução em Tempo Real" in html


def test_painel_em_tempo_real_apos_execucao_simulada(client):
    ex = run_api(client, PROCESS)
    log = client.get(f"/api/executions/{ex['id']}/log").json()
    assert log["status"] == "SUCCESS" and log["verified"] is True and log["running"] is False
    texts = [ln["text"] for ln in log["lines"]]
    assert texts[0] == "Carregando fluxo JSON"
    assert "Preenchendo campo Nome" in texts and "Preenchendo campo E-mail" in texts
    assert "Preenchendo campo Documento" in texts
    assert texts[-1].startswith("Confirmando registro e validando cadastros_simulado.csv - VERIFIED (")
    assert [ln["n"] for ln in log["lines"]] == list(range(1, len(texts) + 1))
    assert "Confirmando registro e validando" in client.get("/processes").text


def test_painel_mostra_a_etapa_que_falhou(client):
    ex = run_api(client, PROCESS, scenario="campo_vazio")
    log = client.get(f"/api/executions/{ex['id']}/log").json()
    assert log["status"] == "FAILURE" and log["verified"] is False
    assert log["lines"][-1]["state"] == "fail"
    assert "Campo obrigatório vazio: documento" in log["lines"][-1]["text"]


def test_execucao_em_segundo_plano_e_acompanhamento(client):
    resp = client.post("/api/executions/async", json={"process_id": PROCESS, "mode": "simulated"})
    assert resp.status_code == 202
    log = _wait_log(client, resp.json()["execution_id"])
    assert log["status"] == "SUCCESS" and log["verified"] is True


def test_segundo_plano_erros_de_entrada(client):
    assert client.post("/api/executions/async", json={"process_id": 99}).status_code == 404
    assert client.get("/api/executions/99/log").status_code == 404
    client.app.state.automation._real_lock.acquire()
    try:
        busy = client.post("/api/executions/async", json={"process_id": PROCESS, "mode": "real"})
    finally:
        client.app.state.automation._real_lock.release()
    assert busy.status_code == 409


def test_dashboard_como_na_figura_5(client):
    for _ in range(3):
        run_api(client, PROCESS)
    run_api(client, PROCESS, scenario="campo_vazio")
    html = client.get("/").text
    assert "Dashboard Analítico — Monitoramento de Execuções" in html
    assert "Ex-1" in html and "hb-fill" in html
    assert "Verificado (Sim/Não)" in html and "SUCCESS" in html and "FAILURE" in html
    assert "Falhas: 1" in html


def test_verificador_e_substituivel(settings):
    from fastapi.testclient import TestClient
    from app.main import create_app

    class VerificadorQueRecusa(OutputVerifier):
        def snapshot(self, evidence: Path) -> int:
            return 0

        def verify(self, evidence, fields, input_data, baseline, timeout):
            raise VerificationError("API do sistema corporativo não confirmou o protocolo")

    with TestClient(create_app(settings)) as client:
        client.app.state.automation.verifier = VerificadorQueRecusa()
        ex = run_api(client, PROCESS)
    assert ex["status"] == "FAILURE"
    assert ex["result_type"] == "FAILURE_VERIFICATION"
    assert "protocolo" in ex["error_message"]
    assert ex["verified"] is False


def test_bancos_antigos_sao_renomeados_sem_duplicar(client):
    factory = client.app.state.session_factory
    with factory() as db:
        first = db.get(Process, 1)
        first.name, first.workflow_file = "Cadastro de clientes (demonstração)", "cadastro_cliente.json"
        db.commit()
        seed_default_process(db)
        names = [p.name for p in db.scalars(select(Process).order_by(Process.id))]
        assert names == [DEFAULT_PROCESS_NAME, PORTAL_PROCESS_NAME]
        assert db.get(Process, 1).workflow_file == "fluxo_cadastro_clientes.json"
