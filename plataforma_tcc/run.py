"""Inicia o servidor."""
import argparse

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="Inicia a plataforma de automação.")
    parser.add_argument("--host", default="127.0.0.1", help="Padrão: 127.0.0.1 (somente esta máquina)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    uvicorn.run("app.main:create_app", factory=True, host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
