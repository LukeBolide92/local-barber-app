"""harden public booking functions (schema "api")

Revision ID: 202611280006_api_hardening
Revises: 202611280005_create_apifunctions
Create Date: 2026-11-28

"""
from alembic import op

# revision identifiers
revision = "202611280006_api_hardening"
down_revision = "202611280005_create_apifunctions"
branch_labels = None
depends_on = None


# ---------------------------------------------------------------------------
# SQL statements (PostgreSQL only). The migration is a no-op on SQLite.
# ---------------------------------------------------------------------------

_CREATE_SCHEMA_API = """CREATE SCHEMA IF NOT EXISTS api"""

# Ensure that the id columns of the internal tables have a usable sequence.
# On the Supabase database the tables were created with SQLAlchemy
# (sequences exist); if they are missing (e.g. fresh DB created from the
# Alembic migrations) we create them here.
_ENSURE_SEQUENCES = """
DO $seq$
BEGIN
    IF pg_get_serial_sequence('barber_app.clients', 'id') IS NULL THEN
        EXECUTE 'CREATE SEQUENCE barber_app.clients_id_seq';
        EXECUTE 'ALTER TABLE barber_app.clients ALTER COLUMN id SET DEFAULT nextval(''barber_app.clients_id_seq'')';
    END IF;
    IF pg_get_serial_sequence('barber_app.services', 'id') IS NULL THEN
        EXECUTE 'CREATE SEQUENCE barber_app.services_id_seq';
        EXECUTE 'ALTER TABLE barber_app.services ALTER COLUMN id SET DEFAULT nextval(''barber_app.services_id_seq'')';
    END IF;
    IF pg_get_serial_sequence('barber_app.collaborators', 'id') IS NULL THEN
        EXECUTE 'CREATE SEQUENCE barber_app.collaborators_id_seq';
        EXECUTE 'ALTER TABLE barber_app.collaborators ALTER COLUMN id SET DEFAULT nextval(''barber_app.collaborators_id_seq'')';
    END IF;
    IF pg_get_serial_sequence('barber_app.appointments', 'id') IS NULL THEN
        EXECUTE 'CREATE SEQUENCE barber_app.appointments_id_seq';
        EXECUTE 'ALTER TABLE barber_app.appointments ALTER COLUMN id SET DEFAULT nextval(''barber_app.appointments_id_seq'')';
    END IF;
END
$seq$"""

_ORIGINAL_CREATE_GET_PUBLIC_SERVICES = """
CREATE FUNCTION api.get_public_services()
RETURNS TABLE(id integer, name text, duration_minutes integer, price double precision)
LANGUAGE sql
SECURITY INVOKER
SET search_path = ''
AS $$
    SELECT s.id, s.name, s.duration_minutes, s.price
    FROM barber_app.services AS s
$$"""

