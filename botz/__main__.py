"""Run the Botz web app. Binds to 0.0.0.0:$PORT."""

from __future__ import annotations

import os

import uvicorn

LISTEN_HOST = "0.0.0.0"
DEFAULT_PORT = 8000


def listen_host_port() -> tuple[str, int]:
    """Host platforms (Render) inject PORT. Bind all interfaces."""
    return LISTEN_HOST, int(os.environ.get("PORT", str(DEFAULT_PORT)))


def main() -> None:
    host, port = listen_host_port()
    uvicorn.run("botz.api:app", host=host, port=port)


if __name__ == "__main__":
    main()
