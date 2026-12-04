"""Dados fictícios só com ASCII."""
from __future__ import annotations

import itertools
import random
import threading
from typing import Optional

_FIRST = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fabio", "Gabriela", "Hugo", "Isabela", "Joao",
          "Karen", "Lucas", "Marina", "Nicolas", "Olivia", "Paulo", "Renata", "Sergio", "Talita", "Vitor"]
_LAST = ["Almeida", "Barros", "Castro", "Dias", "Esteves", "Ferraz", "Gomes", "Henrique", "Lima", "Moura",
         "Nogueira", "Oliveira", "Pires", "Ramos", "Santos", "Teixeira", "Vaz", "Xavier"]

_counter = itertools.count(1)
_lock = threading.Lock()


def make_input(index: Optional[int] = None, seed: Optional[int] = None) -> dict[str, str]:
    with _lock:
        n = index if index is not None else next(_counter)
    rng = random.Random(seed if seed is not None else n * 7919)
    first, last = rng.choice(_FIRST), rng.choice(_LAST)
    return {
        "nome": f"{first} {last}",
        "email": f"{first.lower()}.{last.lower()}.{n:03d}@exemplo.com",
        "documento": f"DOC-{n:06d}",
    }


def make_invalid_input() -> dict[str, str]:
    data = make_input()
    data["documento"] = ""
    return data
