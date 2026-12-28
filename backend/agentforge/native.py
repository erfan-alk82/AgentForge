"""The boundary with the optional Rust extension (#24).

`API_VERSION` counts incompatible changes to the functions of `agentforge_core`. An extension
with another number is treated as not installed, and the Python engines are used.
"""

from __future__ import annotations

import logging
from types import ModuleType

logger = logging.getLogger(__name__)

API_VERSION = 1


def load_core() -> ModuleType:
    """The extension, or ImportError when it is missing or built for another interface."""
    import agentforge_core  # type: ignore[import-not-found]

    # Builds made before the number existed speak version 1.
    found = getattr(agentforge_core, "__api_version__", 1)
    if found != API_VERSION:
        message = (
            f"agentforge_core has interface {found}; this AgentForge needs {API_VERSION}. "
            "Rebuild it: uv sync --group rust --reinstall-package agentforge-core"
        )
        logger.warning(message)
        raise ImportError(message)
    return agentforge_core
