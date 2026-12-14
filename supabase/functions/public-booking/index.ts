import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const SUPABASE_URL = Deno.env.get("SUPABASE_URL");
const SUPABASE_SERVICE_ROLE_KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers":
    "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Content-Type": "application/json",
};

function json(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), { status, headers: corsHeaders });
}

function isDate(value: unknown): value is string {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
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

// I id delle tabelle interne (services, collaborators) sono integer,
// quindi gli id arrivano come number oppure come stringa numerica
// (es. query parameter).
function parseIntId(value: unknown): number | null {
  if (typeof value === "number" && Number.isInteger(value)) return value;
  if (typeof value === "string" && /^\d+$/.test(value)) {
    return Number.parseInt(value, 10);
  }
  return null;
}

function getClient() {
  if (!SUPABASE_URL || !SUPABASE_SERVICE_ROLE_KEY) {
    throw new Error("Missing Supabase environment secrets");
  }

  return createClient(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, {
    auth: { persistSession: false, autoRefreshToken: false },
  });
}

interface RpcError {
  code?: string | null;
  message?: string | null;
}

// Le funzioni SQL usano RAISE EXCEPTION senza SQLSTATE dedicato, quindi la
// mappatura HTTP si basa sui messaggi conosciuti. I dettagli SQL non
// vengono mai esposti al client.
const RPC_VALIDATION_FRAGMENTS = [
  "Collaboratore inattivo",
  "Intervallo slot non valido",
  "Data non valida",
  "Durata servizio non valida",
  "Prezzo servizio non valido",
  "Giorno non lavorativo",
  "Orari del collaboratore non validi",
  "Orario di inizio fuori turno",
  "Prenotazione che supera l'orario di chiusura o la mezzanotte",
  "Orario fuori dalla griglia di prenotazione pubblica",
  "Data precedente alla data corrente",
  "Orario gia' trascorso nella giornata corrente",
  "Nome cliente obbligatorio",
  "Telefono cliente obbligatorio",
  "service_id obbligatorio",
  "collaborator_id obbligatorio",
  "Data e ora non valide",
];

function rpcErrorStatus(error: RpcError): number {
  const message = typeof error.message === "string" ? error.message : "";
  if (message.includes("Conflitto di orario")) return 409;
  if (
    message.includes("Service non trovato") ||
    message.includes("Collaboratore non trovato")
  ) {
    return 404;
  }
  for (const fragment of RPC_VALIDATION_FRAGMENTS) {
    if (message.includes(fragment)) return 400;
  }
  return 500;
}

function rpcErrorMessage(status: number): string {
  switch (status) {
    case 400:
      return "Invalid request";
    case 404:
      return "Resource not found";
    case 409:
      return "Booking conflict";
    default:
      return "Internal server error";
  }
}

function rpcErrorResponse(error: RpcError): Response {
  const status = rpcErrorStatus(error);
  return json({ error: rpcErrorMessage(status) }, status);
}

Deno.serve(async (req: Request) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  try {
    const url = new URL(req.url);
    const endpoint = url.pathname.replace(/\/+$/, "").split("/").pop();

    // GET /services
    if (req.method === "GET" && endpoint === "services") {
      const supabase = getClient();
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
      const serviceIdParam = url.searchParams.get("service_id");
      const dateParam = url.searchParams.get("date");
      const collaboratorIdParam = url.searchParams.get("collaborator_id");
      const rawInterval = url.searchParams.get("slot_interval_minutes");

      const serviceId = parseIntId(serviceIdParam);
      if (serviceId === null) {
        return json({ error: "Invalid service_id" }, 400);
      }
      if (!isDate(dateParam)) {
        return json({ error: "Invalid date. Expected YYYY-MM-DD" }, 400);
      }
      let collaboratorId: number | null = null;
      if (collaboratorIdParam !== null) {
        const parsedCollaboratorId = parseIntId(collaboratorIdParam);
        if (parsedCollaboratorId === null) {
          return json({ error: "Invalid collaborator_id" }, 400);
        }
        collaboratorId = parsedCollaboratorId;
      }
      // Il default della firma SQL è 15; il vincolo effettivo e "> 0".
      let interval = 15;
      if (rawInterval !== null) {
        const parsedInterval = parseIntId(rawInterval);
        if (parsedInterval === null || parsedInterval <= 0) {
          return json({ error: "Invalid slot_interval_minutes" }, 400);
        }
        interval = parsedInterval;
      }

      const supabase = getClient();
      const { data, error } = await supabase
        .schema("api")
        .rpc("get_public_availability", {
          p_service_id: serviceId,
          p_date: dateParam,
          p_collaborator_id: collaboratorId,
          p_slot_interval_minutes: interval,
        });

      if (error) {
        console.error("get_public_availability failed:", error);
        return rpcErrorResponse(error);
      }

      return json({ data });
    }

    // POST /bookings
    if (req.method === "POST" && endpoint === "bookings") {
      let body: unknown;
      try {
        body = await req.json();
      } catch {
        return json({ error: "Invalid JSON body" }, 400);
      }
      if (typeof body !== "object" || body === null || Array.isArray(body)) {
        return json({ error: "Invalid JSON body" }, 400);
      }
      const payload = body as Record<string, unknown>;
      const {
        client_name,
        client_phone,
        client_email,
        service_id,
        collaborator_id,
        date,
        time,
      } = payload;

      if (!isNonEmptyString(client_name, 120)) {
        return json({ error: "Invalid client_name" }, 400);
      }
      if (!isNonEmptyString(client_phone, 40)) {
        return json({ error: "Invalid client_phone" }, 400);
      }
      if (client_email !== undefined && client_email !== null) {
        // Una stringa vuota viene trattata come NULL dalla funzione SQL
        // (NULLIF(btrim(p_client_email), '')).
        if (
          typeof client_email !== "string" ||
          client_email.trim().length > 254 ||
          (client_email.trim() !== "" &&
            !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(client_email))
        ) {
          return json({ error: "Invalid client_email" }, 400);
        }
      }
      const parsedServiceId = parseIntId(service_id);
      if (parsedServiceId === null) {
        return json({ error: "Invalid service_id" }, 400);
      }
      const parsedCollaboratorId = parseIntId(collaborator_id);
      if (parsedCollaboratorId === null) {
        return json({ error: "Invalid collaborator_id" }, 400);
      }
      if (typeof date !== "string" || !isDate(date)) {
        return json({ error: "Invalid date" }, 400);
      }
      if (!isTime(time)) {
        return json({ error: "Invalid time" }, 400);
      }

      const supabase = getClient();
      const { data, error } = await supabase
        .schema("api")
        .rpc("create_public_booking", {
          p_client_name: client_name.trim(),
          p_client_phone: client_phone.trim(),
          p_client_email:
            typeof client_email === "string" && client_email.trim() !== ""
              ? client_email.trim()
              : null,
          p_service_id: parsedServiceId,
          p_collaborator_id: parsedCollaboratorId,
          p_date: date,
          p_time: time,
        });

      if (error) {
        // Log internal details only on the server. Do not expose SQL errors.
        console.error("create_public_booking failed:", error);
        return rpcErrorResponse(error);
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
