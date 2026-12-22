from __future__ import annotations

import tomllib
from pathlib import Path

# pyproject.toml ships with the code, also in the image. Settings must not supply the version: they
# are saved in SQLite, and config/ is mounted from the host, so both can outlive an upgrade.
_PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"

VERSION: str = tomllib.loads(_PYPROJECT.read_text(encoding="utf-8"))["project"]["version"]
USER_AGENT = f"home-mcp-gateway/{VERSION}"
