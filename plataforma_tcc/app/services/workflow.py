"""Carrega e valida o fluxo JSON antes de rodar."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import WorkflowError

CAT_LOAD = "carregamento"
CAT_FILL = "preenchimento"
CAT_NAV = "navegação"
CAT_CONFIRM = "confirmação"
CAT_VALIDATE = "validação"

ALLOWED_KEYS = {"tab", "shift+tab", "enter", "esc", "space", "backspace"}
MAX_WAIT_SECONDS = 60.0

# ação -> (categoria, parâmetros)
ACTION_SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    "open_app": (CAT_LOAD, ()),
    "wait": (CAT_LOAD, ("seconds",)),
    "focus_field": (CAT_NAV, ("field",)),
    "type_field": (CAT_FILL, ("field",)),
    "press_key": (CAT_NAV, ("key",)),
    "confirm": (CAT_CONFIRM, ()),
    "verify_output": (CAT_VALIDATE, ()),
}

DEFAULT_FIELDS = ["nome", "email", "documento"]
TARGETS = ("tkinter", "web_portal")


@dataclass
class Step:
    order: int
    action: str
    category: str
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Workflow:
    name: str
    description: str
    fields: list[str]
    steps: list[Step]
    target: str = "tkinter"


def resolve_workflow_path(workflows_dir: Path, workflow_file: str) -> Path:
    """Barra ../ e caminho absoluto."""
    base = Path(workflows_dir).resolve()
    if not workflow_file or not str(workflow_file).strip():
        raise WorkflowError("Processo sem arquivo de fluxo configurado")
    candidate = (base / workflow_file).resolve()
    if candidate != base and base not in candidate.parents:
        raise WorkflowError("Caminho do fluxo fora do diretório permitido")
    if not candidate.is_file():
        raise WorkflowError(f"Arquivo de fluxo não encontrado: {workflow_file}")
    return candidate


def load_workflow(workflows_dir: Path, workflow_file: str) -> Workflow:
    path = resolve_workflow_path(workflows_dir, workflow_file)
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise WorkflowError(f"Não foi possível ler o fluxo: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise WorkflowError(
            f"JSON inválido em {workflow_file} (linha {exc.lineno}, coluna {exc.colno}): {exc.msg}"
        ) from exc
    return parse_workflow(data, default_name=path.stem)


def parse_workflow(data: Any, default_name: str = "fluxo") -> Workflow:
    if not isinstance(data, dict):
        raise WorkflowError("O fluxo deve ser um objeto JSON")

    steps_raw = data.get("steps")
    if not isinstance(steps_raw, list) or not steps_raw:
        raise WorkflowError("Fluxo sem etapas: a lista 'steps' está ausente ou vazia")

    target = data.get("target", "tkinter")
    if target not in TARGETS:
        raise WorkflowError(f"Alvo desconhecido no fluxo: {target!r} (use: {', '.join(TARGETS)})")

    fields = data.get("fields", DEFAULT_FIELDS)
    if (
        not isinstance(fields, list)
        or not fields
        or not all(isinstance(f, str) and f.strip() for f in fields)
    ):
        raise WorkflowError("O campo 'fields' deve ser uma lista de nomes não vazios")

    steps: list[Step] = []
    for index, item in enumerate(steps_raw, start=1):
        if not isinstance(item, dict):
            raise WorkflowError(f"Etapa {index} inválida: esperado um objeto")
        action = item.get("action")
        if not isinstance(action, str) or action not in ACTION_SPECS:
            raise WorkflowError(f"Ação desconhecida na etapa {index}: {action!r}")
        default_category, required = ACTION_SPECS[action]
        params = {k: v for k, v in item.items() if k not in ("action", "category")}
        for name in required:
            if name not in params:
                raise WorkflowError(f"Etapa {index} ({action}): parâmetro obrigatório '{name}' ausente")
        _validate_params(index, action, params, fields)
        category = item.get("category") or default_category
        steps.append(Step(order=index, action=action, category=str(category), params=params))

    return Workflow(
        name=str(data.get("name") or default_name),
        description=str(data.get("description") or ""),
        fields=[f.strip() for f in fields],
        steps=steps,
        target=target,
    )


def _validate_params(index: int, action: str, params: dict[str, Any], fields: list[str]) -> None:
    where = f"Etapa {index} ({action})"
    if action == "wait":
        seconds = params["seconds"]
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
            raise WorkflowError(f"{where}: 'seconds' deve ser numérico")
        if not 0 <= seconds <= MAX_WAIT_SECONDS:
            raise WorkflowError(f"{where}: 'seconds' deve estar entre 0 e {MAX_WAIT_SECONDS:g}")
    elif action in ("focus_field", "type_field"):
        if params["field"] not in fields:
            raise WorkflowError(f"{where}: campo '{params['field']}' não está em 'fields'")
    elif action == "press_key":
        if params["key"] not in ALLOWED_KEYS:
            raise WorkflowError(f"{where}: tecla '{params['key']}' não permitida")
    elif action == "verify_output" and "timeout" in params:
        timeout = params["timeout"]
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= MAX_WAIT_SECONDS:
            raise WorkflowError(f"{where}: 'timeout' deve estar entre 0 e {MAX_WAIT_SECONDS:g}")
