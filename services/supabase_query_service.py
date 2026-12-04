"""Client HTTP per le query operative su Supabase Management API.

Il PAT viene letto dal vault e inviato solo nell'header Authorization.
Nessun PAT finisce in URL, body, log o messaggi di errore.
"""

import logging
from typing import Optional

import requests
from requests.exceptions import RequestException

from services.supabase_credential_service import (
    list_saved_project_refs,
    read_pat,
)
from utils.supabase import mask_token, redact_secrets, ssl_verify

logger = logging.getLogger(__name__)

SUPABASE_MANAGEMENT_API_URL = "https://api.supabase.com"
REMOTE_SCHEMA = "barber_app"
DEFAULT_TIMEOUT = 120


class SupabaseQueryError(RuntimeError):
    """Errore durante una query remota."""


class SupabaseCredentialsError(SupabaseQueryError):
    """Credenziali remote mancanti, non disponibili o non autorizzate."""


def _resolve_project_ref(project_ref: Optional[str]) -> Optional[str]:
    if project_ref:
        return project_ref
    try:
        refs = list_saved_project_refs()
    except Exception:
        return None
    return refs[-1] if refs else None


def _read_token(project_ref: str) -> Optional[str]:
    try:
        return read_pat(project_ref)
    except Exception:
        return None


def _parse_rows(response) -> list[dict]:
    if response.status_code == 204:
        return []
    try:
        data = response.json()
    except ValueError:
        return []
    if isinstance(data, dict):
        rows = data.get("rows")
        if not isinstance(rows, list):
            return []
        return [row for row in rows if isinstance(row, dict)]
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


class SupabaseQueryService:
    """Esegue SQL remoto tramite Management API usando il PAT salvato."""

    def __init__(
        self,
        project_ref: Optional[str] = None,
        http=None,
        verify: Optional[bool] = None,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> None:
        self.project_ref = _resolve_project_ref(project_ref)
        self._http = http or requests
        self.verify = verify if verify is not None else ssl_verify()
        self.timeout = timeout

    def execute_sql(self, sql: str) -> list[dict]:
        if not self.project_ref:
            raise SupabaseCredentialsError("Credenziali Supabase mancanti: progetto non configurato.")

        pat = _read_token(self.project_ref)
        if not pat:
            raise SupabaseCredentialsError(
                "Credenziali Supabase mancanti o scadute, aggiornale in Impostazioni "
                f"(progetto {mask_token(self.project_ref)})."
            )

        url = f"{SUPABASE_MANAGEMENT_API_URL}/v1/projects/{self.project_ref}/database/query"
        try:
            response = self._http.post(
                url,
                headers={"Authorization": f"Bearer {pat}"},
                json={"query": sql},
                timeout=self.timeout,
                verify=self.verify,
            )
        except RequestException as exc:
            raise SupabaseQueryError(
                f"Impossibile connettersi a Supabase: {redact_secrets(str(exc), pat)}"
            ) from exc

        if response.status_code in (200, 201, 204):
            return _parse_rows(response)

        detail = redact_secrets(getattr(response, "text", ""), pat).strip()
        if response.status_code in (401, 403):
            raise SupabaseCredentialsError(
                f"Credenziali Supabase scadute o non autorizzate, aggiornale in Impostazioni. {detail}".strip()
            )
        if response.status_code == 404:
            raise SupabaseQueryError(f"Progetto Supabase non trovato. {detail}".strip())
        raise SupabaseQueryError(
            f"Errore Supabase (HTTP {response.status_code}). {detail}".strip()
        )
