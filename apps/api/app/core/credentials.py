"""Credential storage for optional cloud providers.

Secrets are read from environment variables first, then from the macOS Keychain
(via `keyring`). They are never written to the database, never logged, and never
returned by the API — the UI only learns whether a credential is configured.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any, Literal

logger = logging.getLogger(__name__)

KEYCHAIN_SERVICE = "speakmate-ai"
CredentialName = Literal["ANTHROPIC_API_KEY", "OPENAI_API_KEY"]
KNOWN_CREDENTIALS: tuple[str, ...] = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY")
_PLAUSIBLE_KEY = re.compile(r"^[A-Za-z0-9_\-.]{16,256}$")


class CredentialStore:
    def __init__(self, *, use_keychain: bool = True) -> None:
        self.use_keychain = use_keychain

    def _keyring(self) -> Any:
        if not self.use_keychain:
            return None
        try:
            import keyring

            return keyring
        except Exception:  # pragma: no cover - keyring import failure is environment specific
            return None

    def source(self, name: str) -> Literal["environment", "keychain"] | None:
        if os.environ.get(name):
            return "environment"
        kr = self._keyring()
        if kr is not None:
            try:
                if kr.get_password(KEYCHAIN_SERVICE, name):
                    return "keychain"
            except Exception:
                logger.warning("keychain_unavailable")
        return None

    def has(self, name: str) -> bool:
        return self.source(name) is not None

    def get(self, name: str) -> str | None:
        value = os.environ.get(name)
        if value:
            return value
        kr = self._keyring()
        if kr is None:
            return None
        try:
            stored: str | None = kr.get_password(KEYCHAIN_SERVICE, name)
            return stored
        except Exception:
            logger.warning("keychain_unavailable")
            return None

    def set(self, name: str, value: str) -> None:
        if name not in KNOWN_CREDENTIALS:
            raise ValueError("Unknown credential name.")
        value = value.strip()
        if not _PLAUSIBLE_KEY.match(value):
            raise ValueError("That does not look like a valid API key.")
        kr = self._keyring()
        if kr is None:
            raise RuntimeError("The macOS Keychain is not available; set the key as an environment variable.")
        kr.set_password(KEYCHAIN_SERVICE, name, value)

    def delete(self, name: str) -> None:
        if name not in KNOWN_CREDENTIALS:
            raise ValueError("Unknown credential name.")
        kr = self._keyring()
        if kr is None:
            return
        try:
            kr.delete_password(KEYCHAIN_SERVICE, name)
        except Exception:
            logger.info("credential_not_in_keychain")


class StaticCredentials:
    """In-memory credentials for tests."""

    def __init__(self, values: dict[str, str] | None = None) -> None:
        self.values = dict(values or {})

    def has(self, name: str) -> bool:
        return bool(self.values.get(name))

    def get(self, name: str) -> str | None:
        return self.values.get(name)
