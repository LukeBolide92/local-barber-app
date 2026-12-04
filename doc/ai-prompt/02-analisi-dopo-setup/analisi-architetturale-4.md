Devi aggiornare esclusivamente il documento:

"doc/functional/analisi-architetturale-revisione.md"

Non modificare codice, SQL del progetto, test o altri file. Non effettuare commit o push.

Concentrati esclusivamente su questi due problemi:

1. Policy RLS

- Correggi le policy dei collaboratori.
- Verifica che ogni collaboratore possa accedere esclusivamente ai propri appuntamenti e ai dati autorizzati.
- Definisci i permessi SELECT, INSERT, UPDATE e DELETE.
- Definisci i privilegi di titolare, collaboratore, anon e utente non autorizzato.
- Fornisci esempi SQL PostgreSQL realmente corretti.
- Verifica che le policy siano correlate alla riga corrente e non autorizzino accessi ad altri collaboratori.

2. Bootstrap del primo titolare

- Definisci come associare in sicurezza il primo utente Supabase Auth al ruolo owner.
- Impedisci che utenti casuali possano diventare titolari.
- Gestisci registrazioni contemporanee.
- Rendi il bootstrap utilizzabile una sola volta.
- Definisci il processo di invito, associazione e revoca dei collaboratori.
- Non distribuire service_role key o credenziali amministrative nel gestionale.

Per entrambe le aree descrivi il problema, la soluzione, gli esempi tecnici e i rischi residui.

Mantieni tutte le decisioni architetturali già approvate.

Non iniziare alcuna implementazione: devi aggiornare solamente il documento. 