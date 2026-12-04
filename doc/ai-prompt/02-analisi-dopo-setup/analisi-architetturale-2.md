REVISIONE ANALISI ARCHITETTURALE — SUPABASE MULTI-CLIENT

Leggi integralmente:

"doc/functional/analisi-architetturale.md"

L'analisi è valida e non deve essere riscritta da zero.

Devi effettuare una revisione critica delle decisioni architetturali e correggere i punti sotto indicati.

1. Separazione dell'accesso ai dati

Rivedi la proposta di mantenere RemoteSession come componente definitivo.

La Data API Supabase non è un protocollo SQL e non può essere trattata come un normale backend PostgreSQL.

Valuta un'architettura basata su repository/adapters:

- SQLiteRepository: SQLAlchemy.
- SupabaseRepository: Supabase Python SDK / Data API / RPC.

La logica applicativa deve essere indipendente dall'implementazione del repository.

Indica quali servizi possono essere mantenuti e quali devono essere adattati.

RemoteSession può essere mantenuto temporaneamente durante la migrazione, ma non deve essere considerato automaticamente parte dell'architettura definitiva.

2. Capacità effettive della Data API

Rivedi la classificazione delle operazioni.

Non classificare automaticamente tutte le aggregazioni come incompatibili.

Verifica:

- Filtri.
- Relazioni e embedding.
- COUNT e aggregate.
- GROUP BY.
- Paginazione.
- RPC.
- Transazioni.

Distingui chiaramente le funzionalità supportate direttamente, quelle disponibili tramite configurazione e quelle che richiedono RPC.

Evita RPC inutili.

3. Sicurezza RLS

Rivedi integralmente gli esempi di policy RLS della sezione 3.5.

Non utilizzare un semplice claim JWT "role=owner" come unica garanzia di autorizzazione.

Progetta:

- Associazione tra Supabase Auth UID e titolare.
- Ruolo owner assegnato in modo sicuro.
- Collaboratori e relative autorizzazioni.
- Accesso anonimo limitato.
- Separazione tra dati pubblici e privati.
- Protezione delle funzioni RPC.

Valuta uno schema API esposto separato dagli oggetti interni.

Ogni tabella esposta deve avere grants e RLS esplicitamente definiti.

Per le funzioni SECURITY DEFINER valuta attentamente search_path, proprietario, privilegi EXECUTE e validazione degli input.

4. Prenotazioni pubbliche

Progetta una soluzione che non richieda necessariamente Edge Functions per il primo rilascio.

Valuta RPC PostgreSQL per:

- Lettura disponibilità pubblica.
- Creazione prenotazione.
- Controllo collaboratore e orario.
- Verifica sovrapposizioni.
- Inserimento atomico.
- Prevenzione delle prenotazioni concorrenti.

Valuta anche protezione da spam, rate limiting e abuso delle API.

Le prenotazioni pubbliche non devono consentire lettura o modifica dei dati privati.

5. Migrazioni e configurazione

Il documento deve distinguere:

- Configurazione iniziale.
- Aggiornamenti dello schema.
- Deployment di eventuali Edge Functions.
- Gestione delle autorizzazioni amministrative.

Non basare l'architettura definitiva su endpoint sperimentali senza dichiararne il rischio.

Valuta OAuth Management API e PAT temporanei scoped.

Non conservare credenziali amministrative nelle applicazioni operative.

Non richiedere connessioni PostgreSQL o password database ai client.

Indica una procedura automatizzabile da Windows, senza richiedere al cliente di scrivere SQL o gestire manualmente Docker.

Verifica inoltre quali operazioni di configurazione possono essere effettuate realmente attraverso le API di gestione e quali richiedono altri strumenti.

6. Principi commerciali non negoziabili

L'architettura deve rispettare questi vincoli:

- Un progetto Supabase per ogni barbiere.
- Il cliente possiede il progetto e i suoi dati.
- Nessun database centralizzato gestito dallo sviluppatore.
- Nessun backend centrale obbligatorio.
- Nessuna credenziale PostgreSQL nei client.
- Nessuna credenziale amministrativa permanente nelle applicazioni.
- Gestionale desktop e futura web app utilizzano lo stesso progetto Supabase.
- Configurazione iniziale il più possibile automatica.
- Manutenzione minima per lo sviluppatore.
- Massima sicurezza ragionevolmente ottenibile senza introdurre infrastrutture proprie.

7. Output richiesto

Aggiorna "doc/functional/analisi-architetturale.md" mantenendo tutte le informazioni dell'audit originale che restano valide.

Aggiungi una sezione dedicata alle decisioni architetturali definitive e una sezione con le questioni ancora aperte.

Per ogni decisione indica:

- Motivazione.
- Vantaggi.
- Svantaggi.
- Impatto sul codice esistente.
- Impatto sulla futura app di prenotazione.

Non modificare codice Python, migrazioni, configurazioni o test.

Non effettuare commit.

Non iniziare l'implementazione.

L'obiettivo è ottenere una specifica architetturale coerente e sufficientemente dettagliata da poter essere approvata prima dello sviluppo. 