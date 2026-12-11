# Correzioni Edge Function `public-booking`

Applica queste modifiche al codice esistente in `supabase/functions/public-booking/`. Non riscrivere la funzione e non modificare le migrazioni SQL.

## 1. Configurazione JWT

Nel file `supabase/config.toml`, aggiungi:

```toml
[functions.public-booking]
verify_jwt = false
```

Se il file esiste già, conserva le configurazioni presenti. La funzione deve essere pubblicamente raggiungibile senza JWT Supabase. La `SUPABASE_SERVICE_ROLE_KEY` deve restare esclusivamente nei secrets server-side.

## 2. Mapping degli errori

In `index.ts`, correggi `rpcErrorStatus()`:
- `Collaboratore inattivo` deve restituire HTTP 400.
- Errori di validazione: HTTP 400.
- Conflitti di prenotazione identificati con certezza: HTTP 409.
- Errori imprevisti: HTTP 500.

Non classificare tutti gli errori RPC come conflitti e non esporre dettagli SQL al client.

## 3. README

Aggiorna il README:
- Supabase Pro non è un requisito per usare le Edge Functions.
- Indica il limite del piano Free come da documentazione ufficiale aggiornata (500.000 invocazioni mensili, se ancora valido).
- Spiega che `verify_jwt = false` rende pubblica la funzione e che la sicurezza applicativa si basa sulla validazione degli input e sui controlli SQL esistenti.

## Vincoli e verifiche

Non modificare SQL, migrazioni o logica di prenotazione. Non aggiungere dipendenze né fare refactoring extra.

Esegui i controlli disponibili e verifica configurazione JWT, mapping HTTP 400/409/500 e coerenza del README. Alla fine indica file modificati, test eseguiti ed eventuali problemi residui.
