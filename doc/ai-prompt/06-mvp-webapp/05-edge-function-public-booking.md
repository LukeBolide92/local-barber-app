# Implementazione Supabase Edge Function per prenotazioni pubbliche

## Obiettivo

Implementare una Supabase Edge Function che esponga le funzioni PostgreSQL già presenti nel progetto, rendendole utilizzabili dalla futura web app clienti.

**Non modificare le funzioni PostgreSQL, le migrazioni o la logica di business già implementata.**

Prima di procedere, verifica la struttura del repository e consulta:

- `doc/functional/api-public-booking-backend.md`
- `migrations/versions/202611280005_create_apifunctions.py`
- `migrations/versions/202611280006_api_hardening.py`

Verifica anche eventuali convenzioni Supabase/Deno già presenti nel repository.

## 1. File da creare

Crea questa struttura, se non esiste già:

```text
supabase/
└── functions/
    └── public-booking/
        ├── index.ts
        └── README.md
```

Non duplicare configurazioni già presenti.

## 2. Endpoint da esporre

La funzione si chiamerà `public-booking` e dovrà esporre:

| Metodo | Endpoint | Funzione SQL |
|---|---|---|
| GET | `/services` | `api.get_public_services()` |
| GET | `/availability` | `api.get_public_availability(...)` |
| POST | `/bookings` | `api.create_public_booking(...)` |

### GET /services

Restituisce i servizi pubblicabili tramite la funzione SQL esistente. Non ricostruire la query in TypeScript.

RPC:

```typescript
supabase.schema("api").rpc("get_public_services")
```

### GET /availability

Parametri query:

- `service_id` (obbligatorio, UUID)
- `date` (obbligatorio, formato `YYYY-MM-DD`)
- `collaborator_id` (opzionale, UUID)
- `slot_interval_minutes` (opzionale, default `15`)

RPC:

```typescript
supabase.schema("api").rpc("get_public_availability", {
  p_service_id: serviceId,
  p_date: date,
  p_collaborator_id: collaboratorId,
  p_slot_interval_minutes: interval,
})
```

### POST /bookings

Payload JSON:

```json
{
  "client_name": "Mario Rossi",
  "client_phone": "3331234567",
  "client_email": null,
  "service_id": "UUID",
  "collaborator_id": "UUID",
  "date": "2027-01-15",
  "time": "10:30"
}
```

RPC:

```typescript
supabase.schema("api").rpc("create_public_booking", {
  p_client_name: clientName,
  p_client_phone: clientPhone,
  p_client_email: clientEmail,
  p_service_id: serviceId,
  p_collaborator_id: collaboratorId,
  p_date: date,
  p_time: time,
})
```

La funzione SQL rimane l'unica responsabile della validazione definitiva della disponibilità e della creazione della prenotazione.

## 3. Implementazione di riferimento per index.ts

Utilizza Deno e `@supabase/supabase-js` versione 2. Adatta il codice solo se necessario per rispettare le firme SQL e le convenzioni effettive del repository.

```typescript
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const SUPABASE_URL = Deno.env.get("SUPABASE_URL");
const SUPABASE_SERVICE_ROLE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Content-Type": "application/json",
};

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), { status, headers: corsHeaders });
}

function isUuid(value: unknown): value is string {
  return typeof value === "string" &&
    /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value);
}

function isDate(value: string | null): value is string {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) &&
    parsed.toISOString().slice(0, 10) === value;
}

function isTime(value: unknown): value is string {
  return typeof value === "string" &&
    /^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$/.test(value);
}

function isNonEmptyString(value: unknown, maxLength: number): value is string {
  return typeof value === "string" &&
    value.trim().length > 0 &&
    value.trim().length <= maxLength;
}

function getClient() {
  if (!SUPABASE_URL || !SUPABASE_SERVICE_ROLE_KEY) {
    throw new Error("Missing Supabase environment secrets");
  }

  return createClient(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  try {
    const url = new URL(req.url);
    const endpoint = url.pathname.replace(/\/+$/, "").split("/").pop();
    const supabase = getClient();

    // GET /services
    if (req.method === "GET" && endpoint === "services") {
      const { data, error } = await supabase
        .schema("api")
        .rpc("get_public_services");

      if (error) {
        console.error("get_public_services failed:", error);
        return json({ error: "Unable to retrieve services" }, 500);
      }

      return json({ data });
    }

    // GET /availability
    if (req.method === "GET" && endpoint === "availability") {
      const serviceId = url.searchParams.get("service_id");
      const date = url.searchParams.get("date");
      const collaboratorId = url.searchParams.get("collaborator_id");
      const rawInterval = url.searchParams.get("slot_interval_minutes");
      const interval = rawInterval === null ? 15 : Number(rawInterval);

      if (!isUuid(serviceId)) {
        return json({ error: "Invalid service_id" }, 400);
      }
      if (!isDate(date)) {
        return json({ error: "Invalid date. Expected YYYY-MM-DD" }, 400);
      }
      if (collaboratorId !== null && !isUuid(collaboratorId)) {
        return json({ error: "Invalid collaborator_id" }, 400);
      }
      if (!Number.isInteger(interval) || interval < 5 || interval > 60) {
        return json({ error: "Invalid slot_interval_minutes" }, 400);
      }

      const { data, error } = await supabase
        .schema("api")
        .rpc("get_public_availability", {
          p_service_id: serviceId,
          p_date: date,
          p_collaborator_id: collaboratorId,
          p_slot_interval_minutes: interval,
        });

      if (error) {
        console.error("get_public_availability failed:", error);
        return json({ error: "Unable to retrieve availability" }, 500);
      }

      return json({ data });
    }

    // POST /bookings
    if (req.method === "POST" && endpoint === "bookings") {
      let body: Record<string, unknown>;

      try {
        body = await req.json();
      } catch {
        return json({ error: "Invalid JSON body" }, 400);
      }

      const {
        client_name,
        client_phone,
        client_email,
        service_id,
        collaborator_id,
        date,
        time,
      } = body;

      if (!isNonEmptyString(client_name, 120)) {
        return json({ error: "Invalid client_name" }, 400);
      }
      if (!isNonEmptyString(client_phone, 40)) {
        return json({ error: "Invalid client_phone" }, 400);
      }
      if (
        client_email !== undefined &&
        client_email !== null &&
        (typeof client_email !== "string" ||
          client_email.length > 254 ||
          !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(client_email))
      ) {
        return json({ error: "Invalid client_email" }, 400);
      }
      if (!isUuid(service_id) || !isUuid(collaborator_id)) {
        return json({ error: "Invalid service_id or collaborator_id" }, 400);
      }
      if (typeof date !== "string" || !isDate(date)) {
        return json({ error: "Invalid date" }, 400);
      }
      if (!isTime(time)) {
        return json({ error: "Invalid time" }, 400);
      }

      const { data, error } = await supabase
        .schema("api")
        .rpc("create_public_booking", {
          p_client_name: client_name.trim(),
          p_client_phone: client_phone.trim(),
          p_client_email: typeof client_email === "string"
            ? client_email.trim()
            : null,
          p_service_id: service_id,
          p_collaborator_id: collaborator_id,
          p_date: date,
          p_time: time,
        });

      if (error) {
        // Log internal details only on the server. Do not expose SQL errors.
        console.error("create_public_booking failed:", error);

        // TODO: Map known SQLSTATE/business errors to suitable HTTP statuses.
        // Do not classify every RPC error as a booking conflict.
        return json({ error: "Unable to create booking" }, 409);
      }

      return json({ data }, 201);
    }

    return json({
      error: "Not found. Use /services, /availability or /bookings.",
    }, 404);
  } catch (error) {
    console.error("public-booking unexpected error:", error);
    return json({ error: "Internal server error" }, 500);
  }
});
```

