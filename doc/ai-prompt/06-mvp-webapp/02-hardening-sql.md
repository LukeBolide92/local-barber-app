Hardening PostgreSQL Public Booking Functions – Private Barber Manager

Contesto

Stiamo sviluppando Private Barber Manager.

Repository: "LukeBolide92/local-barber-app"

Il commit di riferimento è:

"e7362b2b0c8f49ba56c5222389c0a5ad8089d36c"

Questo commit introduce:

- Migrazione Alembic "202611280005_create_apifunctions".
- Schema PostgreSQL "api".
- Funzioni:
  - "api.get_public_services"
  - "api.get_public_availability"
  - "api.create_public_booking"
- Test PostgreSQL e documentazione.

L'architettura attuale è stata approvata come direzione progettuale. Non vogliamo riscriverla.

Obiettivo

Eseguire un intervento di hardening mirato sulle funzioni PostgreSQL e sui relativi test, correggendo i problemi individuati durante la code review.

Non sviluppare la Edge Function in questa attività.

1. Correzione dei test PostgreSQL

File di riferimento:

"tests/test_api_public_functions_postgres.py"

Verificare e correggere la gestione di "pytestmark".

Attualmente sono presenti assegnazioni multiple che possono sovrascriversi.

Requisito:

- I test PostgreSQL devono essere saltati quando manca "BARBER_TEST_POSTGRES_DSN".
- Devono essere saltati anche quando manca il driver PostgreSQL necessario.
- Le due condizioni devono essere applicate contemporaneamente, senza sovrascrivere accidentalmente i marker precedenti.
- Il risultato deve essere chiaro nei report pytest.

2. Correzione della gestione delle transazioni nei test

Verificare l'helper "q()" e gli altri helper di accesso al database.

È stato individuato un possibile problema: le connessioni vengono chiuse senza commit e le transazioni possono essere annullate automaticamente.

Requisiti:

- Le operazioni di setup e fixture devono essere persistenti quando necessario.
- Le operazioni di verifica devono leggere dati effettivamente committati.
- Non introdurre commit indiscriminati nelle query di sola lettura.
- Gestire correttamente rollback e pulizia dei dati di test.
- Evitare che i test dipendano dall'ordine di esecuzione.

Aggiungere un test che dimostri che una prenotazione creata dalla funzione viene effettivamente persistita e che il cliente associato è presente nel database.

3. Test di concorrenza reali

Verificare il comportamento di "api.create_public_booking" quando due richieste cercano di prenotare contemporaneamente lo stesso slot.

La funzione utilizza "pg_advisory_xact_lock": vogliamo dimostrare che il meccanismo funzioni realmente.

Implementare test PostgreSQL con due connessioni indipendenti e transazioni concorrenti.

Scenari obbligatori:

A. Due richieste per lo stesso collaboratore, stesso giorno e stesso orario:

- Una sola prenotazione deve essere accettata.
- La seconda deve essere rifiutata per conflitto.
- Non devono esistere appuntamenti duplicati.

B. Due richieste per lo stesso collaboratore e giorno, ma orari non sovrapposti:

- Entrambe devono poter essere accettate.

C. Due richieste per collaboratori differenti:

- Non devono bloccarsi inutilmente a vicenda.

D. Due richieste per lo stesso collaboratore con orari differenti ma durate che si sovrappongono:

- Una sola deve essere accettata.

I test devono utilizzare PostgreSQL reale, non mock o simulazioni del lock.

Se il DSN non è disponibile, devono risultare skipped, non passare falsamente.

4. Validazione degli orari del collaboratore

Verificare "api.get_public_availability" e "api.create_public_booking".

Gestire esplicitamente:

- "start_time IS NULL"
- "end_time IS NULL"
- eventuali valori incoerenti, se compatibili con i vincoli del modello esistente.

Una configurazione senza orario valido non deve generare slot prenotabili.

La funzione di creazione deve rifiutare la prenotazione se gli orari del collaboratore non sono validi.

Non introdurre nuovi campi o modifiche allo schema dei collaboratori.

5. Blocco delle prenotazioni nel passato

La funzione "api.create_public_booking" deve rifiutare:

- date precedenti alla data corrente;
- orari già trascorsi nella giornata corrente.

Il controllo deve essere eseguito lato database, non demandato al frontend.

Attenzione al fuso orario:

- utilizzare una logica coerente con il fuso orario del progetto;
- non introdurre conversioni arbitrarie;
- documentare chiaramente quale timezone viene utilizzata.

