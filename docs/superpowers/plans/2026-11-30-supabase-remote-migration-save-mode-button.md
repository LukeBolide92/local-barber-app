# Piano: Pulsante "Salva modalità" — avvio migrazione remota se credenziali salvate

Data: 2026-11-30
Fase: 9 (Supabase Auto Bootstrap — estensione UI)
Tipo: pianificazione esecutiva

## Obiettivo

Modificare il gestore **esistente** del pulsante `st.button("Salva modalità", type="secondary")`
nella pagina `app_pages/7_Impostazioni.py` (ramo in cui la modalità è già impostata):

- Alla pressione, se la modalità selezionata è `"remote"`, verificare che esistano credenziali
  Supabase salvate (project_url + PAT).
- Se le credenziali sono salvate → lanciare `run_remote_migration_via_management_api`.
- Se non lo sono → lanciare un errore "Mancano le credenziali supabase" e non salvare la modalità

## Requisiti / vincoli

- **No nuovi pulsanti**: riusare il pulsante esistente "Salva modalità".
- Unico punto di ingresso per lanciare la migrazione: `run_remote_migration_via_management_api(project_url, pat, verify=False)`.
- Errori gestiti con `SupabaseBootstrapError` (mai token esposto).
- Credenziali: PAT letto dal vault (`read_pat`); project_url derivabile da project ref (`https://<ref>.supabase.co`).

## Passi previsti

1. Aggiungere `read_pat` agli import di `services.supabase_credential_service` in `app_pages/7_Impostazioni.py`.
2. In `if st.button("Salva modalità", type="secondary"):` (ramo `else:` con `mode is not None`):
   - se `selected_mode == "remote"`:
     - determinare il saved ref (da `list_saved_project_refs()` + `st.session_state`);
     - se salvato → leggere PAT (`read_pat`) → costruire `project_url` → lanciare migrazione.

## Criteri di completamento

- Pulsante esistente riusato (nessun nuovo pulsante creato).
- Premendo "Salva modalità" con modalità remota + credenziali salvate → migrazione lanciata.
- Se mancano le credenziali → errore "Mancano le credenziali supabase" e non si salva la modalità.
- Suite verde.

## Esito (esecuzione corrente)

- Piano redatto e implementato.
- Gestore pulsante "Salva modalità" esteso: se modalità remota + credenziali salvate → lancia migrazione.
- Se mancano le credenziali → errore "Mancano le credenziali supabase" e non si salva la modalità.
- Suite: **98 passed**.
- Commit: `4271899`.
