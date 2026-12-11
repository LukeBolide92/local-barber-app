# Supabase Edge Function — `public-booking`

Questa Edge Function espone, tramite le funzioni RPC già presenti nello schema PostgreSQL `api`, gli endpoint pubblici di prenotazione (MVP).

La funzione si chiama `public-booking` e si espongono tre endpoint:

| Metodo | Endpoint | RPC |
|---|---|---|
| GET | `/services` | `api.get_public_services()` |
| GET | `/availability` | `api.get_public_availability(...)` |
| POST | `/bookings` | `api.create_public_booking(...)` |

La logica di business (validazione della disponibilità, creazione della prenotazione, conflitti) resta interamente nella funzione SQL. Questa Edge Function non duplica alcuna logica di prenotazione.

## 1. Prerequisiti

- Supabase CLI (`supabase --version`).

L'Edge Function è disponibile anche sul piano Free (limite indicativo di 500.000 invocazioni mensili; verificare la documentazione ufficiale aggiornata).

## 2. File

```
supabase/
├── config.toml
└── functions/
    └── public-booking/
        ├── index.ts
        └── README.md
```

## 3. Autenticazione (`verify_jwt = false`)

La configurazione `supabase/config.toml` contiene:

```toml
[functions.public-booking]
verify_jwt = false
```

`verify_jwt = false` rende la funzione pubblicamente raggiungibile senza JWT Supabase: le richieste al suo endpoint non devono includere un JWT. La sicurezza applicativa si basa sulla validazione degli input effettuata dall'Edge Function e sui controlli SQL esistenti (le funzioni RPC dello schema `api` restano invocabili solo con la `service_role`, che deve restare nei secrets server-side). La `SUPABASE_SERVICE_ROLE_KEY` non deve mai essere usata dal client pubblico.

## 4. Configurazione dei secrets

La funzione si autentica con la `service_role`. I segreti vanno impostati con il Supabase CLI:

```bash
supabase secrets set SUPABASE_URL=https://<project-ref>.supabase.co --project-ref <project-ref>
supabase secrets set SUPABASE_SERVICE_ROLE_KEY=<service-role-key> --project-ref <project-ref>
```

Oppure nella dashboard: **Project → Settings → Functions → Secrets**.

**Attenzione:** la chiave `service_role` deve essere utilizzata esclusivamente lato server, tramite i segreti della Edge Function. **Non deve mai essere usata dal client pubblico**, né inserita nel codice sorgente, nei file di configurazione o nel repository.

## 5. Configurazione dello schema `api` negli Exposed Schemas (passaggio manuale)

Lo schema PostgreSQL `api` contiene esclusivamente le funzioni RPC per la prenotazione pubblica e **deve essere aggiunto manualmente alla lista "Exposed Schemas"** (Project → Settings → API).

Senza questa configurazione la Data API non espone lo schema `api` e quindi le funzioni RPC non sarebbero invocabili dalla futura Edge Function.

Lo schema `barber_app` **non** va esposto: le tabelle interne restano private.

## 6. Deploy

```bash
supabase functions deploy public-booking
```

## 7. Endpoint

URL base: `https://<project-ref>.supabase.co/functions/v1/public-booking`

| Metodo | Endpoint | Parametri | RPC |
|---|---|---|---|
| GET | `/services` | — | `api.get_public_services()` |
| GET | `/availability` | `service_id` (obbligatorio, integer), `date` (obbligatorio, formato `YYYY-MM-DD`), `collaborator_id` (opzionale, integer), `slot_interval_minutes` (opzionale, default `15`, deve essere `> 0`) | `api.get_public_availability(...)` |
| POST | `/bookings` | body JSON: `client_name` (stringa non vuota), `client_phone` (stringa non vuota), `client_email` (opzionale, `null` o stringa email; una stringa vuota viene trattata come `null`), `service_id` (integer), `collaborator_id` (integer), `date` (formato `YYYY-MM-DD`), `time` (formato `HH:MM` o `HH:MM:SS`) | `api.create_public_booking(...)` |

Esempi di URL:

```text
GET  https://<project-ref>.supabase.co/functions/v1/public-booking/services

GET  https://<project-ref>.supabase.co/functions/v1/public-booking/availability?service_id=1&date=2027-01-15

POST https://<project-ref>.supabase.co/functions/v1/public-booking/bookings
```

