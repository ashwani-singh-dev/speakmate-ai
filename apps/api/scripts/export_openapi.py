#!/usr/bin/env python3
"""Write the API's OpenAPI document (including live-protocol event schemas) to a file.

No server is started. Used by `pnpm contracts:generate` to produce TypeScript types.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.core.config import Settings
from app.main import create_app


def render() -> str:
    app = create_app(Settings(_env_file=None, log_level="ERROR"))  # type: ignore[call-arg]
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    document = render()
    if target is None:
        sys.stdout.write(document)
    else:
        target.write_text(document, encoding="utf-8")
