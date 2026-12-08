# Fase 4 - Gestione sicura delle credenziali (Supabase)

- [x] Test: redaction/mascheramento segreti (utils.supabase.redact_secrets, mask_token)
- [x] Test: servizio credenziali (keyring) store/read/delete
- [x] Test: nessuna fallback in chiaro se keyring non disponibile
- [x] Implementa utils/supabase.py: helper di redaction
- [x] Implementa services/supabase_credential_service.py: vault keyring
- [x] Wire UI app_pages/7_Impostazioni.py: PAT transient in memoria, niente credenziali in log/errori, pulizia
- [x] Esegui test suite completa e verifica output (70 passed)
- [x] Report doc/fase-4-gestione-credenziali.md

# Fase 10 - Query engine locale/remoto (implementazione)

Piano: `docs/superpowers/plans/2026-12-02-remote-query-engine.md`

- [x] Task 1: Client HTTP delle query remote (crea `services/supabase_query_service.py` + test)
- [x] Task 2: RemoteSession — lettura e idratazione (crea `db/remote_session.py` + test)
- [x] Task 3: RemoteSession — scritture transazionali (modifica `db/remote_session.py` + test)
- [x] Task 4: Dispatcher in `get_session()` (modifica `db/database.py` + test)
- [x] Task 5: `app.py` non migra SQLite in remoto (modifica `app.py` + test)
- [x] Task 6: Impostazioni — tab locale disabilitata in remoto (modifica `app_pages/7_Impostazioni.py` + test)
- [x] Task 7: Smoke test dei servizi reali e verifica finale (nuovo test + suite completa)
