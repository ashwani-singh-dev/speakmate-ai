"""The committed OpenAPI document (source of the frontend's TypeScript types) must match the code."""

from __future__ import annotations

import json

from app.core.config import REPO_ROOT
from scripts.export_openapi import render

CONTRACT = REPO_ROOT / "packages" / "shared-contracts" / "openapi.json"


def test_committed_contract_matches_api() -> None:
    assert CONTRACT.is_file(), "Run `pnpm contracts:generate` to create the contract."
    current = json.loads(render())
    committed = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert current == committed, "API changed without regenerating contracts. Run `pnpm contracts:generate`."
