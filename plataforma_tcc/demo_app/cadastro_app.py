"""Tela Tkinter controlada pela automação."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

FIELDS = [("nome", "Nome"), ("email", "E-mail"), ("documento", "Documento")]


def enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def append_csv(path: Path, row: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[name for name, _ in FIELDS])
        if is_new:
            writer.writeheader()
        writer.writerow(row)
        handle.flush()
        os.fsync(handle.fileno())


class CadastroApp:
    def __init__(self, root: tk.Tk, output: Path, layout: Path | None, ttl: float):
        self.root = root
        self.output = output
        self.layout = layout
        root.title("Cadastro Demo")
        root.resizable(False, False)
        root.attributes("-topmost", True)

        frame = ttk.Frame(root, padding=18)
        frame.grid(sticky="nsew")
        ttk.Label(frame, text="Cadastro de cliente", font=("TkDefaultFont", 13, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        self.vars: dict[str, tk.StringVar] = {}
        self.entries: dict[str, ttk.Entry] = {}
        for i, (name, label) in enumerate(FIELDS, start=1):
            ttk.Label(frame, text=label).grid(row=i, column=0, sticky="w", pady=5, padx=(0, 12))
            var = tk.StringVar()
            entry = ttk.Entry(frame, textvariable=var, width=34, name=name)
            entry.grid(row=i, column=1, pady=5)
            entry.bind("<Return>", self.submit)
            self.vars[name], self.entries[name] = var, entry

        self.button = ttk.Button(frame, text="Confirmar", command=self.submit)
        self.button.grid(row=len(FIELDS) + 1, column=1, sticky="e", pady=(10, 4))
        self.status = tk.StringVar(value="Preencha os campos e confirme.")
        ttk.Label(frame, textvariable=self.status, foreground="#444").grid(
            row=len(FIELDS) + 2, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.saved = 0

        root.bind("<Return>", self.submit)
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        if ttl > 0:  # se a automação morrer, fecha sozinha
            root.after(int(ttl * 1000), root.destroy)
        root.after(100, self.prepare)

    def prepare(self) -> None:
        self.root.update_idletasks()
        self.root.focus_force()
        self.entries["nome"].focus_set()
        self.root.after(150, self.write_layout)

    def write_layout(self) -> None:
        if self.layout is None:
            return
        self.root.update()
        if not all(e.winfo_ismapped() for e in self.entries.values()):
            self.root.after(100, self.write_layout)
            return
        fields = {}
        for name, entry in self.entries.items():
            fields[name] = {
                "x": entry.winfo_rootx() + entry.winfo_width() // 2,
                "y": entry.winfo_rooty() + entry.winfo_height() // 2,
            }
        data = {
            "ready": True,
            "window": {"x": self.root.winfo_rootx(), "y": self.root.winfo_rooty(),
                       "width": self.root.winfo_width(), "height": self.root.winfo_height()},
            "fields": fields,
        }
        tmp = self.layout.with_suffix(".tmp")
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, self.layout)  # escrita atômica

    def submit(self, _event=None) -> None:
        row = {name: var.get().strip() for name, var in self.vars.items()}
        missing = [label for name, label in FIELDS if not row[name]]
        if missing:
            self.status.set("Campos obrigatórios vazios: " + ", ".join(missing))
            return
        try:
            append_csv(self.output, row)
        except OSError as exc:
            self.status.set(f"Erro ao gravar: {exc}")
            return
        self.saved += 1
        self.status.set(f"Registro {self.saved} salvo.")
        for var in self.vars.values():
            var.set("")
        self.entries["nome"].focus_set()


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Cadastro demonstrativo (Tkinter)")
    parser.add_argument("--output", required=True, type=Path, help="CSV de saída")
    parser.add_argument("--layout", type=Path, default=None, help="JSON com as coordenadas dos campos")
    parser.add_argument("--ttl", type=float, default=0, help="fecha sozinha após N segundos (0 = nunca)")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    enable_dpi_awareness()
    root = tk.Tk()
    CadastroApp(root, args.output, args.layout, args.ttl)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
