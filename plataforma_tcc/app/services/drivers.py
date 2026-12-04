"""Drivers: simulado, real (PyAutoGUI) e portal web."""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from ..config import DEMO_APP_SCRIPT, DEMO_PORTAL_SCRIPT, Settings
from .csv_store import append_row
from .errors import StepError


class BaseDriver:
    mode = "base"

    def __init__(self, output_csv: Path, fields: Optional[list[str]] = None):
        self.output_csv = Path(output_csv)
        self.fields = fields or ["nome", "email", "documento"]

    def open_app(self) -> str: raise NotImplementedError
    def wait(self, seconds: float) -> str: raise NotImplementedError
    def focus_field(self, field: str) -> str: raise NotImplementedError
    def type_text(self, field: str, value: str) -> str: raise NotImplementedError
    def press_key(self, key: str) -> str: raise NotImplementedError
    def confirm(self) -> str: raise NotImplementedError
    def close(self) -> None: pass


class SimulatedDriver(BaseDriver):
    mode = "simulated"

    def __init__(self, output_csv: Path, fields: Optional[list[str]] = None):
        super().__init__(output_csv, fields)
        self._typed: dict[str, str] = {}
        self._focus_index = 0

    def open_app(self) -> str:
        return "Aplicação simulada aberta (nenhuma interface foi acionada)"

    def wait(self, seconds: float) -> str:
        return f"Espera simulada de {seconds:g}s (sem pausa real)"

    def focus_field(self, field: str) -> str:
        if field in self.fields:
            self._focus_index = self.fields.index(field)
        return f"Foco simulado no campo '{field}'"

    def type_text(self, field: str, value: str) -> str:
        self._typed[field] = value
        return f"Campo '{field}' preenchido na simulação ({len(value)} caracteres)"

    def press_key(self, key: str) -> str:
        if key == "tab":
            self._focus_index = min(self._focus_index + 1, len(self.fields) - 1)
        elif key == "shift+tab":
            self._focus_index = max(self._focus_index - 1, 0)
        return f"Tecla '{key}' simulada"

    def confirm(self) -> str:
        missing = [f for f in self.fields if not self._typed.get(f, "").strip()]
        if missing:
            return "Confirmação simulada rejeitada: campos obrigatórios vazios (" + ", ".join(missing) + ")"
        append_row(self.output_csv, self.fields, self._typed)
        return "Confirmação simulada: registro gravado no CSV de simulação"


class RealDriver(BaseDriver):
    mode = "real"

    def __init__(self, output_csv: Path, settings: Settings, fields: Optional[list[str]] = None):
        super().__init__(output_csv, fields)
        self.settings = settings
        self.layout_file = settings.layout_file
        self.log_file = settings.gui_log_file
        self._pyautogui = None
        self._proc: Optional[subprocess.Popen] = None
        self._log_handle = None

    def _load_pyautogui(self):
        if self._pyautogui is not None:
            return self._pyautogui
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
            raise StepError(
                "Ambiente gráfico indisponível (variável DISPLAY não definida). "
                "Use 'xvfb-run -a' ou execute numa sessão com tela."
            )
        try:
            import pyautogui
        except Exception as exc:
            raise StepError(f"PyAutoGUI indisponível: {type(exc).__name__}: {exc}") from exc
        pyautogui.FAILSAFE = self.settings.failsafe
        pyautogui.PAUSE = 0.05
        self._pyautogui = pyautogui
        return pyautogui

    def open_app(self) -> str:
        self._load_pyautogui()
        settings = self.settings
        settings.ensure_dirs()
        if not DEMO_APP_SCRIPT.is_file():
            raise StepError(f"Aplicação controlada não encontrada: {DEMO_APP_SCRIPT}")
        if self.layout_file.exists():
            self.layout_file.unlink()

        python = settings.demo_python or sys.executable
        command = [
            python, str(DEMO_APP_SCRIPT),
            "--output", str(self.output_csv),
            "--layout", str(self.layout_file),
            "--ttl", "180",
        ]
        self._log_handle = open(self.log_file, "w", encoding="utf-8")
        try:
            self._proc = subprocess.Popen(command, stdout=self._log_handle, stderr=subprocess.STDOUT)
        except OSError as exc:
            raise StepError(f"Não foi possível iniciar a aplicação controlada: {exc}") from exc

        deadline = time.monotonic() + settings.startup_timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise StepError(
                    f"A aplicação controlada encerrou ao iniciar (código {self._proc.returncode}). "
                    f"Veja {self.log_file.name}: {self._log_tail()}"
                )
            if self.layout_file.exists() and self._read_layout():
                return "Aplicação Tkinter aberta e pronta"
            time.sleep(0.05)
        raise StepError(f"A aplicação controlada não ficou pronta em {settings.startup_timeout:g}s")

    def _log_tail(self) -> str:
        try:
            lines = self.log_file.read_text(encoding="utf-8").strip().splitlines()
        except OSError:
            return ""
        return lines[-1] if lines else ""

    def _read_layout(self) -> Optional[dict]:
        try:
            data = json.loads(self.layout_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) and data.get("ready") else None

    def _ensure_alive(self) -> None:
        if self._proc is None or self._proc.poll() is not None:
            raise StepError("A aplicação controlada não está em execução")

    def wait(self, seconds: float) -> str:
        time.sleep(seconds)
        return f"Espera de {seconds:g}s"

    def focus_field(self, field: str) -> str:
        pyautogui = self._load_pyautogui()
        self._ensure_alive()
        layout = self._read_layout()
        point = (layout or {}).get("fields", {}).get(field)
        if not point:
            raise StepError(f"Coordenadas do campo '{field}' indisponíveis no layout da aplicação")
        pyautogui.click(point["x"], point["y"])
        return f"Clique no campo '{field}' em ({point['x']}, {point['y']})"

    def type_text(self, field: str, value: str) -> str:
        pyautogui = self._load_pyautogui()
        self._ensure_alive()
        if not value.isascii():
            raise StepError(
                f"O valor do campo '{field}' tem caracteres não ASCII, que o PyAutoGUI não digita de forma confiável"
            )
        pyautogui.write(value, interval=self.settings.type_interval)
        return f"Campo '{field}' digitado ({len(value)} caracteres)"

    def press_key(self, key: str) -> str:
        pyautogui = self._load_pyautogui()
        self._ensure_alive()
        if "+" in key:
            pyautogui.hotkey(*key.split("+"))
        else:
            pyautogui.press(key)
        return f"Tecla '{key}' pressionada"

    def confirm(self) -> str:
        pyautogui = self._load_pyautogui()
        self._ensure_alive()
        pyautogui.press("enter")
        return "Confirmação enviada (Enter)"

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        if self._log_handle is not None:
            self._log_handle.close()
            self._log_handle = None


