AUDIT ARCHITETTURALE — EVOLUZIONE SUPABASE MULTI-CLIENT

Contesto

Stiamo sviluppando Local Barber App, un gestionale Python / Streamlit per barbieri.

Repository: https://github.com/LukeBolide92/local-barber-app

Il progetto attualmente supporta:

- Database locale SQLite.
- Database remoto Supabase.
- Configurazione del progetto Supabase da parte del cliente.
- Gestione delle credenziali tramite Windows Credential Manager.
- Servizi applicativi separati dall'interfaccia.
- Accesso remoto tramite componenti personalizzati.

Il progetto deve evolvere per supportare anche una futura applicazione web di prenotazione.

Obiettivo commerciale

Ogni barbiere deve possedere il proprio progetto Supabase.

Lo sviluppatore NON deve:

- Ospitare database dei clienti.
- Conservare credenziali amministrative dei clienti.
- Avere accesso ordinario ai dati.
- Gestire manualmente i database.
- Mantenere un backend centrale.
- Configurare manualmente ogni installazione.

Il cliente deve poter collegare il proprio progetto Supabase con una procedura semplice e automatizzata.

Supabase deve gestire l'infrastruttura.

Architettura desiderata

Un unico progetto Supabase deve essere condiviso da:

1. Gestionale desktop Python / Streamlit.
2. Futura applicazione web di prenotazione.
3. Eventuali future applicazioni client.

Le applicazioni non devono avere credenziali PostgreSQL.

L'accesso deve avvenire attraverso le API Supabase.

Tecnologie da valutare:

- Supabase Data API.
- Supabase Python SDK.
- Supabase JavaScript SDK.
- Supabase Auth.
- Publishable API key.
- JWT e refresh token.
- PostgreSQL Row Level Security.
- PostgreSQL RPC.
- Supabase Edge Functions.
- Supabase Management API.
- OAuth Management API per configurazione e migrazioni.

Le credenziali privilegiate non devono mai essere distribuite alle applicazioni client.

FASE 1 — Analisi completa del codice attuale

Esamina l'intero repository.

In particolare identifica:

- Tutti i componenti relativi a SQLite.
- Database dispatcher.
- SupabaseQueryService.
- RemoteSession.
- Supabase setup service.
- Supabase credential service.
- Tutti i modelli SQLAlchemy.
- Tutti i servizi applicativi.
- Migrazioni Alembic e SQL.
- Test relativi al database remoto.
- Configurazione delle credenziali.
- Gestione delle transazioni.
- Query, join, aggregazioni e operazioni CRUD.

Ricostruisci il percorso completo di una richiesta dati, dalla pagina Streamlit fino a SQLite o Supabase.

Non limitarti ai nomi dei file: verifica le implementazioni effettive.

FASE 2 — Compatibilità con Supabase Data API

Verifica se l'attuale logica applicativa può essere mantenuta utilizzando Supabase Python SDK e Data API.

Per ogni servizio esamina:

- SELECT.
- INSERT.
- UPDATE.
- DELETE.
- JOIN.
- ORDER BY.
- GROUP BY.
- COUNT e SUM.
- Paginazione.
- Relazioni tra tabelle.
- Transazioni.
- Gestione degli errori.

Classifica ogni operazione:

A. Supportata direttamente dalla Data API.

B. Realizzabile tramite query REST equivalenti.

C. Da implementare tramite funzione RPC PostgreSQL.

D. Da riprogettare perché non compatibile.

Obiettivo: riutilizzare il più possibile i servizi applicativi esistenti senza introdurre complessità inutile.

Non presumere che SQLAlchemy possa funzionare direttamente sulla Data API.

FASE 3 — Sicurezza e autenticazione

Progetta un sistema condiviso per entrambe le applicazioni.

Gestionale:

- Autenticazione del titolare.
- Eventuali collaboratori.
- Supabase Auth.
- JWT e refresh token.
- Autorizzazioni tramite RLS.

App prenotazioni:

- Accesso pubblico controllato.
- Lettura limitata dei servizi e delle disponibilità.
- Creazione prenotazioni tramite funzioni dedicate.
- Nessun accesso alle informazioni private.
- Protezione da spam e prenotazioni concorrenti.

Definisci le policy RLS necessarie.

Verifica che nessuna publishable key venga considerata una credenziale segreta e che nessuna secret/service role key sia inclusa nei client.

FASE 4 — Setup automatico del progetto

Analizza l'attuale configurazione Supabase e proponi una procedura automatica.

Il cliente deve:

1. Collegare il proprio progetto.
2. Autorizzare temporaneamente le operazioni amministrative.
3. Avviare la configurazione.
4. Attendere la verifica automatica.
5. Concludere senza dover conoscere SQL o PostgreSQL.

Valuta:

- OAuth Management API.
- PAT scoped e temporanei come alternativa.
- Creazione delle tabelle.
- Indici.
- Estensioni.
- Policy RLS.
- Funzioni RPC.
- Edge Functions.
- Configurazione Auth.
- Publishable key.
- Gestione dei segreti lato Supabase.

Non utilizzare credenziali amministrative per le normali operazioni applicative.

FASE 5 — Aggiornamenti futuri

Progetta un sistema di migrazioni versionate.

Deve consentire al gestionale di verificare la versione dello schema Supabase e applicare aggiornamenti senza chiedere al cliente di eseguire SQL manualmente.

Non dare per scontato che l'attuale endpoint Management API per eseguire query SQL sia una soluzione stabile: verifica il suo stato e le alternative ufficialmente supportate.

FASE 6 — Sicurezza del codice esistente

Verifica in particolare:

- Utilizzo di verify=False.
- Eventuale utilizzo del PAT per le query quotidiane.
- Permanenza delle credenziali nel Credential Manager.
- Esposizione di credenziali nei log.
- Gestione degli errori HTTP.
- Permessi e policy mancanti.
- Sicurezza delle funzioni pubbliche.
- Possibili accessi non autorizzati.
- Gestione dei refresh token.

FASE 7 — Piano di evoluzione

Produci una relazione contenente:

1. Architettura attuale ricostruita.
2. Problemi concreti individuati.
3. Componenti da mantenere.
4. Componenti da modificare.
5. Componenti da eliminare.
6. Nuovi componenti necessari.
7. Architettura finale proposta.
8. Diagramma dei flussi.
9. Piano di migrazione incrementale.
10. Test necessari per ogni fase.
11. Rischi e difficoltà tecniche.
12. Stima qualitativa della complessità.

Per ogni problema indica il file e il punto del codice che lo dimostra.

VINCOLI IMPORTANTI

- NON modificare alcun file.
- NON creare nuovi file.
- NON eseguire migrazioni.
- NON eliminare componenti.
- NON effettuare commit.
- NON iniziare una riscrittura.
- NON introdurre infrastrutture cloud gestite dallo sviluppatore.
- NON proporre soluzioni che richiedano manutenzione manuale continua da parte dello sviluppatore.

Questa è esclusivamente una fase di analisi.

Voglio prima approvare l'architettura e il piano di lavoro.

La priorità assoluta è trovare il miglior equilibrio possibile tra sicurezza, semplicità di configurazione per il cliente e minima manutenzione per lo sviluppatore. 