_ORIGINAL_CREATE_GET_PUBLIC_AVAILABILITY = """
CREATE FUNCTION api.get_public_availability(
    p_service_id integer,
    p_date date,
    p_collaborator_id integer DEFAULT NULL,
    p_slot_interval_minutes integer DEFAULT 15
)
RETURNS TABLE(service_id integer, date date, collaborator_id integer, slot_start time, slot_end time)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
    v_service record;
    v_collab record;
    v_collab_ids integer[];
    v_i integer;
    v_interval integer;
    v_service_duration integer;
    v_cand_min integer;
    v_slot time;
    v_slot_end time;
    v_day_index integer;
    v_day_name text;
    v_ok boolean;
    v_parsed jsonb;
    v_d jsonb;
BEGIN
    -- 1. il servizio deve esistere
    SELECT id, duration_minutes INTO v_service
    FROM barber_app.services
    WHERE id = p_service_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Service non trovato: %', p_service_id;
    END IF;
    IF v_service.duration_minutes IS NULL OR v_service.duration_minutes <= 0 THEN
        RAISE EXCEPTION 'Durata servizio non valida per il service_id %', p_service_id;
    END IF;
    v_service_duration := v_service.duration_minutes;

    -- 2. intervallo di generazione slot valido
    IF p_slot_interval_minutes IS NULL OR p_slot_interval_minutes <= 0 THEN
        RAISE EXCEPTION 'Intervallo slot non valido';
    END IF;
    v_interval := p_slot_interval_minutes;

    -- 3. data valida
    IF p_date IS NULL THEN
        RAISE EXCEPTION 'Data non valida';
    END IF;

    -- 4. selezione dei collaboratori target
    IF p_collaborator_id IS NOT NULL THEN
        v_collab_ids := ARRAY[p_collaborator_id];
    ELSE
        SELECT ARRAY(SELECT id FROM barber_app.collaborators WHERE availability = 1) INTO v_collab_ids;
    END IF;

    v_day_index := EXTRACT(ISODOW FROM p_date)::int - 1;
    v_day_name := CASE v_day_index
        WHEN 0 THEN 'lunedì'
        WHEN 1 THEN 'martedì'
        WHEN 2 THEN 'mercoledì'
        WHEN 3 THEN 'giovedì'
        WHEN 4 THEN 'venerdì'
        WHEN 5 THEN 'sabato'
        ELSE 'domenica'
    END;

    FOREACH v_i IN ARRAY v_collab_ids LOOP
        SELECT id, availability, start_time, end_time, work_days INTO v_collab
        FROM barber_app.collaborators
        WHERE id = v_i;
        IF NOT FOUND THEN
            IF p_collaborator_id IS NOT NULL THEN
                RAISE EXCEPTION 'Collaboratore non trovato: %', v_i;
            END IF;
            CONTINUE;
        END IF;
        IF v_collab.availability <> 1 THEN
            IF p_collaborator_id IS NOT NULL THEN
                RAISE EXCEPTION 'Collaboratore inattivo: %', v_i;
            END IF;
            CONTINUE;
        END IF;

        -- 5. il giorno deve essere un giorno di lavoro (work_days: nomi italiani o indici 0-6;
        --    NULL = nessuna restrizione; JSON non valido = nessun giorno di lavoro)
        v_ok := false;
        IF v_collab.work_days IS NULL THEN
            v_ok := true;
        ELSE
            BEGIN
                v_parsed := v_collab.work_days::jsonb;
                IF jsonb_typeof(v_parsed) = 'array' THEN
                    FOR v_d IN SELECT jsonb_array_elements(v_parsed) LOOP
                        IF (jsonb_typeof(v_d) = 'number' AND (v_d #>> '{}')::int = v_day_index)
                           OR (jsonb_typeof(v_d) = 'string' AND lower(v_d #>> '{}') = v_day_name) THEN
                            v_ok := true;
                        END IF;
                    END LOOP;
                END IF;
            EXCEPTION WHEN OTHERS THEN
                v_ok := false;
            END;
        END IF;
        IF NOT v_ok THEN
            CONTINUE;
        END IF;

        -- 6. generazione dei slot candidati: start fissato a start_time,
        --    passo di v_interval minuti; il servizio deve rientrare nel turno.
        v_cand_min := EXTRACT(EPOCH FROM v_collab.start_time)::int / 60;
        WHILE v_cand_min + v_service_duration <= EXTRACT(EPOCH FROM v_collab.end_time)::int / 60 LOOP
            -- 7. i soli appuntamenti BOOKED occupano uno slot
            IF NOT EXISTS (
                SELECT 1
                FROM barber_app.appointments AS a
                JOIN barber_app.services AS s ON s.id = a.service_id
                WHERE a.collaborator_id = v_collab.id
                  AND a.date = p_date
                  AND a.status = 'BOOKED'
                  AND (EXTRACT(EPOCH FROM a.time)::int / 60) < (v_cand_min + v_service_duration)
                  AND v_cand_min < ((EXTRACT(EPOCH FROM a.time)::int / 60) + COALESCE(a.duration_minutes, s.duration_minutes, 60))
            ) THEN
                v_slot := (make_interval(mins => v_cand_min))::time;
                v_slot_end := (v_slot + make_interval(mins => v_interval))::time;
                RETURN QUERY SELECT v_service.id, p_date, v_collab.id, v_slot, v_slot_end;
            END IF;
            v_cand_min := v_cand_min + v_interval;
        END LOOP;
    END LOOP;
END
$$"""