**Attenzione:** il codice è un riferimento iniziale. Verifica le firme reali delle RPC e migliora la mappatura degli errori HTTP: non restituire `409` indiscriminatamente per qualsiasi errore SQL. Distingui, se possibile tramite SQLSTATE/codici applicativi già presenti, errori di validazione/conflitto e problemi interni. Non esporre mai dettagli SQL al client.

## 4. Sicurezza e configurazione Supabase

- `SUPABASE_SERVICE_ROLE_KEY` deve essere utilizzata esclusivamente lato server, tramite secrets della Edge Function.
- Non inserirla nel codice sorgente, nel frontend o nel repository.
- Non utilizzare credenziali PostgreSQL.
- Non modificare i permessi SQL già definiti.
- Non concedere accesso `anon` o `authenticated` alle funzioni SQL.
- Non esporre lo schema interno `barber_app`.

Verifica che lo schema PostgreSQL `api` sia presente tra gli **Exposed Schemas** del progetto Supabase (Project Settings → API). Documenta il passaggio manuale nel README se necessario.

Verifica che `.schema("api").rpc(...)` sia compatibile con la configurazione effettiva di PostgREST/Supabase.

Per questo MVP il CORS `*` può essere mantenuto, ma documenta che prima della produzione andrà valutata una policy più restrittiva.

## 5. README.md

Crea `supabase/functions/public-booking/README.md` con:

1. Prerequisiti.
2. Configurazione dei secrets:
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY`
3. Configurazione dello schema `api` negli Exposed Schemas Supabase.
4. Comando di deploy:

   ```bash
   supabase functions deploy public-booking
   ```

5. Endpoint risultanti:

   ```text
   GET  https://PROJECT_REF.supabase.co/functions/v1/public-booking/services

   GET  https://PROJECT_REF.supabase.co/functions/v1/public-booking/availability?service_id=UUID&date=2027-01-15

   POST https://PROJECT_REF.supabase.co/functions/v1/public-booking/bookings
   ```

6. Esempi Postman per tutti e tre gli endpoint, con header richiesti e body JSON.
7. Esempi di risposte di successo e di errore.
8. Indicazione esplicita che la chiave `service_role` non deve mai essere usata dal client pubblico.

## 6. Verifiche finali

Prima di concludere:

- Verifica che le firme RPC corrispondano alle migrazioni esistenti.
- Verifica che la funzione sia compatibile con Deno e con la versione di Supabase JS utilizzata.
- Esegui formatter e controlli disponibili.
- Non modificare file estranei.
- Non creare nuove migrazioni SQL.
- Non duplicare la logica di prenotazione in TypeScript.
- Non realizzare ancora la web app clienti.
- Non introdurre automazioni di deploy o configurazione DNS.

Al termine, riporta:
- File creati.
- Eventuali modifiche aggiuntive e motivazione.
- Verifiche eseguite e relativi risultati.
- Eventuali passaggi manuali ancora necessari nella dashboard Supabase.

**Perimetro dell'attività:** esclusivamente il backend API della prenotazione pubblica, testabile tramite Postman.