def find_browser(configured: Optional[str] = None) -> Optional[str]:
    if configured:
        return configured if Path(configured).is_file() else shutil.which(configured)
    candidates: list[str] = []
    if sys.platform == "win32":
        roots = [os.environ.get(v, "") for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for root in filter(None, roots):
            candidates += [
                os.path.join(root, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe"),
            ]
    elif sys.platform == "darwin":
        candidates += [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class BrowserDriver(RealDriver):
    """Controla o portal web fictício."""

    def __init__(self, output_csv: Path, settings: Settings, fields: Optional[list[str]] = None):
        super().__init__(output_csv, settings, fields)
        self.layout_file = settings.web_layout_file
        self.log_file = settings.web_log_file
        self._browser: Optional[subprocess.Popen] = None

    def open_app(self) -> str:
        self._load_pyautogui()
        settings = self.settings
        settings.ensure_dirs()
        if not DEMO_PORTAL_SCRIPT.is_file():
            raise StepError(f"Servidor do portal não encontrado: {DEMO_PORTAL_SCRIPT}")
        browser = find_browser(settings.browser_path)
        if not browser:
            raise StepError(
                "Nenhum navegador Chromium (Chrome, Edge ou Chromium) encontrado. "
                "Instale um ou defina PLATAFORMA_BROWSER com o caminho do executável."
            )
        if self.layout_file.exists():
            self.layout_file.unlink()

        port = _free_port()
        python = settings.demo_python or sys.executable
        server_cmd = [
            python, str(DEMO_PORTAL_SCRIPT), "--port", str(port), "--output", str(self.output_csv),
            "--layout", str(self.layout_file), "--latency", str(settings.portal_latency), "--ttl", "180",
        ]
        self._log_handle = open(self.log_file, "w", encoding="utf-8")
        try:
            self._proc = subprocess.Popen(server_cmd, stdout=self._log_handle, stderr=subprocess.STDOUT)
        except OSError as exc:
            raise StepError(f"Não foi possível iniciar o servidor do portal: {exc}") from exc
        self._wait_server(port)

        profile = settings.web_profile_dir
        shutil.rmtree(profile, ignore_errors=True)
        command = [
            browser, f"--app=http://127.0.0.1:{port}/", f"--user-data-dir={profile}",
            "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            "--disable-session-crashed-bubble", "--window-position=40,40", "--window-size=960,720",
        ]
        if sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0:
            command.append("--no-sandbox")  # Chromium não roda como root sem isso
        try:
            self._browser = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise StepError(f"Não foi possível abrir o navegador: {exc}") from exc

        deadline = time.monotonic() + settings.startup_timeout
        while time.monotonic() < deadline:
            if self._browser.poll() is not None:
                # Chrome/Edge podem passar a janela pra outra instância
                if self.layout_file.exists() and self._read_layout():
                    return "Portal web aberto no navegador e pronto"
                raise StepError(
                    f"O navegador encerrou ao iniciar (código {self._browser.returncode}); "
                    "ele pode ter repassado a página a uma janela já aberta. Veja a pasta de perfil e PLATAFORMA_BROWSER."
                )
            if self.layout_file.exists() and self._read_layout():
                return "Portal web aberto no navegador e pronto"
            time.sleep(0.1)
        raise StepError(f"O portal não ficou pronto em {settings.startup_timeout:g}s")

    def _wait_server(self, port: int) -> None:
        deadline = time.monotonic() + self.settings.startup_timeout
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                raise StepError(f"O servidor do portal encerrou ao iniciar. Veja {self.log_file.name}: {self._log_tail()}")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                    return
            except OSError:
                time.sleep(0.05)
        raise StepError("O servidor do portal não respondeu a tempo")

    def close(self) -> None:
        browser, self._browser = self._browser, None
        if browser is not None and browser.poll() is None:
            browser.terminate()
            try:
                browser.wait(timeout=5)
            except subprocess.TimeoutExpired:
                browser.kill()
                browser.wait(timeout=5)
        super().close()
        shutil.rmtree(self.settings.web_profile_dir, ignore_errors=True)
