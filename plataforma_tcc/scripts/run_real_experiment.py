"""Experimento de execução real.

Uso: python scripts/run_real_experiment.py
Não mexa no mouse nem no teclado enquanto roda.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402

from app.config import Settings  # noqa: E402
from app.database import build_engine, build_session_factory, create_tables  # noqa: E402
from app.models import Execution, Process, STATUS_SUCCESS  # noqa: E402
from app.services.engine import AutomationEngine  # noqa: E402
from app.services.exporter import events_csv, executions_csv  # noqa: E402
from app.services.metrics import duration_stats  # noqa: E402
from app.services.sample_data import make_input  # noqa: E402

RESET_FILES = ["plataforma.db", "plataforma.db-wal", "plataforma.db-shm", "cadastros_demo.csv",
               "cadastros_simulado.csv", "gui_layout.json", "gui_app.log",
               "execucoes_experimentais.csv", "eventos_experimentais.csv", "resumo_experimento.json"]


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=10, help="número de cadastros (padrão: 10)")
    p.add_argument("--data-dir", type=Path, default=ROOT / "data" / "experimento")
    p.add_argument("--workflow", default="fluxo_cadastro_clientes.json",
                   help="fluxo a executar (extensão do portal web: fluxo_cadastro_portal_web.json)")
    p.add_argument("--label-prefix", default="experimento", help="prefixo do rótulo do conjunto")
    p.add_argument("--simulated", action="store_true", help="usa o modo simulado (para testar o script sem tela)")
    p.add_argument("--no-failsafe", action="store_true",
                   help="desativa o canto-de-tela do PyAutoGUI (só em telas virtuais)")
    return p.parse_args(argv)


def reset_dir(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    for name in RESET_FILES:
        target = data_dir / name
        if target.exists():
            target.unlink()


def main(argv=None) -> int:
    args = parse_args(argv)
    if args.runs < 1:
        print("--runs deve ser >= 1", file=sys.stderr)
        return 2
    mode = "simulated" if args.simulated else "real"

    reset_dir(args.data_dir)
    settings = Settings(data_dir=args.data_dir, failsafe=not args.no_failsafe)
    db_engine = build_engine(settings.database_url)
    create_tables(db_engine)
    session_factory = build_session_factory(db_engine)
    automation = AutomationEngine(settings)

    print(f"Experimento: {args.runs} execuções em modo {mode} | base: {args.data_dir}")
    with session_factory() as db:
        process = Process(name="Cadastro de clientes (experimento)", workflow_file=args.workflow,
                          description="Experimento de execução real do artigo")
        db.add(process)
        db.commit()

        for i in range(1, args.runs + 1):
            label = f"{args.label_prefix}_{mode}_{i:02d}"
            ex = automation.run(db, process, mode, make_input(index=i), dataset_label=label)
            print(f"  [{i:02d}/{args.runs}] {ex.status:<7} verificada={str(ex.verified):<5} "
                  f"{ex.duration_seconds:6.3f}s  {ex.error_message or ''}")

        executions = list(db.scalars(select(Execution).order_by(Execution.id)))
        ok = [e for e in executions if e.status == STATUS_SUCCESS and e.verified]
        stats = duration_stats([e.duration_seconds for e in ok])

        (args.data_dir / "execucoes_experimentais.csv").write_text(
            executions_csv(db), encoding="utf-8-sig", newline="")
        (args.data_dir / "eventos_experimentais.csv").write_text(
            events_csv(db), encoding="utf-8-sig", newline="")

        summary = {
            "modo": mode,
            "fluxo": args.workflow,
            "execucoes": len(executions),
            "sucessos_verificados": len(ok),
            "falhas": len(executions) - len(ok),
            "taxa_sucesso_verificado_pct": round(len(ok) / len(executions) * 100, 1),
            "duracao_segundos": {
                "media": stats["mean"], "mediana": stats["median"], "minimo": stats["min"],
                "maximo": stats["max"], "desvio_padrao_populacional": stats["pstdev"],
            },
            "ambiente": {
                "sistema": platform.platform(), "python": platform.python_version(),
                "pyautogui_failsafe": settings.failsafe, "intervalo_digitacao_s": settings.type_interval,
            },
        }
        (args.data_dir / "resumo_experimento.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Arquivos em {args.data_dir}: execucoes_experimentais.csv, eventos_experimentais.csv, resumo_experimento.json")
    return 0 if not summary["falhas"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