_ORIGINAL_CREATE_CREATE_PUBLIC_BOOKING = """
CREATE FUNCTION api.create_public_booking(
    p_client_name text,
    p_client_phone text,
    p_client_email text,
    p_service_id integer,
    p_collaborator_id integer,
    p_date date,
    p_time time
)
RETURNS TABLE(esito text, data date, ora time, nome_servizio text, nome_collaboratore text)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
    v_service record;
    v_collab record;
    v_client_id integer;
    v_name_norm text;
    v_phone_norm text;
    v_match_count integer;
    v_duration integer;
    v_ok boolean;
    v_day_index integer;
    v_day_name text;
    v_parsed jsonb;
    v_d jsonb;
BEGIN
    -- 1. validazione input
    IF p_client_name IS NULL OR btrim(p_client_name) = '' THEN
        RAISE EXCEPTION 'Nome cliente obbligatorio';
    END IF;
    IF p_client_phone IS NULL OR btrim(p_client_phone) = '' THEN
        RAISE EXCEPTION 'Telefono cliente obbligatorio';
    END IF;
    IF p_service_id IS NULL THEN
        RAISE EXCEPTION 'service_id obbligatorio';
    END IF;
    IF p_collaborator_id IS NULL THEN
        RAISE EXCEPTION 'collaborator_id obbligatorio';
    END IF;
    IF p_date IS NULL OR p_time IS NULL THEN
        RAISE EXCEPTION 'Data e ora non valide';
    END IF;

    -- 2. servizio esistente e 3. durata/prezzo dal servizio
    SELECT id, name, duration_minutes, price INTO v_service
    FROM barber_app.services
    WHERE id = p_service_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Service non trovato: %', p_service_id;
    END IF;
    IF v_service.duration_minutes IS NULL OR v_service.duration_minutes <= 0 THEN
        RAISE EXCEPTION 'Durata servizio non valida per il service_id %', p_service_id;
    END IF;
    IF v_service.price IS NULL THEN
        RAISE EXCEPTION 'Prezzo servizio non valido per il service_id %', p_service_id;
    END IF;
    v_duration := v_service.duration_minutes;

    -- 4. collaboratore esistente e attivo
    SELECT id, availability, start_time, end_time, work_days, name INTO v_collab
    FROM barber_app.collaborators
    WHERE id = p_collaborator_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Collaboratore non trovato: %', p_collaborator_id;
    END IF;
    IF v_collab.availability <> 1 THEN
        RAISE EXCEPTION 'Collaboratore inattivo: %', p_collaborator_id;
    END IF;

    -- 5. giorno lavorativo
    v_day_index := EXTRACT(ISODOW FROM p_date)::int - 1;
    v_day_name := CASE v_day_index
        WHEN 0 THEN 'lunedì'
        WHEN 1 THEN 'martedì'
        WHEN 2 THEN 'mercoledì'
        WHEN 3 THEN 'giovedì'
        WHEN 4 THEN 'venerdì'
        WHEN 5 THEN 'sabato'
        ELSE 'domenica'
    END;
    v_ok := false;
    IF v_collab.work_days IS NULL THEN
        v_ok := true;
    ELSE
        BEGIN
            v_parsed := v_collab.work_days::jsonb;
            IF jsonb_typeof(v_parsed) = 'array' THEN
                FOR v_d IN SELECT jsonb_array_elements(v_parsed) LOOP
                    IF (jsonb_typeof(v_d) = 'number' AND (v_d #>> '{}')::int = v_day_index)
                       OR (jsonb_typeof(v_d) = 'string' AND lower(v_d #>> '{}') = v_day_name) THEN
                        v_ok := true;
                    END IF;
                END LOOP;
            END IF;
        EXCEPTION WHEN OTHERS THEN
            v_ok := false;
        END;
    END IF;
    IF NOT v_ok THEN
        RAISE EXCEPTION 'Giorno non lavorativo: %', p_date;
    END IF;

    -- 6. orario di lavoro (il servizio deve rientrare nel turno; niente crossing midnight)
    IF (EXTRACT(EPOCH FROM p_time)::int / 60) < (EXTRACT(EPOCH FROM v_collab.start_time)::int / 60) THEN
        RAISE EXCEPTION 'Orario di inizio fuori turno';
    END IF;
    IF (EXTRACT(EPOCH FROM p_time)::int / 60) + v_duration > (EXTRACT(EPOCH FROM v_collab.end_time)::int / 60) THEN
        RAISE EXCEPTION 'Prenotazione che supera l''orario di chiusura o la mezzanotte';
    END IF;

    -- 7. lock specifico per collaboratore e data
    PERFORM pg_advisory_xact_lock(p_collaborator_id, (p_date - DATE '1970-01-01'));

    -- 8. controllo sovrapposizioni con gli appuntamenti BOOKED
    IF EXISTS (
        SELECT 1
        FROM barber_app.appointments AS a
        JOIN barber_app.services AS s ON s.id = a.service_id
        WHERE a.collaborator_id = p_collaborator_id
          AND a.date = p_date
          AND a.status = 'BOOKED'
          AND (EXTRACT(EPOCH FROM a.time)::int / 60) < ((EXTRACT(EPOCH FROM p_time)::int / 60) + v_duration)
          AND (EXTRACT(EPOCH FROM p_time)::int / 60) < ((EXTRACT(EPOCH FROM a.time)::int / 60) + COALESCE(a.duration_minutes, s.duration_minutes, 60))
    ) THEN
        RAISE EXCEPTION 'Conflitto di orario: il collaboratore ha già un appuntamento in quel momento';
    END IF;

    -- 9. risoluzione cliente: riuso solo se un unico cliente corrisponde
    --    sia al nome normalizzato sia al telefono normalizzato.
    v_name_norm := lower(btrim(regexp_replace(p_client_name, '\\s+', ' ', 'g')));
    v_phone_norm := regexp_replace(btrim(p_client_phone), '[^0-9+]', '', 'g');
    SELECT COUNT(*) INTO v_match_count
    FROM barber_app.clients
    WHERE lower(btrim(regexp_replace(name, '\\s+', ' ', 'g'))) = v_name_norm
      AND regexp_replace(btrim(phone), '[^0-9+]', '', 'g') = v_phone_norm;
    IF v_match_count = 1 THEN
        SELECT id INTO v_client_id
        FROM barber_app.clients
        WHERE lower(btrim(regexp_replace(name, '\\s+', ' ', 'g'))) = v_name_norm
          AND regexp_replace(btrim(phone), '[^0-9+]', '', 'g') = v_phone_norm;
    ELSE
        INSERT INTO barber_app.clients (name, phone, email)
        VALUES (btrim(p_client_name), btrim(p_client_phone), NULLIF(btrim(p_client_email), ''))
        RETURNING id INTO v_client_id;
    END IF;

    -- 10. inserimento dell'appuntamento (snapshot del servizio attuale)
    INSERT INTO barber_app.appointments
        (client_id, service_id, collaborator_id, date, time, notes,
         status, payment_status, amount_paid, price, duration_minutes)
    VALUES (v_client_id, p_service_id, p_collaborator_id, p_date, p_time,
            NULL, 'BOOKED', 'UNPAID', NULL, v_service.price, v_duration);

    -- 11. conferma minimale
    RETURN QUERY
    SELECT 'ok'::text, p_date, p_time, v_service.name::text, v_collab.name::text;
END
$$"""

