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
from typing import Optional

import requests
from requests.exceptions import RequestException
from sqlalchemy import create_engine, inspect as sa_inspect

from db.database import Base
from utils.supabase import extract_project_ref, ssl_verify

logger = logging.getLogger(__name__)

SUPABASE_MANAGEMENT_API_URL = "https://api.supabase.com"

EXPECTED_TABLES = set(Base.metadata.tables.keys())


class SupabaseBootstrapError(Exception):
    """Errore durante il collegamento o il bootstrap del database Supabase."""


def verify_project_connection(project_url: str, pat: str, verify: Optional[bool] = None) -> dict:
    """Verifica la connessione al progetto Supabase tramite Management API.

    Args:
        project_url: Project URL del progetto (es. https://xxxxx.supabase.co).
        pat: Personal Access Token per l'autenticazione alla Management API.
        verify: Se ``None`` (default), la verifica viene letta dal file .env (chiave ``SUPABASE_VERIFY_SSL``); se ``False``, disattiva la verifica SSL (proxy/firewall aziendale).

    Returns:
        Dict con stato di connessione e dettagli del progetto.

    Raises:
        SupabaseBootstrapError: se URL/PAT non validi o verifica fallisce.
    """
    if not project_url or not pat:
        raise SupabaseBootstrapError("Project URL e PAT sono obbligatori.")

    if verify is None:
        verify = ssl_verify()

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


def analyze_schema(engine) -> dict:
    """Analizza lo schema del database e restituisce lo stato di riconoscimento.

    Prevede le quattro situazioni:
    - A: database vuoto (nessuna tabella applicativa presente).
    - B: database gia' configurato (tutte le tabelle attese presenti).
    - C: database incompleto (mancano alcune tabelle).
    - D: database incompatibile (strutture non riconosciute).

    Args:
        engine: SQLAlchemy engine collegato al database da analizzare.

    Returns:
        Dict con stato, tabelle esistenti, mancanti e aggiuntive.
    """
    inspector = sa_inspect(engine)
    existing_tables = set(inspector.get_table_names())
    expected_tables = set(Base.metadata.tables.keys())
    missing_tables = expected_tables - existing_tables
    extra_tables = existing_tables - expected_tables

    if not existing_tables:
        status = "empty"
    elif not missing_tables:
        status = "ready"
    else:
        status = "incomplete"

    return {
        "status": status,
        "existing_tables": sorted(existing_tables),
        "missing_tables": sorted(missing_tables),
        "extra_tables": sorted(extra_tables),
    }


