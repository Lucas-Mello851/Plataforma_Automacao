"""Testes extras: web, API, segurança e verificação."""
import threading

import pytest
from sqlalchemy import select

from app.models import Execution
from app.services.drivers import SimulatedDriver
from app.services.engine import AutomationEngine
from app.services.errors import EngineBusyError
from app.services.workflow import parse_workflow
from app.main import recover_interrupted
from tests.conftest import run_api


def test_paginas_html(client):
    run_api(client, 1)
    for url in ("/processes", "/executions", "/executions/1", "/executions?mode=simulated&status=SUCCESS&page=9"):
        resp = client.get(url)
        assert resp.status_code == 200, url
    assert "Verificação" in client.get("/executions/1").text
    assert client.get("/executions/999").status_code == 404


def test_formulario_executar_e_cadastrar(client):
    resp = client.post("/executions/run", data={"process_id": 1, "mode": "simulated", "scenario": "normal",
                                                "dataset_label": "web"}, follow_redirects=False)
    assert resp.status_code == 303 and resp.headers["location"].startswith("/executions/")
    resp = client.post("/executions/run", data={"process_id": 99, "mode": "simulated"}, follow_redirects=True)
    assert "Processo não encontrado" in resp.text
    resp = client.post("/executions/run", data={"process_id": 1, "mode": "xyz"}, follow_redirects=True)
    assert "inválidos" in resp.text

    ok = client.post("/processes", data={"name": "Novo processo", "workflow_file": "x.json"}, follow_redirects=True)
    assert "Processo cadastrado" in ok.text
    dup = client.post("/processes", data={"name": "Novo processo", "workflow_file": "x.json"}, follow_redirects=True)
    assert "Já existe" in dup.text
    bad = client.post("/processes", data={"name": "ab", "workflow_file": "x.txt"}, follow_redirects=True)
    assert "inválidos" in bad.text


def test_api_erros_e_listagens(client):
    assert client.get("/api/processes/99").status_code == 404
    assert client.get("/api/executions/99").status_code == 404
    assert client.get("/api/executions/99/events").status_code == 404
    assert client.post("/api/executions", json={"process_id": 99}).status_code == 404
    assert client.post("/api/executions", json={"process_id": 1, "mode": "xyz"}).status_code == 422
    assert client.post("/api/processes", json={"name": "x", "workflow_file": "a.json"}).status_code == 422
    assert client.post("/api/processes", json={"name": "Abc", "workflow_file": "a.txt"}).status_code == 422
    body = {"name": "Duplicado", "workflow_file": "a.json"}
    assert client.post("/api/processes", json=body).status_code == 201
    assert client.post("/api/processes", json=body).status_code == 409
    assert client.get("/api/processes/1").json()["workflow_exists"] is True

    run_api(client, 1, dataset_label="a")
    run_api(client, 1, scenario="campo_vazio", dataset_label="b")
    assert len(client.get("/api/executions").json()) == 2
    assert len(client.get("/api/executions?status=failure").json()) == 1
    assert len(client.get("/api/executions?dataset_label=a").json()) == 1
    assert client.get("/api/metrics?mode=real").json()["total"] == 0


def test_processo_inativo_nao_executa(client):
    resp = client.post("/api/processes", json={"name": "Inativo", "workflow_file": "a.json", "active": False})
    pid = resp.json()["id"]
    assert client.post("/api/executions", json={"process_id": pid}).status_code == 409


@pytest.mark.parametrize("path", ["../fora.json", "/etc/passwd", "..\\fora.json", "a/../../fora.json"])
def test_travessia_de_caminho_bloqueada(client, make_process, path):
    pid = make_process("Travessia " + str(abs(hash(path))), path if path.endswith(".json") else path + ".json")
    ex = run_api(client, pid)
    assert ex["result_type"] == "FAILURE_WORKFLOW"


@pytest.mark.parametrize("data,trecho", [
    ([], "objeto JSON"),
    ({"steps": "x"}, "sem etapas"),
    ({"steps": [{"action": "wait"}]}, "obrigatório"),
    ({"steps": [{"action": "wait", "seconds": -1}]}, "entre 0"),
    ({"steps": [{"action": "wait", "seconds": "a"}]}, "numérico"),
    ({"steps": [{"action": "type_field", "field": "cpf"}]}, "não está em 'fields'"),
    ({"steps": [{"action": "press_key", "key": "f4"}]}, "não permitida"),
    ({"steps": [{"action": "verify_output", "timeout": 0}]}, "timeout"),
    ({"steps": [1]}, "esperado um objeto"),
    ({"fields": [], "steps": [{"action": "confirm"}]}, "fields"),
])
def test_validacao_do_fluxo(data, trecho):
    from app.services.errors import WorkflowError
    with pytest.raises(WorkflowError) as exc:
        parse_workflow(data)
    assert trecho.lower() in str(exc.value).lower()


