"""Run the API server: `python -m agentforge` or the `agentforge` script."""

from __future__ import annotations

import uvicorn

from agentforge.config import Settings


def main() -> None:
    settings = Settings.from_env()
    uvicorn.run("agentforge.app:create_app", factory=True, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