# Versioni "hardened" delle funzioni (usate in UPGRADE_SQL).
_HARDENED_CREATE_GET_PUBLIC_SERVICES = _ORIGINAL_CREATE_GET_PUBLIC_SERVICES.replace(
    "CREATE FUNCTION api.get_public_services()",
    "CREATE OR REPLACE FUNCTION api.get_public_services()",
)

_HARDENED_CREATE_GET_PUBLIC_AVAILABILITY = """CREATE OR REPLACE FUNCTION api.get_public_availability(
    p_service_id integer,
    p_date date,
    p_collaborator_id integer DEFAULT NULL,
    p_slot_interval_minutes integer DEFAULT 15
)
RETURNS TABLE(service_id integer, date date, collaborator_id integer, slot_start time, slot_end time)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
    v_service record;
    v_collab record;
    v_collab_ids integer[];
    v_i integer;
    v_interval integer;
    v_service_duration integer;
    v_cand_min integer;
    v_slot time;
    v_slot_end time;
    v_day_index integer;
    v_day_name text;
    v_ok boolean;
    v_parsed jsonb;
    v_d jsonb;
BEGIN
    -- 1. il servizio deve esistere
    SELECT id, duration_minutes INTO v_service
    FROM barber_app.services
    WHERE id = p_service_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Service non trovato: %', p_service_id;
    END IF;
    IF v_service.duration_minutes IS NULL OR v_service.duration_minutes <= 0 THEN
        RAISE EXCEPTION 'Durata servizio non valida per il service_id %', p_service_id;
    END IF;
    v_service_duration := v_service.duration_minutes;

    -- 2. intervallo di generazione slot valido
    IF p_slot_interval_minutes IS NULL OR p_slot_interval_minutes <= 0 THEN
        RAISE EXCEPTION 'Intervallo slot non valido';
    END IF;
    v_interval := p_slot_interval_minutes;

    -- 3. data valida
    IF p_date IS NULL THEN
        RAISE EXCEPTION 'Data non valida';
    END IF;

    -- 4. selezione dei collaboratori target
    IF p_collaborator_id IS NOT NULL THEN
        v_collab_ids := ARRAY[p_collaborator_id];
    ELSE
        SELECT ARRAY(SELECT id FROM barber_app.collaborators WHERE availability = 1) INTO v_collab_ids;
    END IF;

    v_day_index := EXTRACT(ISODOW FROM p_date)::int - 1;
    v_day_name := CASE v_day_index
        WHEN 0 THEN 'lunedì'
        WHEN 1 THEN 'martedì'
        WHEN 2 THEN 'mercoledì'
        WHEN 3 THEN 'giovedì'
        WHEN 4 THEN 'venerdì'
        WHEN 5 THEN 'sabato'
        ELSE 'domenica'
    END;

    FOREACH v_i IN ARRAY v_collab_ids LOOP
        SELECT id, availability, start_time, end_time, work_days INTO v_collab
        FROM barber_app.collaborators
        WHERE id = v_i;
        IF NOT FOUND THEN
            IF p_collaborator_id IS NOT NULL THEN
                RAISE EXCEPTION 'Collaboratore non trovato: %', v_i;
            END IF;
            CONTINUE;
        END IF;
        IF v_collab.availability <> 1 THEN
            IF p_collaborator_id IS NOT NULL THEN
                RAISE EXCEPTION 'Collaboratore inattivo: %', v_i;
            END IF;
            CONTINUE;
        END IF;

        -- 5bis: gli orari del collaboratore devono essere validi
        IF v_collab.start_time IS NULL OR v_collab.end_time IS NULL
           OR (EXTRACT(EPOCH FROM v_collab.end_time)::int / 60) <= (EXTRACT(EPOCH FROM v_collab.start_time)::int / 60) THEN
            RAISE EXCEPTION 'Orari del collaboratore non validi: %', v_collab.id;
        END IF;

        -- 5. il giorno deve essere un giorno di lavoro (work_days: nomi italiani o indici 0-6;
        --    NULL = nessuna restrizione; JSON non valido = nessun giorno di lavoro)
        v_ok := false;
        IF v_collab.work_days IS NULL THEN
            v_ok := true;
        ELSE
            BEGIN
                v_parsed := v_collab.work_days::jsonb;
                IF jsonb_typeof(v_parsed) = 'array' THEN
                    FOR v_d IN SELECT jsonb_array_elements(v_parsed) LOOP
                        IF (jsonb_typeof(v_d) = 'number' AND (v_d #>> '{}')::int = v_day_index)
                           OR (jsonb_typeof(v_d) = 'string' AND lower(v_d #>> '{}') = v_day_name) THEN
                            v_ok := true;
                        END IF;
                    END LOOP;
                END IF;
            EXCEPTION WHEN OTHERS THEN
                v_ok := false;
            END;
        END IF;
        IF NOT v_ok THEN
            CONTINUE;
        END IF;

        -- 6. generazione dei slot candidati: start fissato a start_time,
        --    passo di v_interval minuti; il servizio deve rientrare nel turno.
        v_cand_min := EXTRACT(EPOCH FROM v_collab.start_time)::int / 60;
        WHILE v_cand_min + v_service_duration <= EXTRACT(EPOCH FROM v_collab.end_time)::int / 60 LOOP
            -- 7. i soli appuntamenti BOOKED occupano uno slot
            IF NOT EXISTS (
                SELECT 1
                FROM barber_app.appointments AS a
                JOIN barber_app.services AS s ON s.id = a.service_id
                WHERE a.collaborator_id = v_collab.id
                  AND a.date = p_date
                  AND a.status = 'BOOKED'
                  AND (EXTRACT(EPOCH FROM a.time)::int / 60) < (v_cand_min + v_service_duration)
                  AND v_cand_min < ((EXTRACT(EPOCH FROM a.time)::int / 60) + COALESCE(a.duration_minutes, s.duration_minutes, 60))
            ) THEN
                v_slot := (make_interval(mins => v_cand_min))::time;
                v_slot_end := (v_slot + make_interval(mins => v_interval))::time;
                RETURN QUERY SELECT v_service.id, p_date, v_collab.id, v_slot, v_slot_end;
            END IF;
            v_cand_min := v_cand_min + v_interval;
        END LOOP;
    END LOOP;
END
$$"""

