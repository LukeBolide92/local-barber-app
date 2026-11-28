"""Servizio per la modalita' database (locale / remoto) del gestionale.

Fase 9 (preliminare): selezione della modalita' database.

Responsabilita':
- Leggere la modalita' salvata (file JSON dedicato).
- Salvare la nuova modalita' (locale / remoto).

La modalita' non ancora scelta (None) indica che l'utente deve essere
guidato verso le impostazioni per la scelta iniziale.
"""

import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

MODE_FILE_NAME = "database_mode.json"
_VALID_MODES = ("local", "remote")
_APP_ROOT = Path(__file__).resolve().parent.parent


def get_mode() -> Optional[str]:
    """Restituisce la modalita' corrente ('local' | 'remote') oppure None se non decisa."""
    mode_file = _APP_ROOT / "data" / MODE_FILE_NAME
    if not mode_file.exists():
        return None
    try:
        data = json.loads(mode_file.read_text(encoding="utf-8"))
        mode = data.get("mode") if isinstance(data, dict) else None
        return mode if mode in _VALID_MODES else None
    except Exception:
        return None


def set_mode(mode: str) -> bool:
    """Salva la modalita' scelta ('local' | 'remote'). Ritorna True se salvato."""
    if mode not in _VALID_MODES:
        return False
    mode_file = _APP_ROOT / "data" / MODE_FILE_NAME
    try:
        mode_file.parent.mkdir(parents=True, exist_ok=True)
        mode_file.write_text(json.dumps({"mode": mode}), encoding="utf-8")
        return True
    except Exception:
        return False