Aggiungere test per entrambi i casi.

6. Validazione della griglia degli slot

Verificare che "api.create_public_booking" accetti esclusivamente orari appartenenti alla griglia di prenotazione pubblica.

Attualmente la disponibilità utilizza slot da 15 minuti.

Requisiti:

- La prenotazione deve rispettare la stessa granularità.
- Non devono essere accettati orari arbitrari inviati direttamente tramite API.
- Non duplicare inutilmente la logica di calcolo degli slot.
- Mantenere la coerenza tra disponibilità restituita e prenotazione effettivamente accettata.

Se esistono motivazioni architetturali per non applicare questa restrizione, documentarle prima di modificarne il comportamento.

7. Configurazione Supabase – Exposed Schemas

Analizzare la dipendenza dalla configurazione manuale degli Exposed Schemas di Supabase per rendere raggiungibile lo schema "api" tramite PostgREST.

Obiettivo commerciale:
il barbiere non deve essere costretto a eseguire configurazioni manuali nella Dashboard Supabase.

Per questa attività:

- verificare se esiste un modo supportato e sicuro per automatizzare la configurazione;
- valutare la compatibilità con il bootstrap Supabase già presente;
- non introdurre nuove dipendenze o credenziali più potenti senza necessità;
- non modificare il flusso di bootstrap se non è possibile farlo in modo affidabile.

Se l'automazione non è realizzabile in questa fase, documentare chiaramente il limite e proporre la soluzione tecnica più adatta per una fase successiva.

Non simulare un'automazione che in realtà richiede ancora un intervento manuale.

8. Vincoli architetturali

Questi vincoli sono obbligatori:

- Mantenere le tre funzioni PostgreSQL esistenti.
- Mantenere lo schema "api" separato da "barber_app".
- Mantenere "SECURITY INVOKER".
- Mantenere "search_path = ''".
- Mantenere i riferimenti espliciti agli schemi.
- Non concedere accesso alle funzioni a "anon" o "authenticated".
- Non esporre direttamente le tabelle interne.
- Non esporre "service_role" al frontend.
- Non modificare la logica esistente di gestione degli appuntamenti, salvo quanto strettamente necessario per la sicurezza delle prenotazioni pubbliche.
- Non introdurre modifiche non necessarie alle migrazioni precedenti.

9. Compatibilità Alembic e bootstrap

Qualsiasi modifica SQL deve essere compatibile con il sistema di migrazione già presente.

Verificare:

- generazione SQL offline Alembic;
- compatibilità con "run_remote_migration_via_management_api";
- possibilità di eseguire la migrazione tramite il bootstrap esistente;
- correttezza di upgrade e downgrade.

Non richiedere al barbiere di eseguire manualmente SQL Editor o comandi terminale.

Se è necessaria una nuova migrazione, crearla con dipendenza corretta dalla migrazione precedente.

10. Cosa NON fare

Non implementare:

- Edge Function;
- frontend della web app clienti;
- notifiche SMS o WhatsApp;
- autenticazione clienti;
- cancellazione autonoma delle prenotazioni;
- multi-tenancy;
- deployment automatico delle Edge Functions;
- modifiche grafiche Streamlit;
- nuove funzionalità non richieste.

Non fare refactoring generale.

Non modificare "RemoteSession", i servizi CRUD esistenti o il flusso di gestione locale SQLite.

11. Deliverable

Al termine fornire:

1. Elenco dei file modificati.
2. Descrizione delle correzioni effettuate.
3. Eventuali nuove migrazioni introdotte.
4. Risultato dei test pytest.
5. Risultato dei test PostgreSQL reali, specificando chiaramente se sono stati eseguiti o saltati.
6. Risultato dei test di concorrenza.
7. Risultato della generazione SQL offline Alembic.
8. Eventuali limitazioni ancora presenti.
9. Istruzioni precise per verificare il risultato su un progetto Supabase.

Non dichiarare superato un test che non è stato effettivamente eseguito.

12. Modalità di lavoro

- Crea un branch dedicato partendo dall'attuale "master".
- Prima di modificare, analizza i file coinvolti e conferma i problemi.
- Procedi con modifiche piccole e mirate.
- Esegui i test disponibili.
- Non fare commit e non fare push senza mia autorizzazione.
- Non modificare direttamente "master".

L'obiettivo è rendere affidabile il backend PostgreSQL delle prenotazioni pubbliche, senza anticipare lo sviluppo della Edge Function. 