"""Casos CT01-CT10 do artigo."""
from pathlib import Path


from tests.conftest import run_api

DEFAULT_PROCESS_ID = 1


def test_ct01_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_ct02_dashboard_renderiza(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "Dashboard Analítico" in resp.text  # Figura 5
    for kpi in ("Total de Execuções", "Taxa de Sucesso", "Taxa de Verificação", "Tempo Médio"):
        assert kpi in resp.text
    for bloco in ("Duração de Execução por Tentativa", "Recomendação Operacional (Heurística)",
                  "Histórico Recente de Execuções", "Exportar CSV"):
        assert bloco in resp.text

    # RF01
    processos = client.get("/processes")
    assert processos.status_code == 200
    assert "Processos Cadastrados" in processos.text and "Registro de Execução em Tempo Real" in processos.text
    criado = client.post("/processes", data={"name": "Processo extra", "workflow_file": "outro.json"},
                         follow_redirects=True)
    assert "Processo cadastrado" in criado.text and "outro.json" in criado.text
    api = client.get("/api/processes").json()
    assert [p["name"] for p in api][-1] == "Processo extra" and api[0]["workflow_exists"] is True
    assert client.get("/api/processes/1").json()["id"] == 1
    assert client.get("/api/processes/99").status_code == 404
    dup = client.post("/api/processes", json={"name": "Processo extra", "workflow_file": "x.json"})
    assert dup.status_code == 409
    assert "Já existe" in client.post("/processes", data={"name": "Processo extra", "workflow_file": "x.json"},
                                      follow_redirects=True).text
    assert "Dados inválidos" in client.post("/processes", data={"name": "ab", "workflow_file": "x.txt"},
                                            follow_redirects=True).text
    inativo = client.post("/api/processes",
                          json={"name": "Processo inativo", "workflow_file": "x.json", "active": False}).json()["id"]
    assert client.post("/api/executions", json={"process_id": inativo}).status_code == 409
    assert client.post("/api/executions/async", json={"process_id": inativo}).status_code == 409
    assert "inativo" in client.post("/executions/run", data={"process_id": inativo}, follow_redirects=True).text


def test_ct03_fluxo_simulado_persiste_eventos(client):
    ex = run_api(client, DEFAULT_PROCESS_ID, dataset_label="ct03")
    assert ex["status"] == "SUCCESS"
    assert ex["verified"] is True
    assert ex["result_type"] == "VERIFIED_SUCCESS"
    assert ex["duration_seconds"] is not None

    events = client.get(f"/api/executions/{ex['id']}/events").json()
    assert len(events) >= 10
    assert [e["step_order"] for e in events] == sorted(e["step_order"] for e in events)
    assert {e["category"] for e in events} == {
        "carregamento", "preenchimento", "navegação", "confirmação", "validação"
    }
    assert all(e["status"] == "SUCCESS" for e in events)

    assert client.get("/api/executions", params={"mode": "simulated"}).json()[0]["id"] == ex["id"]
    assert client.get(f"/api/executions/{ex['id']}").json()["events"]
    assert "Eventos por etapa" in client.get(f"/executions/{ex['id']}").text
    assert "Execuções" in client.get("/executions", params={"dataset_label": "ct03"}).text
    log = client.get(f"/api/executions/{ex['id']}/log").json()
    assert log["lines"][-1]["tag"] == "VERIFIED"
    web = client.post("/executions/run", data={"process_id": 1, "mode": "simulated"}, follow_redirects=True)
    assert "Execução #" in web.text
    inicio = client.post("/api/executions/async", json={"process_id": 1, "mode": "simulated"})
    assert inicio.status_code == 202

    # real ocupado dá 409
    trava = client.app.state.automation._real_lock
    trava.acquire()
    try:
        assert client.post("/api/executions", json={"process_id": 1, "mode": "real"}).status_code == 409
        assert client.post("/api/executions/async", json={"process_id": 1, "mode": "real"}).status_code == 409
        assert "em andamento" in client.post("/executions/run", data={"process_id": 1, "mode": "real"},
                                             follow_redirects=True).text
    finally:
        trava.release()


def test_ct04_exportacao_csv(client, settings):
    run_api(client, DEFAULT_PROCESS_ID, dataset_label="=cmd|calc")  # tenta injetar fórmula
    resp = client.get("/export/executions.csv")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    header = resp.text.lstrip("﻿").splitlines()[0]
    for col in ("id", "mode", "status", "result_type", "dataset_label", "verified", "duration_seconds"):
        assert col in header.split(",")
    assert "'=cmd|calc" in resp.text and ",=cmd|calc" not in resp.text

    events = client.get("/export/events.csv")
    assert events.status_code == 200
    assert "execution_id" in events.text.splitlines()[0]
    filtrado = client.get("/export/executions.csv", params={"dataset_label": "ct03"})
    assert filtrado.status_code == 200


def test_ct05_fluxo_inexistente(client, make_process):
    pid = make_process("Fluxo ausente", "nao_existe.json")
    ex = run_api(client, pid)
    assert ex["status"] == "FAILURE"
    assert ex["result_type"] == "FAILURE_WORKFLOW"
    assert ex["verified"] is False
    assert "nao_existe.json" in ex["error_message"]
    assert ex["events"][0]["status"] == "FAILURE"
    fora = run_api(client, make_process("Fora da pasta", "../segredo.json"))
    assert fora["result_type"] == "FAILURE_WORKFLOW" and "fora do diretório" in fora["error_message"]


def test_ct06_json_invalido(client, make_process, write_workflow):
    write_workflow("quebrado.json", "{ isto nao e json")
    ex = run_api(client, make_process("JSON quebrado", "quebrado.json"))
    assert ex["status"] == "FAILURE"
    assert ex["result_type"] == "FAILURE_WORKFLOW"
    assert "JSON" in ex["error_message"]
    write_workflow("lista.json", "[1, 2, 3]")
    lista = run_api(client, make_process("JSON em lista", "lista.json"))
    assert lista["result_type"] == "FAILURE_WORKFLOW" and "objeto" in lista["error_message"]


def test_ct07_fluxo_sem_etapas(client, make_process, write_workflow):
    write_workflow("vazio.json", {"name": "vazio", "steps": []})
    ex = run_api(client, make_process("Sem etapas", "vazio.json"))
    assert ex["status"] == "FAILURE"
    assert ex["result_type"] == "FAILURE_WORKFLOW"
    assert "etapa" in ex["error_message"].lower()
    write_workflow("etapa_torta.json", {"steps": ["open_app"]})
    torta = run_api(client, make_process("Etapa torta", "etapa_torta.json"))
    assert torta["result_type"] == "FAILURE_WORKFLOW" and "Etapa 1" in torta["error_message"]


def test_ct08_campo_obrigatorio_vazio(client):
    ex = run_api(client, DEFAULT_PROCESS_ID, scenario="campo_vazio")
    assert ex["status"] == "FAILURE"
    assert ex["verified"] is False
    assert ex["result_type"] == "FAILURE_STEP"
    assert "Campo obrigatório vazio: documento" in ex["error_message"]
    assert ex["expected_outcome"] == "failure"
    assert ex["events"][-1]["status"] == "FAILURE"
    assert client.post("/api/executions", json={"process_id": 1, "mode": "xyz"}).status_code == 422
    assert client.post("/api/executions", json={"process_id": 99}).status_code == 404
    assert "Dados inválidos" in client.post("/executions/run", data={"process_id": 1, "mode": "xyz"},
                                            follow_redirects=True).text
    assert "não encontrado" in client.post("/executions/run", data={"process_id": 99},
                                           follow_redirects=True).text


def test_ct09_indicadores_apos_sucesso_e_falha(client):
    run_api(client, DEFAULT_PROCESS_ID)
    run_api(client, DEFAULT_PROCESS_ID, scenario="campo_vazio")
    m = client.get("/api/metrics").json()
    assert m["total"] == 2
    assert m["success"] == 1 and m["failure"] == 1
    assert m["success_rate"] == 50.0
    assert m["verification_rate"] == 50.0
    assert m["avg_duration"] is not None
    assert m["recommendation"]
    assert client.get("/").status_code == 200
    assert client.get("/api/metrics", params={"mode": "real"}).json()["total"] == 0
    assert client.get("/executions/9999").status_code == 404


def test_ct10_acao_desconhecida(client, make_process, write_workflow, settings):
    write_workflow("acao_invalida.json", {
        "name": "acao_invalida",
        "steps": [{"action": "open_app"}, {"action": "explodir"}],
    })
    ex = run_api(client, make_process("Ação desconhecida", "acao_invalida.json"))
    assert ex["status"] == "FAILURE"
    assert ex["result_type"] == "FAILURE_WORKFLOW"
    assert "explodir" in ex["error_message"]
    casos = {
        "sem_segundos.json": ([{"action": "wait"}], "seconds"),
        "espera_texto.json": ([{"action": "wait", "seconds": "muito"}], "numérico"),
        "campo_fora.json": ([{"action": "type_field", "field": "cpf"}], "fields"),
        "tecla_proibida.json": ([{"action": "press_key", "key": "delete"}], "tecla"),
        "alvo_estranho.json": None,
    }
    for nome, caso in casos.items():
        if caso is None:
            write_workflow(nome, {"target": "mainframe", "steps": [{"action": "open_app"}]})
            esperado = "Alvo desconhecido"
        else:
            write_workflow(nome, {"steps": caso[0]})
            esperado = caso[1]
        falha = run_api(client, make_process(f"Inválido {nome}", nome))
        assert falha["result_type"] == "FAILURE_WORKFLOW" and esperado in falha["error_message"], nome
    assert not Path(settings.simulated_output_csv).exists()