Nota: `service_id` e `collaborator_id` sono **integer** (gli id delle tabelle interne), non UUID.

## 8. Esempi Postman

### GET /services

- Method: `GET`
- URL: `https://<project-ref>.supabase.co/functions/v1/public-booking/services`
- Headers: nessuno richiesto (la funzione usa la `service_role` lato server).

### GET /availability

- Method: `GET`
- URL: `https://<project-ref>.supabase.co/functions/v1/public-booking/availability?service_id=1&date=2027-01-15`
- Headers: nessuno richiesto.
- Query parameters opzionali: `collaborator_id=1`, `slot_interval_minutes=30`.

### POST /bookings

- Method: `POST`
- URL: `https://<project-ref>.supabase.co/functions/v1/public-booking/bookings`
- Headers: `Content-Type: application/json`
- Body (valori di esempio):

```json
{
  "client_name": "Mario Rossi",
  "client_phone": "3331234567",
  "client_email": null,
  "service_id": 1,
  "collaborator_id": 1,
  "date": "2027-01-15",
  "time": "10:30"
}
```

## 9. Risposte di esempio

### GET /services — successo

```json
{
  "data": [
    { "id": 1, "name": "Taglio base", "duration_minutes": 30, "price": 25.0 }
  ]
}
```

### GET /availability — successo

```json
{
  "data": [
    { "service_id": 1, "date": "2027-01-15", "collaborator_id": 1, "slot_start": "09:00:00", "slot_end": "09:15:00" }
  ]
}
```

### POST /bookings — successo

```json
{
  "data": [
    { "esito": "ok", "data": "2027-01-15", "ora": "10:30:00", "nome_servizio": "Taglio base", "nome_collaborator": "Mario" }
  ]
}
```

### Errori

Errori di validazione sollevati dalla Edge Function (risposta 400):

```json
{ "error": "Invalid service_id" }
{ "error": "Invalid date. Expected YYYY-MM-DD" }
{ "error": "Invalid collaborator_id" }
{ "error": "Invalid slot_interval_minutes" }
{ "error": "Invalid client_name" }
{ "error": "Invalid client_phone" }
{ "error": "Invalid client_email" }
{ "error": "Invalid time" }
{ "error": "Invalid JSON body" }
```

Errori derivanti dalla funzione SQL (mapping best-effort, mai dettagli SQL):

- 404: `{ "error": "Resource not found" }` (es. `Service non trovato: ...`, `Collaboratore non trovato: ...`)
- 409: `{ "error": "Booking conflict" }` (`Conflitto di orario: ...`)
- 400: `{ "error": "Invalid request" }` (es. giorno non lavorativo, orario fuori turno, data precedente alla data corrente, collaboratore inattivo, ecc.)
- 500: `{ "error": "Internal server error" }`

## 10. Note sulle adattamenti rispetto al codice di riferimento

- `service_id` e `collaborator_id` sono **integer** (non UUID), come da firma reale delle RPC (`p_service_id integer`, `p_collaborator_id integer`).
- `slot_interval_minutes`: default `15`; il vincolo effettivo della funzione SQL è `> 0` (non l'intervallo 5–60 indicato nel codice di riferimento).
- I controlli aggiuntivi di `api.create_public_booking` (data non precedente alla data corrente, orario sul grid di step 15, conflitto di sovrapposizione) sono eseguiti dalla funzione SQL; la Edge Function si limita a validare formato e tipi degli input.
- Il mapping HTTP degli errori delle RPC è best-effort: le funzioni SQL usano `RAISE EXCEPTION` senza SQLSTATE dedicato, quindi i messaggi noti vengono riconosciuti; i dettagli SQL non vengono mai esposti al client.

## 11. Sicurezza e configurazione Supabase

- `SUPABASE_SERVICE_ROLE_KEY` va usata esclusivamente lato server, tramite i secrets della Edge Function (vedi §4).
- Non utilizzare credenziali PostgreSQL.
- Non modificare i permessi SQL già definiti.
- Non concedere accesso `anon` o `authenticated` alle funzioni SQL.
- Non esporre lo schema interno `barber_app`.
- Per questo MVP il CORS `*` può essere mantenuto, ma documenta che prima della produzione andrà valutata una policy più restrittiva.
