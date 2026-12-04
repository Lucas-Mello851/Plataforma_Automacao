"""Configurações (mudam por variável de ambiente)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent

DEMO_APP_SCRIPT = BASE_DIR / "demo_app" / "cadastro_app.py"
DEMO_PORTAL_SCRIPT = BASE_DIR / "demo_portal" / "portal_server.py"


def _env_path(name: str, default: Path) -> Path:
    return Path(os.environ.get(name, str(default)))


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: _env_path("PLATAFORMA_DATA_DIR", BASE_DIR / "data"))
    workflows_dir: Path = field(default_factory=lambda: _env_path("PLATAFORMA_WORKFLOWS_DIR", BASE_DIR / "workflows"))
    database_url: Optional[str] = None
    # False desliga o fail-safe
    failsafe: bool = field(default_factory=lambda: os.environ.get("PLATAFORMA_FAILSAFE", "1") != "0")
    type_interval: float = 0.03
    startup_timeout: float = 15.0
    verify_timeout_real: float = 5.0
    verify_timeout_simulated: float = 0.5
    # Python que abre o Tkinter
    demo_python: Optional[str] = field(default_factory=lambda: os.environ.get("PLATAFORMA_DEMO_PYTHON"))
    # Navegador do portal
    browser_path: Optional[str] = field(default_factory=lambda: os.environ.get("PLATAFORMA_BROWSER"))
    portal_latency: float = 0.7

    def __post_init__(self) -> None:
        # Sempre absolutos (o navegador ignora relativo)
        self.data_dir = Path(self.data_dir).resolve()
        self.workflows_dir = Path(self.workflows_dir).resolve()
        if self.database_url is None:
            self.database_url = f"sqlite:///{(self.data_dir / 'plataforma.db').as_posix()}"

    @property
    def real_output_csv(self) -> Path:
        return self.data_dir / "cadastros_demo.csv"

    @property
    def simulated_output_csv(self) -> Path:
        return self.data_dir / "cadastros_simulado.csv"

    @property
    def web_output_csv(self) -> Path:
        return self.data_dir / "cadastros_portal.csv"

    @property
    def web_layout_file(self) -> Path:
        return self.data_dir / "portal_layout.json"

    @property
    def web_log_file(self) -> Path:
        return self.data_dir / "portal_app.log"

    @property
    def web_profile_dir(self) -> Path:
        return self.data_dir / "portal_browser_profile"

    @property
    def layout_file(self) -> Path:
        return self.data_dir / "gui_layout.json"

    @property
    def gui_log_file(self) -> Path:
        return self.data_dir / "gui_app.log"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
