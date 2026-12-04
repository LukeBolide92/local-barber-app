REVISIONE FINALE — SICUREZZA E COMPLETAMENTO ARCHITETTURA SUPABASE

Leggi:

- doc/functional/analisi-architetturale.md
- doc/functional/analisi-architetturale-revisione.md

La seconda revisione è valida come base architetturale. Non ripartire da zero.

Devi risolvere le seguenti criticità prima dell'approvazione definitiva.

1. Correzione delle policy RLS

Rivedi gli esempi della sezione 3.

Problemi già individuati:

- La policy collaboratore sugli appuntamenti non verifica che l'appuntamento appartenga al collaboratore associato all'UID.
- La policy owner è mostrata soltanto per clients e non definisce una strategia completa per tutte le tabelle.
- Non è definito come vengono protette le operazioni INSERT, UPDATE e DELETE.
- Non è chiarita la collocazione delle tabelle di autorizzazione rispetto agli schemi esposti.

Progetta una matrice completa di autorizzazioni per:

- Owner.
- Collaboratore.
- Utente anonimo.
- Utente autenticato non autorizzato.

Per ogni tabella indica i permessi SELECT, INSERT, UPDATE e DELETE.

Le policy devono verificare l'appartenenza reale dell'utente ai record autorizzati.

Non utilizzare claim JWT arbitrari come unica fonte di autorizzazione.

Prevedi test automatici RLS per ogni ruolo.

2. Correzione delle funzioni RPC

Correggi l'esempio fn_create_public_appointment.

Una funzione RPC invocabile tramite PostgREST non deve utilizzare RETURNS trigger.

Definisci un tipo di ritorno appropriato.

Risolvi inoltre la collocazione della funzione:

- Lo schema interno non deve essere esposto inutilmente.
- La funzione deve essere realmente invocabile dall'app pubblica.
- Nessuna funzione amministrativa deve diventare pubblica.
- I privilegi EXECUTE devono essere espliciti.

Preferisci SECURITY INVOKER.

Se SECURITY DEFINER è necessario, documenta una soluzione con search_path vuoto, nomi qualificati, privilegi minimi e verifica degli input.

Non collocare funzioni privilegiate in uno schema API esposto senza una motivazione e una revisione di sicurezza specifica.

3. Concorrenza delle prenotazioni

Rivedi il lock globale:

pg_advisory_xact_lock(hashtext('appointment_conflict'))

È troppo generico per essere la soluzione definitiva.

Valuta:

- Lock per collaboratore e giorno.
- Vincoli PostgreSQL sugli intervalli, se applicabili.
- Controllo atomico delle sovrapposizioni.
- Durata del servizio.
- Orari lavorativi e pause.
- Fuso orario.
- Stati degli appuntamenti che devono bloccare uno slot.

L'obiettivo è impedire prenotazioni concorrenti sullo stesso intervallo senza bloccare inutilmente tutte le altre prenotazioni.

4. Onboarding e gestione utenti

Definisci un flusso completo senza service_role key distribuita nei client.

Primo titolare:

- Registrazione tramite Supabase Auth.
- Bootstrap atomico del primo owner.
- Chiusura definitiva del bootstrap dopo il primo utilizzo.
- Protezione da registrazioni concorrenti e tentativi di acquisizione del ruolo owner.

Collaboratori:

- Creazione invito da parte del titolare.
- Token di invito casuale, monouso e con scadenza.
- Conservazione del token in forma hash nel database.
- Registrazione del collaboratore tramite Auth.
- Riscatto atomico dell'invito.
- Associazione UID ↔ collaborator_id.
- Revoca degli accessi.

Non prevedere che il gestionale possa assegnare liberamente il ruolo owner modificando una tabella.

5. Aggregazioni Data API

Rivedi la classificazione COUNT, SUM e GROUP BY.

Verifica le funzionalità PostgREST realmente supportate e le relative configurazioni.

Non classificare automaticamente ogni COUNT o SUM come RPC obbligatoria.

Usa RPC quando necessarie per aggregazioni complesse, GROUP BY, HAVING o logiche di report che non possono essere eseguite efficientemente dalla Data API.

6. Prenotazioni pubbliche e protezione dagli abusi

Rivedi la decisione di escludere Edge Functions nel primo rilascio.

Valuta concretamente:

- CAPTCHA o Cloudflare Turnstile.
- Rate limiting per la creazione delle prenotazioni.
- Validazione lato server.
- Protezione da richieste automatizzate.
- Limitazione dei dati restituiti.
- Protezione contro enumerazione dei clienti e degli appuntamenti.

Distingui i rate limit di Supabase Auth, Management API e Data API.

Non dichiarare protetta una RPC pubblica soltanto perché utilizza la publishable key.

Confronta:
A. RPC pubblica diretta.
B. Edge Function con verifica CAPTCHA e invocazione RPC.

Valuta sicurezza, costi, complessità e manutenzione per il nostro modello commerciale.

7. Hosting dell'app di prenotazione

Il progetto deve chiarire che Supabase non ospita automaticamente il frontend web personalizzato.

Valuta:

- Widget incorporabile nel sito del barbiere.
- Hosting statico esterno.
- Distribuzione di una pagina di prenotazione dedicata.

Preferenza: soluzione che non richieda al barbiere di gestire infrastrutture o configurazioni tecniche complesse.

Non introdurre un backend centrale obbligatorio.

8. Migrazioni

Mantieni la distinzione tra setup iniziale e migrazioni successive.

Verifica concretamente le possibilità di:

- OAuth Management API.
- PAT scoped temporanei.
- Supabase CLI.
- Endpoint SQL sperimentale.
- Procedure di deployment automatico da Windows.

Non considerare risolto il problema delle migrazioni finché non è identificato un percorso concretamente utilizzabile.

9. Output

Aggiorna esclusivamente:

doc/functional/analisi-architetturale-revisione.md

Aggiungi:

- Matrice completa delle autorizzazioni.
- Flussi di onboarding.
- Architettura delle RPC.
- Strategia anti-abuso.
- Strategia di hosting frontend.
- Decisioni aggiornate.
- Questioni ancora aperte.

Per ogni decisione specifica vantaggi, svantaggi, impatto sul codice e sulla manutenzione.

Non modificare codice Python, migrazioni o test.

Non effettuare commit.

Non iniziare l'implementazione.

Voglio una specifica architetturale pronta per essere valutata e approvata. 