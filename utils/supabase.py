"""Utility per la configurazione e il collegamento Supabase del gestionale Private Barber Manager."""

import os
import re
from pathlib import Path
from typing import Optional

from urllib.parse import urlparse

_REDACTED = "***"
_DOTENV_KEY = "SUPABASE_VERIFY_SSL"


def extract_project_ref(project_url: str) -> Optional[str]:
    """Estrai il Project Reference ID dalla Project URL.

    Accetta URL del tipo ``https://<project-ref>.supabase.co`` (con o senza
    protocollo) e restituisce il Project Reference ID.

    Args:
        project_url: Project URL inserita dall'utente (es. ``https://xxxxx.supabase.co``).

    Returns:
        Il Project Reference ID estratto, oppure ``None`` se la URL non è valida o non contiene un riferimento.
    """
    url = (project_url or "").strip()
    if not url:
        return None
    parsed = urlparse(url if "//" in url else f"https://{url}")
    hostname = parsed.hostname or ""
    if not hostname:
        return None
    ref = hostname.split(".")[0].strip()
    return ref or None


def redact_secrets(text: str, *secrets: str) -> str:
    """Sostituisce ogni occorrenza di una stringa segreta in ``text`` con ``REDACTED``.

    Args:
        text: testo da pulire.
        *secrets: stringhe da mascherare.

    Returns:
        testo con le segreti sostituite.
    """
    result = text
    for secret in secrets:
        if secret:
            result = result.replace(secret, _REDACTED)
    return result


def mask_token(token: str) -> str:
    """Mostra solo l'ultimo 4 caratteri di un token di accesso.

    Args:
        token: PAT o qualsiasi token.

    Returns:
        Token mostrato in modo parzialmente mascherato.
    """
    if not token:
        return ""
    visible = min(4, len(token))
    if visible == len(token):
        return token
    return "****" + token[-visible:]


def _dotenv_path() -> Path:
    """Restituisce il percorso del file .env (override via BARBER_DOTENV)."""
    override = os.environ.get("BARBER_DOTENV")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent / ".env"


def ssl_verify() -> bool:
    """Restituisce il valore di verifica SSL per le chiamate a Supabase.

    Il valore viene letto dal file .env tramite la chiave ``SUPABASE_VERIFY_SSL``.
    Default: ``True`` (verifica attiva) se il file o la chiave non sono presenti.
    """
    path = _dotenv_path()
    if not path.exists():
        return True
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return True
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == _DOTENV_KEY:
            return value.strip().lower() not in ("false", "0", "no", "off")
    return True
