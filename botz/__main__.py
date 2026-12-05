"""Run the Botz web app. Binds to 0.0.0.0:$PORT."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("botz.api:app", host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
