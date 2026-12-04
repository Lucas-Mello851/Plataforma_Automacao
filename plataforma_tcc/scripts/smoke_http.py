"""Teste pelo HTTP: sobe o servidor e roda simulado e real.

Uso: python scripts/smoke_http.py [--no-real]
"""
import argparse
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
results = []


def check(name, condition, detail=""):
    results.append(bool(condition))
    print(("PASS " if condition else "FAIL ") + name + (f"  [{detail}]" if detail and not condition else ""))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-real", action="store_true")
    args = parser.parse_args()
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    data_dir = tempfile.mkdtemp(prefix="plataforma_smoke_")
    env = dict(os.environ, PLATAFORMA_DATA_DIR=data_dir, PYTHONUTF8="1")
    log = open(Path(data_dir) / "servidor.log", "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, str(ROOT / "run.py"), "--port", str(port)],
                            cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)

    def get(path):
        with urllib.request.urlopen(base + path, timeout=30) as r:
            return r.status, r.read().decode("utf-8")

    def post_json(path, payload):
        req = urllib.request.Request(base + path, data=json.dumps(payload).encode(),
                                     headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())

    try:
        up = False
        for _ in range(100):
            if proc.poll() is not None:
                break
            try:
                up = get("/health")[0] == 200
                break
            except OSError:
                time.sleep(0.2)
        check("servidor sobe e responde /health", up)
        if not up:
            return 1

        status, html = get("/")
        check("dashboard renderiza", status == 200 and "Plataforma de Automação" in html)
        for page in ("/processes", "/executions", "/docs"):
            check(f"pagina {page}", get(page)[0] == 200)

        status, ex = post_json("/api/executions", {"process_id": 1, "mode": "simulated", "dataset_label": "smoke"})
        check("execucao simulada verificada", status == 201 and ex["status"] == "SUCCESS" and ex["verified"], ex.get("error_message"))
        expected = 1
        if not args.no_real:
            status, ex = post_json("/api/executions", {"process_id": 1, "mode": "real", "dataset_label": "smoke"})
            check("execucao REAL verificada", ex["status"] == "SUCCESS" and ex["verified"], ex.get("error_message"))
            check("execucao real gravou eventos das 5 categorias",
                  {e["category"] for e in ex["events"]} >= {"carregamento", "preenchimento", "navegação", "confirmação", "validação"})
            status, ex = post_json("/api/executions", {"process_id": 1, "mode": "real", "scenario": "campo_vazio"})
            check("falha controlada real registrada", ex["status"] == "FAILURE" and ex["result_type"] == "FAILURE_STEP", ex.get("error_message"))
            expected += 2
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        conn.request("POST", "/executions/run", body="process_id=1&mode=simulated&scenario=normal&dataset_label=form",
                     headers={"content-type": "application/x-www-form-urlencoded"})
        resp = conn.getresponse(); resp.read()
        check("formulario web executa e redireciona (303)", resp.status == 303 and resp.getheader("location", "").startswith("/executions/"))
        expected += 1

        metrics = json.loads(get("/api/metrics")[1])
        check("metricas coerentes", metrics["total"] == expected, f"total={metrics['total']} esperado={expected}")
        csv_text = get("/export/executions.csv")[1]
        check("exportacao CSV", "result_type" in csv_text.splitlines()[0] and len(csv_text.strip().splitlines()) == expected + 1)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
    ok = all(results)
    print(f"\n{sum(results)}/{len(results)} verificacoes ok")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