_HARDENED_CREATE_CREATE_PUBLIC_BOOKING = """CREATE OR REPLACE FUNCTION api.create_public_booking(
    p_client_name text,
    p_client_phone text,
    p_client_email text,
    p_service_id integer,
    p_collaborator_id integer,
    p_date date,
    p_time time
)
RETURNS TABLE(esito text, data date, ora time, nome_servizio text, nome_collaboratore text)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
    v_service record;
    v_collab record;
    v_client_id integer;
    v_name_norm text;
    v_phone_norm text;
    v_match_count integer;
    v_duration integer;
    v_ok boolean;
    v_day_index integer;
    v_day_name text;
    v_parsed jsonb;
    v_d jsonb;
BEGIN
    -- 1. validazione input
    IF p_client_name IS NULL OR btrim(p_client_name) = '' THEN
        RAISE EXCEPTION 'Nome cliente obbligatorio';
    END IF;
    IF p_client_phone IS NULL OR btrim(p_client_phone) = '' THEN
        RAISE EXCEPTION 'Telefono cliente obbligatorio';
    END IF;
    IF p_service_id IS NULL THEN
        RAISE EXCEPTION 'service_id obbligatorio';
    END IF;
    IF p_collaborator_id IS NULL THEN
        RAISE EXCEPTION 'collaborator_id obbligatorio';
    END IF;
    IF p_date IS NULL OR p_time IS NULL THEN
        RAISE EXCEPTION 'Data e ora non valide';
    END IF;

    -- 1bis: blocco prenotazioni nel passato (controllo lato database;
    --      usa CURRENT_DATE/CURRENT_TIME, cioè la timezone di sessione di PostgreSQL)
    IF p_date < CURRENT_DATE THEN
        RAISE EXCEPTION 'Data precedente alla data corrente';
    END IF;
    IF p_date = CURRENT_DATE AND p_time <= CURRENT_TIME THEN
        RAISE EXCEPTION 'Orario gia'' trascorso nella giornata corrente';
    END IF;

    -- 2. servizio esistente e 3. durata/prezzo dal servizio
    SELECT id, name, duration_minutes, price INTO v_service
    FROM barber_app.services
    WHERE id = p_service_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Service non trovato: %', p_service_id;
    END IF;
    IF v_service.duration_minutes IS NULL OR v_service.duration_minutes <= 0 THEN
        RAISE EXCEPTION 'Durata servizio non valida per il service_id %', p_service_id;
    END IF;
    IF v_service.price IS NULL THEN
        RAISE EXCEPTION 'Prezzo servizio non valido per il service_id %', p_service_id;
    END IF;
    v_duration := v_service.duration_minutes;

    -- 4. collaboratore esistente e attivo
    SELECT id, availability, start_time, end_time, work_days, name INTO v_collab
    FROM barber_app.collaborators
    WHERE id = p_collaborator_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Collaboratore non trovato: %', p_collaborator_id;
    END IF;
    IF v_collab.availability <> 1 THEN
        RAISE EXCEPTION 'Collaboratore inattivo: %', p_collaborator_id;
    END IF;

    -- 4bis: gli orari del collaboratore devono essere validi
    IF v_collab.start_time IS NULL OR v_collab.end_time IS NULL
       OR (EXTRACT(EPOCH FROM v_collab.end_time)::int / 60) <= (EXTRACT(EPOCH FROM v_collab.start_time)::int / 60) THEN
        RAISE EXCEPTION 'Orari del collaboratore non validi: %', p_collaborator_id;
    END IF;

    -- 5. giorno lavorativo
    v_day_index := EXTRACT(ISODOW FROM p_date)::int - 1;
    v_day_name := CASE v_day_index
        WHEN 0 THEN 'lunedì'
        WHEN 1 THEN 'martedì'
        WHEN 2 THEN 'mercoledì'
        WHEN 3 THEN 'giovedì'
        WHEN 4 THEN 'venerdì'
        WHEN 5 THEN 'sabato'
        ELSE 'domenica'
    END;
    v_ok := false;
    IF v_collab.work_days IS NULL THEN
        v_ok := true;
    ELSE
        BEGIN
            v_parsed := v_collab.work_days::jsonb;
            IF jsonb_typeof(v_parsed) = 'array' THEN
                FOR v_d IN SELECT jsonb_array_elements(v_parsed) LOOP
                    IF (jsonb_typeof(v_d) = 'number' AND (v_d #>> '{}')::int = v_day_index)
                       OR (jsonb_typeof(v_d) = 'string' AND lower(v_d #>> '{}') = v_day_name) THEN
                        v_ok := true;
                    END IF;
                END LOOP;
            END IF;
        EXCEPTION WHEN OTHERS THEN
            v_ok := false;
        END;
    END IF;
    IF NOT v_ok THEN
        RAISE EXCEPTION 'Giorno non lavorativo: %', p_date;
    END IF;

    -- 6. orario di lavoro (il servizio deve rientrare nel turno; niente crossing midnight)
    IF (EXTRACT(EPOCH FROM p_time)::int / 60) < (EXTRACT(EPOCH FROM v_collab.start_time)::int / 60) THEN
        RAISE EXCEPTION 'Orario di inizio fuori turno';
    END IF;
    IF (EXTRACT(EPOCH FROM p_time)::int / 60) + v_duration > (EXTRACT(EPOCH FROM v_collab.end_time)::int / 60) THEN
        RAISE EXCEPTION 'Prenotazione che supera l''orario di chiusura o la mezzanotte';
    END IF;

    -- 6bis: l'orario deve appartenere alla griglia di prenotazione pubblica (step 15 min da start_time)
    IF (EXTRACT(EPOCH FROM p_time)::int / 60 - EXTRACT(EPOCH FROM v_collab.start_time)::int / 60) % 15 <> 0 THEN
        RAISE EXCEPTION 'Orario fuori dalla griglia di prenotazione pubblica';
    END IF;

    -- 7. lock specifico per collaboratore e data
    PERFORM pg_advisory_xact_lock(p_collaborator_id, (p_date - DATE '1970-01-01'));

    -- 8. controllo sovrapposizioni con gli appuntamenti BOOKED
    IF EXISTS (
        SELECT 1
        FROM barber_app.appointments AS a
        JOIN barber_app.services AS s ON s.id = a.service_id
        WHERE a.collaborator_id = p_collaborator_id
          AND a.date = p_date
          AND a.status = 'BOOKED'
          AND (EXTRACT(EPOCH FROM a.time)::int / 60) < ((EXTRACT(EPOCH FROM p_time)::int / 60) + v_duration)
          AND (EXTRACT(EPOCH FROM p_time)::int / 60) < ((EXTRACT(EPOCH FROM a.time)::int / 60) + COALESCE(a.duration_minutes, s.duration_minutes, 60))
    ) THEN
        RAISE EXCEPTION 'Conflitto di orario: il collaboratore ha già un appuntamento in quel momento';
    END IF;

    -- 9. risoluzione cliente: riuso solo se un unico cliente corrisponde
    --    sia al nome normalizzato sia al telefono normalizzato.
    v_name_norm := lower(btrim(regexp_replace(p_client_name, '\\s+', ' ', 'g')));
    v_phone_norm := regexp_replace(btrim(p_client_phone), '[^0-9+]', '', 'g');
    SELECT COUNT(*) INTO v_match_count
    FROM barber_app.clients
    WHERE lower(btrim(regexp_replace(name, '\\s+', ' ', 'g'))) = v_name_norm
      AND regexp_replace(btrim(phone), '[^0-9+]', '', 'g') = v_phone_norm;
    IF v_match_count = 1 THEN
        SELECT id INTO v_client_id
        FROM barber_app.clients
        WHERE lower(btrim(regexp_replace(name, '\\s+', ' ', 'g'))) = v_name_norm
          AND regexp_replace(btrim(phone), '[^0-9+]', '', 'g') = v_phone_norm;
    ELSE
        INSERT INTO barber_app.clients (name, phone, email)
        VALUES (btrim(p_client_name), btrim(p_client_phone), NULLIF(btrim(p_client_email), ''))
        RETURNING id INTO v_client_id;
    END IF;

    -- 10. inserimento dell'appuntamento (snapshot del servizio attuale)
    INSERT INTO barber_app.appointments
        (client_id, service_id, collaborator_id, date, time, notes,
         status, payment_status, amount_paid, price, duration_minutes)
    VALUES (v_client_id, p_service_id, p_collaborator_id, p_date, p_time,
            NULL, 'BOOKED', 'UNPAID', NULL, v_service.price, v_duration);

    -- 11. conferma minimale
    RETURN QUERY
    SELECT 'ok'::text, p_date, p_time, v_service.name::text, v_collab.name::text;
END
$$"""

