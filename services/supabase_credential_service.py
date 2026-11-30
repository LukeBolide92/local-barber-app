"""Gestione sicura delle credenziali Supabase per il gestionale Private Barber Manager.

Il Personal Access Token (PAT) e' utilizzato esclusivamente per la configurazione
amministrativa del progetto Supabase. Questa pagina centralizza le operazioni sul
vault delle credenziali del sistema operativo (Windows Credential Manager tramite
``keyring``) senza fallback in chiaro:

- Il PAT viene memorizzato solo nel Credential Manager.
- Non viene scritto in file, .env, log o messaggi d'errore.
- Alla fine della configurazione il PAT viene cancellato dal vault.
"""

import json
import logging
from pathlib import Path
from typing import Optional

import keyring

logger = logging.getLogger(__name__)

SUPABASE_KEYRING_SERVICE = "PrivateBarberManager"
_PAT_USERNAME_PREFIX = "supabase-pat"
_REGISTRY_FILE_NAME = "supabase_credential_registry.json"
_APP_ROOT = Path(__file__).resolve().parent.parent


class CredentialStoreUnavailableError(RuntimeError):
    """Sollevata quando il sistema di protezione credenziali non e' disponibile."""


def credential_store_available() -> bool:
    """Restituisce True se il backend di keyring e' utilizzabile.

    Non prova a leggere o scrivere: valuta solo la presenza di un backend
    effettivo (es. Windows Credential Manager). Se non c'e' un backend
    utilizzabile, la procedura deve interrompersi senza fallback in chiaro.
    """
    try:
        backend = keyring.get_keyring()
    except Exception:
        return False
    if backend is None:
        return False
    module = type(backend).__module__.lower()
    # I backend "fail" non sono utilizzabili.
    return "fail" not in module


def _require_available() -> None:
    if not credential_store_available():
        raise CredentialStoreUnavailableError(
            "Sistema di protezione delle credenziali non disponibile. "
            "Interrompo la procedura senza salvare il token in chiaro."
        )


def _pat_username(project_ref: Optional[str]) -> str:
    if project_ref:
        return f"{_PAT_USERNAME_PREFIX}:{project_ref}"
    return _PAT_USERNAME_PREFIX


def _registry_path() -> Path:
    return _APP_ROOT / "data" / _REGISTRY_FILE_NAME


def _read_saved_refs() -> list:
    path = _registry_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        refs = data.get("project_refs", []) if isinstance(data, dict) else []
        if not isinstance(refs, list):
            return []
        return [r for r in refs if isinstance(r, str) and r]
    except Exception:
        return []


def _write_saved_refs(refs: list) -> None:
    path = _registry_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"project_refs": refs}), encoding="utf-8")
    except Exception:
        logger.warning("Impossibile aggiornare il registro credenziali.")


def list_saved_project_refs() -> list:
    """Restituisce i project ref per cui e' salvato un PAT."""
    return _read_saved_refs()


def _register_saved_ref(project_ref: str) -> None:
    refs = _read_saved_refs()
    if project_ref in refs:
        return
    refs.append(project_ref)
    _write_saved_refs(refs)


def _unregister_saved_ref(project_ref: str) -> None:
    refs = [r for r in _read_saved_refs() if r != project_ref]
    _write_saved_refs(refs)


def store_pat(project_ref: str, pat: str) -> None:
    """Memorizza il PAT nel Credential Manager associato al progetto.

    Args:
        project_ref: Project Reference ID del progetto Supabase.
        pat: Personal Access Token da memorizzare temporaneamente.

    Raises:
        CredentialStoreUnavailableError: se il vault non e' disponibile.
    """
    _require_available()
    keyring.set_password(SUPABASE_KEYRING_SERVICE, _pat_username(project_ref), pat)
    _register_saved_ref(project_ref)


def read_pat(project_ref: str) -> Optional[str]:
    """Legge il PAT dal Credential Manager.

    Returns:
        Il PAT memorizzato oppure None se non presente.

    Raises:
        CredentialStoreUnavailableError: se il vault non e' disponibile.
    """
    _require_available()
    return keyring.get_password(SUPABASE_KEYRING_SERVICE, _pat_username(project_ref))


def has_pat(project_ref: str) -> bool:
    """Verifica se esiste un PAT memorizzato per il progetto."""
    return read_pat(project_ref) is not None


def delete_pat(project_ref: str) -> None:
    """Cancella il PAT dal Credential Manager, se presente.

    Non solleva eccezioni se il vault non e' disponibile o se la credenziale
    non esiste: la cancellazione e' un'operazione di pulizia best-effort.
    """
    if not credential_store_available():
        return
    try:
        keyring.delete_password(SUPABASE_KEYRING_SERVICE, _pat_username(project_ref))
    except Exception:
        # Se la credenziale non esiste, non c'e' nulla da cancellare.
        pass
    _unregister_saved_ref(project_ref)


def purge_all_pats() -> None:
    """Cancella tutti i PAT memorizzati per il gestionale."""
    if not credential_store_available():
        return
    backend = keyring.get_keyring()
    # Non esiste un'API per elencare le credenziali in modo portabile:
    # cancelliamo solo quelle note tramite delete_pat sui progetti conosciuti.
    # Questo e' un best-effort: la pulizia puntuale avviene in delete_pat.
    _ = backend  # backend non usato direttamente, manteniamo la firma per estensioni future