from __future__ import annotations

from pydantic import ValidationError

from app.db.session import Database
from app.models import ProviderConsent, ProviderSetting, UserPreference
from app.providers.registry import Selection
from app.schemas.preferences import Preferences, PreferencesUpdate


class PreferenceService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def get(self, owner_id: str) -> Preferences:
        with self.db.session() as s:
            row = s.get(UserPreference, owner_id)
            if row is None:
                return Preferences()
            try:
                return Preferences.model_validate(row.data)
            except ValidationError:
                # Stored preferences from an older version: keep the valid keys only.
                valid = {k: v for k, v in row.data.items() if k in Preferences.model_fields}
                try:
                    return Preferences.model_validate(valid)
                except ValidationError:
                    return Preferences()

    def update(self, owner_id: str, patch: PreferencesUpdate) -> Preferences:
        current = self.get(owner_id).model_dump()
        changes = patch.model_dump(exclude_unset=True)
        if changes.get("default_duration_minutes") == 0:
            changes["default_duration_minutes"] = None
        if changes.get("retention_days") == 0:
            changes["retention_days"] = None
        if "display_name" in changes and changes["display_name"] is not None:
            changes["display_name"] = changes["display_name"].strip() or None
        merged = Preferences.model_validate({**current, **changes})
        with self.db.session() as s:
            row = s.get(UserPreference, owner_id)
            if row is None:
                s.add(UserPreference(owner_id=owner_id, data=merged.model_dump()))
            else:
                row.data = merged.model_dump()
        return merged


class DbSelectionStore:
    """Persists which provider is selected per component (metadata only)."""

    def __init__(self, db: Database, owner_id: str) -> None:
        self.db = db
        self.owner_id = owner_id

    def load(self) -> dict[str, Selection]:
        with self.db.session() as s:
            rows = s.query(ProviderSetting).filter(ProviderSetting.owner_id == self.owner_id).all()
            return {r.kind: Selection(provider=r.provider, model=r.model, voice=r.voice) for r in rows}

    def save(self, kind: str, selection: Selection) -> None:
        with self.db.session() as s:
            row = s.get(ProviderSetting, (self.owner_id, kind))
            if row is None:
                s.add(
                    ProviderSetting(
                        owner_id=self.owner_id,
                        kind=kind,
                        provider=selection.provider,
                        model=selection.model,
                        voice=selection.voice,
                    )
                )
            else:
                row.provider = selection.provider
                row.model = selection.model
                row.voice = selection.voice


class DbConsentStore:
    def __init__(self, db: Database, owner_id: str) -> None:
        self.db = db
        self.owner_id = owner_id

    def has_consent(self, kind: str, provider: str) -> bool:
        with self.db.session() as s:
            return s.get(ProviderConsent, (self.owner_id, kind, provider)) is not None

    def grant(self, kind: str, provider: str, notice_version: str) -> None:
        with self.db.session() as s:
            row = s.get(ProviderConsent, (self.owner_id, kind, provider))
            if row is None:
                s.add(
                    ProviderConsent(
                        owner_id=self.owner_id, kind=kind, provider=provider, notice_version=notice_version
                    )
                )
            else:
                row.notice_version = notice_version

    def revoke(self, kind: str, provider: str) -> None:
        with self.db.session() as s:
            row = s.get(ProviderConsent, (self.owner_id, kind, provider))
            if row is not None:
                s.delete(row)