def test_fluxo_sem_verificacao_recebe_verificacao_imposta(client, make_process, write_workflow):
    write_workflow("sem_verify.json", {"steps": [
        {"action": "open_app"}, {"action": "focus_field", "field": "nome"},
        {"action": "type_field", "field": "nome"}, {"action": "press_key", "key": "tab"},
        {"action": "type_field", "field": "email"}, {"action": "press_key", "key": "tab"},
        {"action": "type_field", "field": "documento"}, {"action": "confirm"}]})
    ex = run_api(client, make_process("Sem verify", "sem_verify.json"))
    assert ex["status"] == "SUCCESS" and ex["verified"] is True
    assert "imposta" in ex["events"][-1]["details"]


def test_fluxo_que_nunca_confirma_nao_vira_sucesso(client, make_process, write_workflow):
    write_workflow("sem_confirm.json", {"steps": [
        {"action": "open_app"}, {"action": "type_field", "field": "nome"}, {"action": "verify_output"}]})
    ex = run_api(client, make_process("Sem confirmar", "sem_confirm.json"))
    assert ex["status"] == "FAILURE" and ex["result_type"] == "FAILURE_VERIFICATION"
    assert ex["verified"] is False


class _Duplicador(SimulatedDriver):
    def confirm(self):
        super().confirm(); return super().confirm()


class _Adulterador(SimulatedDriver):
    def type_text(self, field, value):
        return super().type_text(field, value + "X" if field == "nome" else value)


class _Quebrado(SimulatedDriver):
    def open_app(self):
        raise RuntimeError("explodiu")


@pytest.mark.parametrize("driver_cls,result,trecho", [
    (_Duplicador, "FAILURE_VERIFICATION", "duplicidade"),
    (_Adulterador, "FAILURE_VERIFICATION", "diverge"),
    (_Quebrado, "FAILURE_UNEXPECTED", "explodiu"),
])
def test_verificacao_e_erros_inesperados(settings, client, driver_cls, result, trecho):
    app = client.app
    automation = AutomationEngine(settings, driver_factory=lambda mode, fields: driver_cls(
        settings.simulated_output_csv, fields))
    with app.state.session_factory() as db:
        process = db.get(__import__("app.models", fromlist=["Process"]).Process, 1)
        ex = automation.run(db, process, "simulated", {"nome": "Ana", "email": "a@b.com", "documento": "D1"})
        assert ex.result_type == result and trecho in ex.error_message.lower()
        assert ex.verified is False


def test_modo_real_nao_executa_em_paralelo(settings, client):
    started, release = threading.Event(), threading.Event()

    class Lento(SimulatedDriver):
        def open_app(self):
            started.set(); release.wait(5); return "ok"

    automation = AutomationEngine(settings, driver_factory=lambda m, f: Lento(settings.simulated_output_csv, f))
    data = {"nome": "Ana", "email": "a@b.com", "documento": "D1"}
    results = {}

    def primeira():
        with client.app.state.session_factory() as db:
            results["a"] = automation.run(db, db.get(Execution.process.property.mapper.class_, 1), "real", data)

    t = threading.Thread(target=primeira); t.start()
    assert started.wait(5)
    with client.app.state.session_factory() as db:
        with pytest.raises(EngineBusyError):
            automation.run(db, db.get(Execution.process.property.mapper.class_, 1), "real", data)
    release.set(); t.join(10)
    assert results["a"].status == "SUCCESS"


def test_execucao_interrompida_e_recuperada(client):
    with client.app.state.session_factory() as db:
        db.add(Execution(process_id=1, mode="simulated", status="RUNNING"))
        db.commit()
        assert recover_interrupted(db) == 1
        ex = db.scalars(select(Execution)).one()
        assert ex.status == "FAILURE" and ex.result_type == "FAILURE_INTERRUPTED"


def test_dados_sensiveis_nao_vao_para_eventos(client):
    ex = run_api(client, 1, input_data={"nome": "Segredo Silva", "email": "s@x.com", "documento": "DOC-9"})
    texto = " ".join(e["details"] for e in ex["events"])
    assert "Segredo" not in texto and "DOC-9" not in texto
