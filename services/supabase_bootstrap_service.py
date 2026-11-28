"""Servizio di collegamento e bootstrap per il database Supabase.

Fase 5 (Collegamento al progetto) - Supabase Auto Bootstrap.

Responsabilita':
1. Ricevere Project URL e PAT.
2. Validare il Project URL.
3. Ricavare il Project Reference ID.
4. Verificare il PAT (Management API).
5. Verificare l'accessibilita' del progetto.
6. Verificare lo stato del database.

Nota: le operazioni di creazione tabelle e migrazioni avanzate sono previste
nelle fasi successive (Riconoscimento schema, Creazione automatica, Migrazioni).
"""

import logging

import requests
from requests.exceptions import RequestException

from utils.supabase import extract_project_ref

logger = logging.getLogger(__name__)

SUPABASE_MANAGEMENT_API_URL = "https://api.supabase.com"


class SupabaseBootstrapError(Exception):
    """Errore durante il collegamento o il bootstrap del database Supabase."""


def verify_project_connection(project_url: str, pat: str, verify: bool = True) -> dict:
    """Verifica la connessione al progetto Supabase tramite Management API.

    Args:
        project_url: Project URL del progetto (es. https://xxxxx.supabase.co).
        pat: Personal Access Token per l'autenticazione alla Management API.

    Returns:
        Dict con stato di connessione e dettagli del progetto.

    Raises:
        SupabaseBootstrapError: se URL/PAT non validi o verifica fallisce.
    """
    if not project_url or not pat:
        raise SupabaseBootstrapError("Project URL e PAT sono obbligatori.")

    project_ref = extract_project_ref(project_url)
    if not project_ref:
        raise SupabaseBootstrapError("Impossibile estrarre il Project Reference ID.")

    headers = {"Authorization": f"Bearer {pat}"}
    url = f"{SUPABASE_MANAGEMENT_API_URL}/v1/projects/{project_ref}"
    try:
        response = requests.get(url, headers=headers, timeout=30, verify=verify)
    except RequestException as e:
        logger.error(f"Errore di connessione alla Management API di Supabase: {e}")
        raise SupabaseBootstrapError(f"Impossibile connettersi alla Management API di Supabase: {e}") from e

    if response.status_code == 200:
        return {"status": "ok", "project_ref": project_ref, "project": response.json()}

    if response.status_code == 401:
        raise SupabaseBootstrapError("PAT non valido o non autorizzato.")

    if response.status_code == 404:
        raise SupabaseBootstrapError("Progetto non trovato.")

    raise SupabaseBootstrapError(f"Errore durante la verifica del progetto: HTTP {response.status_code}")