# Privileges: schema api and functions are usable only by service_role.
_REVOKE_SCHEMA = "REVOKE ALL ON SCHEMA api FROM PUBLIC, anon, authenticated"
_GRANT_SCHEMA_USAGE = "GRANT USAGE ON SCHEMA api TO service_role"
_GRANT_BARBER_APP_SCHEMA_USAGE = "GRANT USAGE ON SCHEMA barber_app TO service_role"
_REVOKE_FUNCTIONS = [
    "REVOKE ALL ON FUNCTION api.get_public_services() FROM PUBLIC, anon, authenticated",
    "REVOKE ALL ON FUNCTION api.get_public_availability(integer, date, integer, integer) FROM PUBLIC, anon, authenticated",
    "REVOKE ALL ON FUNCTION api.create_public_booking(text, text, text, integer, integer, date, time) FROM PUBLIC, anon, authenticated",
]
_GRANT_FUNCTIONS = [
    "GRANT EXECUTE ON FUNCTION api.get_public_services() TO service_role",
    "GRANT EXECUTE ON FUNCTION api.get_public_availability(integer, date, integer, integer) TO service_role",
    "GRANT EXECUTE ON FUNCTION api.create_public_booking(text, text, text, integer, integer, date, time) TO service_role",
]
# The service_role role is created by Supabase; create it if missing (idempotent).
_CREATE_SERVICE_ROLE = """
DO $role$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        CREATE ROLE service_role NOLOGIN;
    END IF;
END
$role$"""

