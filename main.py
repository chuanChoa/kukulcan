"""Punto de entrada principal para ejecutar Kukulcán local o en la nube."""

import os

from backend.server import run_server

if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT") or os.getenv("KUKULCAN_PORT") or "8000")
    run_server(host=host, port=port)