def stamp_schema(url: str, revision: str = "head") -> None:
    """Marca il database come gia' migrato alla revisione data (one shot).

    Utile per database esistenti che hanno lo schema gia' creato ma che non hanno
    il controllo di versione di Alembic: permette di adottare il DB senza rieseguire
    le migrazioni (comportamento equivalente a Liquibase "already applied").
    """
    from alembic import command
    from alembic.config import Config
    from pathlib import Path

    project_root = Path(__file__).resolve().parent.parent
    ini_path = project_root / "alembic.ini"
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(project_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.stamp(cfg, revision)


def apply_migrations(url: str, revision: str = "head") -> None:
    """Applica le migrazioni Alembic in avanti (upgrade) al database con l'URL dato.

    Stesso meccanismo di ``stamp_schema``, ma per l'avanzamento delle migrazioni:
    esegue ``alembic upgrade <revision>`` sul database indicato.

    Args:
        url: SQLAlchemy URL del database (es. SQLite locale o Postgres remoto).
        revision: Revisione target (default: ``head``).

    Raises:
        Exception: se la migrazione fallisce.
    """
    from alembic import command
    from alembic.config import Config
    from pathlib import Path

    project_root = Path(__file__).resolve().parent.parent
    ini_path = project_root / "alembic.ini"
    cfg = Config(str(ini_path))
    cfg.set_main_option("script_location", str(project_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, revision)


def bootstrap_database(project_url: str, pat: str, db_url: str, verify: Optional[bool] = None) -> dict:
    """Esegue il bootstrap completo del database (collegamento, analisi, migrazioni).

    Flusso:
    1. Verifica la connessione al progetto Supabase tramite Management API.
    2. Analizza lo schema del database (stato: ``empty`` / ``ready`` / ``incomplete``).
    3. Se lo stato e' ``empty`` o ``incomplete``, applica le migrazioni (upgrade head).
    4. Esegue una verifica finale della struttura.

    Args:
        project_url: Project URL del progetto Supabase (es. ``https://<ref>.supabase.co``).
        pat: Personal Access Token per la Management API.
        db_url: SQLAlchemy URL del database da gestire (SQLite locale o Postgres remoto).
        verify: Se ``None`` (default), la verifica viene letta dal file .env (chiave ``SUPABASE_VERIFY_SSL``); se ``False``, disattiva la verifica SSL (proxy/firewall aziendale).

    Returns:
        Dict con lo stato del database e il flag ``migrated``.

    Raises:
        SupabaseBootstrapError: se la verifica del progetto fallisce.
        Exception: se l'applicazione delle migrazioni fallisce.
    """
    verify_project_connection(project_url, pat, verify=verify)

    engine = create_engine(db_url)
    try:
        analysis = analyze_schema(engine)
        if analysis["status"] in ("empty", "incomplete"):
            apply_migrations(db_url, "head")
            final_analysis = analyze_schema(engine)
            return {
                "status": final_analysis["status"],
                "existing_tables": final_analysis["existing_tables"],
                "missing_tables": final_analysis["missing_tables"],
                "extra_tables": final_analysis["extra_tables"],
                "migrated": True,
            }
        return {
            "status": analysis["status"],
            "existing_tables": analysis["existing_tables"],
            "missing_tables": analysis["missing_tables"],
            "extra_tables": analysis["extra_tables"],
            "migrated": False,
        }
    finally:
        engine.dispose()


def run_remote_migration_via_management_api(project_url: str, pat: str, verify: Optional[bool] = None) -> dict:
    """Esegue la migrazione SQL sul database remoto tramite Management API.

    Genera il SQL della migrazione in modalita' offline tramite Alembic e lo invia
    all'endpoint SQL della Management API di Supabase usando il PAT.

    Flusso:
    1. Verifica se lo schema `barber_app` esiste (se no -> lo crea).
    2. Verifica se la tabella `alembic_version` esiste e legge l'ultima versione.
    3. Determina il target di migrazione:
       - Nessuna versione / tabella assente -> `base:head` (tutte le migrazioni).
       - Versione presente -> `<version>:head` (solo successive).
    4. Genera SQL pulito (no CREATE TABLE alembic_version, no RETURNING).
    5. Esegue schema + migrazione via Management API.

    Args:
        project_url: Project URL del progetto (es. ``https://<ref>.supabase.co``).
        pat: Personal Access Token per la Management API.
        verify: Se ``None`` (default), la verifica viene letta dal file .env (chiave ``SUPABASE_VERIFY_SSL``); se ``False``, disattiva la verifica SSL (proxy/firewall aziendale).

    Returns:
        Dict con stato dell'esecuzione della migrazione.

    Raises:
        SupabaseBootstrapError: se Project Ref non estraibile, SQL non generabile, PAT non valido o errore API.
    """
    from alembic import command
    from alembic.config import Config
    from pathlib import Path
    import contextlib
    import io

    project_ref = extract_project_ref(project_url)
    if not project_ref:
        raise SupabaseBootstrapError("Impossibile estrarre il Project Reference ID.")

    if verify is None:
        verify = ssl_verify()

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", "postgresql://")

    url = f"{SUPABASE_MANAGEMENT_API_URL}/v1/projects/{project_ref}/database/query"

    create_schema_if_not_exists(pat, url, verify)

    create_alembic_version_if_not_exist(pat, url, verify)

    # 2) Verifica se la tabella alembic_version esiste e legge la versione
    current_revision = None
    try:
        query_response = requests.post(
            url,
            headers={"Authorization": f"Bearer {pat}"},
            json={"query": "SELECT version_num FROM barber_app.alembic_version;"},
            timeout=120,
            verify=verify,
        )
    except RequestException as e:
        logger.error(f"Errore di connessione durante la lettura della versione del database: {e}")
        raise SupabaseBootstrapError(f"Impossibile connettersi alla Management API durante la lettura della versione: {e}") from e

    if query_response.status_code in (200, 201, 204):
        try:
            query_data = query_response.json()
            rows = query_data.get("rows") if isinstance(query_data, dict) else None
            if not rows:
                rows = query_data if isinstance(query_data, list) else []
            versions = []
            for row in rows:
                if isinstance(row, dict):
                    val = row.get("version_num") or row.get("version") or next(iter(row.values()), None)
                elif isinstance(row, (list, tuple)) and row:
                    val = row[0]
                else:
                    val = None
                if val:
                    versions.append(str(val))
            if versions:
                current_revision = versions[0]
        except Exception:
            current_revision = None
    else:
        current_revision = None

    # 3) Determina target migrazione
    # - Nessuna versione -> base:head (tutte le migrazioni)
    # - Versione presente -> <version>:head (solo successive, scarta la versione e precedenti)
    migration_target = f"{current_revision}:head" if current_revision else "base:head"

    # 4) Genera SQL in modalita' offline
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        command.upgrade(cfg, migration_target, sql=True)
    sql = buffer.getvalue().strip()

    # 5) Pulizia SQL: rimuovi CREATE TABLE alembic_version (già creato sopra se necessario) e RETURNING
    # - Rimuovi statement CREATE TABLE barber_app.alembic_version (table creata in modo condizionale al punto 2b)
    import re
    sql = re.sub(r"CREATE TABLE barber_app\.alembic_version \([^;]*\);\s*", "", sql, flags=re.IGNORECASE | re.DOTALL)
    # - Rimuovi RETURNING barber_app.alembic_version.version_num
    sql = sql.replace("RETURNING barber_app.alembic_version.version_num", "")
    sql = sql.strip()

    if not sql:
        return {"status": "ok", "project_ref": project_ref, "sql_executed": True, "sql_length": len(sql), "schema": "barber_app"}

    # 6) Esegue la migrazione SQL
    try:
        response = requests.post(url, headers={"Authorization": f"Bearer {pat}"}, json={"query": sql}, timeout=120, verify=verify)
    except RequestException as e:
        logger.error(f"Errore di connessione durante la migrazione remota: {e}")
        raise SupabaseBootstrapError(f"Impossibile connettersi alla Management API durante la migrazione: {e}") from e

    if response.status_code in (200, 201, 204):
        return {"status": "ok", "project_ref": project_ref, "sql_executed": True, "sql_length": len(sql), "schema": "barber_app"}
    if response.status_code == 401:
        raise SupabaseBootstrapError("PAT non valido o non autorizzato.")
    if response.status_code == 404:
        raise SupabaseBootstrapError("Progetto non trovato.")
    raise SupabaseBootstrapError(f"Errore durante l'esecuzione della migrazione: HTTP {response.status_code}")

    # Esegue la migrazione SQL
    try:
        response = requests.post(url, headers={"Authorization": f"Bearer {pat}"}, json={"query": sql}, timeout=120, verify=verify)
    except RequestException as e:
        logger.error(f"Errore di connessione durante la migrazione remota: {e}")
        raise SupabaseBootstrapError(f"Impossibile connettersi alla Management API durante la migrazione: {e}") from e

    if response.status_code in (200, 201, 204):
        return {"status": "ok", "project_ref": project_ref, "sql_executed": True, "sql_length": len(sql), "schema": "barber_app"}
    if response.status_code == 401:
        raise SupabaseBootstrapError("PAT non valido o non autorizzato.")
    if response.status_code == 404:
        raise SupabaseBootstrapError("Progetto non trovato.")
    raise SupabaseBootstrapError(f"Errore durante l'esecuzione della migrazione: HTTP {response.status_code}")


def create_schema_if_not_exists(pat: str, url: str, verify: Optional[bool] = None):
    if verify is None:
        verify = ssl_verify()
    create_schema_sql = "CREATE SCHEMA IF NOT EXISTS barber_app;"
    try:
        schema_response = requests.post(url, headers={"Authorization": f"Bearer {pat}"},
                                        json={"query": create_schema_sql}, timeout=120, verify=verify)
    except RequestException as e:
        logger.error(f"Errore di connessione durante la creazione dello schema remoto: {e}")
        raise SupabaseBootstrapError(
            f"Impossibile connettersi alla Management API durante la creazione dello schema: {e}") from e
    if schema_response.status_code not in (200, 201, 204):
        raise SupabaseBootstrapError(
            f"Errore durante la creazione dello schema barber_app: HTTP {schema_response.status_code}")


def create_alembic_version_if_not_exist(pat: str, url: str, verify: Optional[bool] = None):
    if verify is None:
        verify = ssl_verify()
    create_version_table_sql = (
        "CREATE TABLE IF NOT EXISTS barber_app.alembic_version ("
        "version_num VARCHAR(32) NOT NULL,"
        " CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)"
        ");"
    )
    try:
        version_table_response = requests.post(
            url,
            headers={"Authorization": f"Bearer {pat}"},
            json={"query": create_version_table_sql},
            timeout=120,
            verify=verify,
        )
    except RequestException as e:
        logger.error(f"Errore di connessione durante la creazione della tabella alembic_version: {e}")
        raise SupabaseBootstrapError(
            f"Impossibile connettersi alla Management API durante la creazione della tabella alembic_version: {e}") from e
    if version_table_response.status_code not in (200, 201, 204):
        raise SupabaseBootstrapError(
            f"Errore durante la creazione della tabella barber_app.alembic_version: HTTP {version_table_response.status_code}"
        )