# Tables of the internal schema: no access for PUBLIC/anon/authenticated.
_REVOKE_TABLES = [
    "REVOKE ALL ON TABLE barber_app.clients FROM PUBLIC, anon, authenticated",
    "REVOKE ALL ON TABLE barber_app.services FROM PUBLIC, anon, authenticated",
    "REVOKE ALL ON TABLE barber_app.collaborators FROM PUBLIC, anon, authenticated",
    "REVOKE ALL ON TABLE barber_app.appointments FROM PUBLIC, anon, authenticated",
]
_GRANT_TABLE_SELECT = [
    "GRANT SELECT ON TABLE barber_app.clients TO service_role",
    "GRANT SELECT ON TABLE barber_app.services TO service_role",
    "GRANT SELECT ON TABLE barber_app.collaborators TO service_role",
    "GRANT SELECT ON TABLE barber_app.appointments TO service_role",
]
_GRANT_TABLE_INSERT = [
    "GRANT INSERT ON TABLE barber_app.clients TO service_role",
    "GRANT INSERT ON TABLE barber_app.appointments TO service_role",
]
_GRANT_SEQUENCES = [
    "GRANT USAGE, SELECT ON SEQUENCE barber_app.clients_id_seq TO service_role",
    "GRANT USAGE, SELECT ON SEQUENCE barber_app.services_id_seq TO service_role",
    "GRANT USAGE, SELECT ON SEQUENCE barber_app.collaborators_id_seq TO service_role",
    "GRANT USAGE, SELECT ON SEQUENCE barber_app.appointments_id_seq TO service_role",
]

