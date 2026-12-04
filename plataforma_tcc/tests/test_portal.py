"""Extensão: portal web fictício."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from app.services.drivers import find_browser
from app.services.errors import WorkflowError
from app.services.workflow import load_workflow, parse_workflow
from demo_portal.portal_server import make_server, validate
from tests.conftest import run_api

PORTAL_PROCESS_ID = 2


@pytest.fixture
def portal(tmp_path):
    server = make_server(0, tmp_path / "saida.csv", tmp_path / "layout.json", latency=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield {"url": f"http://127.0.0.1:{server.server_address[1]}", "csv": tmp_path / "saida.csv",
           "layout": tmp_path / "layout.json"}
    server.shutdown()
    server.server_close()


def _post(url, payload, raw=None):
    data = raw if raw is not None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=data, headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def test_servidor_grava_registro_valido(portal):
    status, body = _post(portal["url"] + "/save", {"nome": "Ana Lima", "email": "ana@exemplo.com", "documento": "DOC-1"})
    assert status == 200 and body["ok"] and body["protocolo"] == "PROT-000001"
    assert portal["csv"].read_text(encoding="utf-8").splitlines() == [
        "nome,email,documento", "Ana Lima,ana@exemplo.com,DOC-1"]
    _post(portal["url"] + "/save", {"nome": "Bia Souza", "email": "bia@exemplo.com", "documento": "DOC-2"})
    assert len(portal["csv"].read_text(encoding="utf-8").splitlines()) == 3


def test_servidor_rejeita_dados_invalidos(portal):
    status, body = _post(portal["url"] + "/save", {"nome": "", "email": "sem-arroba", "documento": ""})
    assert status == 422 and not body["ok"]
    assert set(body["errors"]) == {"nome", "documento"} or "email" in body["errors"]
    assert not portal["csv"].exists()
    assert validate({"nome": "A", "email": "x", "documento": "D"}) == {"email": "email: formato inválido."}
    assert _post(portal["url"] + "/save", None, raw=b"{nao json")[0] == 400
    assert _post(portal["url"] + "/outra", {})[0] == 404


def test_servidor_serve_pagina_e_recebe_layout(portal):
    with urllib.request.urlopen(portal["url"] + "/") as resp:
        html = resp.read().decode("utf-8")
    assert "Portal Cadastro Municipal Demo" in html and "fictício" in html.lower()
    assert _post(portal["url"] + "/layout", {"ready": True, "fields": {"nome": {"x": 1, "y": 2}}})[0] == 200
    assert json.loads(portal["layout"].read_text(encoding="utf-8"))["fields"]["nome"] == {"x": 1, "y": 2}


def test_fluxo_do_portal_declara_alvo(settings):
    from app.config import BASE_DIR
    wf = load_workflow(BASE_DIR / "workflows", "fluxo_cadastro_portal_web.json")
    assert wf.target == "web_portal" and wf.steps[-1].action == "verify_output"
    assert load_workflow(BASE_DIR / "workflows", "fluxo_cadastro_clientes.json").target == "tkinter"
    with pytest.raises(WorkflowError, match="Alvo desconhecido"):
        parse_workflow({"target": "banco", "steps": [{"action": "confirm"}]})


def test_execucao_simulada_do_portal(client):
    ex = run_api(client, PORTAL_PROCESS_ID, dataset_label="portal")
    assert ex["status"] == "SUCCESS" and ex["verified"] is True
    assert client.get("/api/processes").json()[0]["id"] == 1


def test_sem_navegador_falha_de_forma_registrada(client, settings, monkeypatch):
    monkeypatch.setattr("app.services.drivers.find_browser", lambda configured=None: None)
    monkeypatch.setenv("DISPLAY", ":99")  # só pra passar da checagem de tela
    monkeypatch.setattr("app.services.drivers.RealDriver._load_pyautogui", lambda self: object())
    ex = run_api(client, PORTAL_PROCESS_ID, mode="real")
    assert ex["status"] == "FAILURE" and ex["result_type"] == "FAILURE_STEP"
    assert "navegador" in ex["error_message"].lower()


def test_find_browser_respeita_caminho_configurado(tmp_path):
    fake = tmp_path / "meu_navegador.exe"
    fake.write_text("x")
    assert find_browser(str(fake)) == str(fake)
    assert find_browser(str(tmp_path / "nao_existe")) is None


@pytest.mark.gui
def test_execucao_real_no_portal(client, settings):
    if not find_browser(settings.browser_path):
        pytest.skip("sem navegador Chromium instalado")
    ex = run_api(client, PORTAL_PROCESS_ID, mode="real", dataset_label="portal_gui")
    assert ex["status"] == "SUCCESS", ex["error_message"]
    assert ex["verified"] is True
    assert len(settings.web_output_csv.read_text(encoding="utf-8").strip().splitlines()) == 2


def test_pastas_de_dados_viram_caminhos_absolutos(tmp_path, monkeypatch):
    from app.config import Settings
    monkeypatch.chdir(tmp_path)
    settings = Settings(data_dir="dados_relativos", workflows_dir="fluxos")
    assert settings.data_dir.is_absolute() and settings.web_profile_dir.is_absolute()
    assert settings.database_url.startswith("sqlite:///") and "dados_relativos" in settings.database_url