UPGRADE_SQL = [
    _CREATE_SCHEMA_API,
    _ENSURE_SEQUENCES,
    _HARDENED_CREATE_GET_PUBLIC_SERVICES,
    _HARDENED_CREATE_GET_PUBLIC_AVAILABILITY,
    _HARDENED_CREATE_CREATE_PUBLIC_BOOKING,
    _CREATE_SERVICE_ROLE,
    _REVOKE_SCHEMA,
    _GRANT_SCHEMA_USAGE,
    _GRANT_BARBER_APP_SCHEMA_USAGE,
] + _REVOKE_FUNCTIONS + _GRANT_FUNCTIONS + _REVOKE_TABLES + _GRANT_TABLE_SELECT + _GRANT_TABLE_INSERT + _GRANT_SEQUENCES


DOWNGRADE_SQL = [
    "DROP FUNCTION IF EXISTS api.create_public_booking(text, text, text, integer, integer, date, time)",
    "DROP FUNCTION IF EXISTS api.get_public_availability(integer, date, integer, integer)",
    "DROP FUNCTION IF EXISTS api.get_public_services()",
    _ORIGINAL_CREATE_GET_PUBLIC_SERVICES,
    _ORIGINAL_CREATE_GET_PUBLIC_AVAILABILITY,
    _ORIGINAL_CREATE_CREATE_PUBLIC_BOOKING,
    _REVOKE_SCHEMA,
    "REVOKE USAGE ON SCHEMA api FROM service_role",
    "REVOKE ALL ON TABLE barber_app.clients FROM service_role",
    "REVOKE ALL ON TABLE barber_app.services FROM service_role",
    "REVOKE ALL ON TABLE barber_app.collaborators FROM service_role",
    "REVOKE ALL ON TABLE barber_app.appointments FROM service_role",
    "REVOKE ALL ON SEQUENCE barber_app.clients_id_seq FROM service_role",
    "REVOKE ALL ON SEQUENCE barber_app.services_id_seq FROM service_role",
    "REVOKE ALL ON SEQUENCE barber_app.collaborators_id_seq FROM service_role",
    "REVOKE ALL ON SEQUENCE barber_app.appointments_id_seq FROM service_role",
    """
DO $drop_api$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'api'
          AND c.relkind IN ('r', 'v', 'm', 'S', 'f')
    ) THEN
        EXECUTE 'DROP SCHEMA api';
    END IF;
END
$drop_api$""",
]


def upgrade():
    if op.get_context().dialect.name != "postgresql":
        return
    for stmt in UPGRADE_SQL:
        op.execute(stmt)


def downgrade():
    if op.get_context().dialect.name != "postgresql":
        return
    for stmt in DOWNGRADE_SQL:
        op.execute(stmt)
