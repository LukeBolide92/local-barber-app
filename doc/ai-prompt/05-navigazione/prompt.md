Correzione navigazione iniziale Streamlit – menu visibile per un secondo

Obiettivo

Correggere il comportamento per cui, all'avvio dell'applicazione, quando non è ancora stata configurata la modalità di database (locale o remoto), vengono mostrate temporaneamente tutte le sezioni del gestionale.

Attualmente:

- All'avvio compaiono per circa un secondo tutte le sezioni del menu laterale.
- Successivamente le sezioni vengono nascoste.
- Quando la modalità non è configurata, l'utente dovrebbe vedere esclusivamente la pagina Informazioni/Impostazioni.

Il comportamento desiderato è che le altre sezioni non siano mai visibili, nemmeno per un istante.

Analisi richiesta

1. Analizza attentamente "app.py" e il funzionamento di "get_mode()".
2. Verifica come viene costruita la navigazione tramite "st.navigation()" e "st.Page()".
3. Controlla se la presenza della cartella "pages/" entra in conflitto con il sistema di navigazione dinamica di Streamlit.
4. Verifica se il problema dipende da un primo rendering con una configurazione predefinita, seguito da un rerun che applica la configurazione effettiva.
5. Individua eventuali altri punti del codice che inizializzano o modificano la modalità di database durante l'avvio.

Possibile soluzione da valutare

Valuta la migrazione dalla cartella "pages/" a una cartella con nome diverso, ad esempio "app_pages/", per evitare interferenze con il sistema di navigazione automatica legacy di Streamlit.

Se questa soluzione è appropriata:

- Rinomina la cartella "pages/" in "app_pages/".
- Aggiorna tutti i riferimenti ai percorsi delle pagine in "app.py" e nel resto del progetto.
- Verifica che tutte le pagine continuino a essere raggiungibili tramite "st.navigation()".
- Mantieni invariati i nomi, i titoli, le icone e l'ordine delle sezioni.
- Controlla che non rimangano riferimenti obsoleti alla vecchia cartella.

Non applicare questa soluzione automaticamente senza aver prima verificato che sia effettivamente la causa del problema.

Requisiti funzionali

Caso 1 – Modalità non configurata

- Mostrare esclusivamente la pagina Informazioni/Impostazioni.
- Non mostrare alcuna altra sezione nel menu laterale.
- Nessuna comparsa temporanea delle altre sezioni durante il caricamento.

Caso 2 – Modalità locale configurata

- Mostrare tutte le sezioni previste.
- Garantire il normale funzionamento del database locale.

Caso 3 – Modalità remota configurata

- Mostrare tutte le sezioni previste.
- Garantire il normale funzionamento del database Supabase.

Caso 4 – Cambio modalità

- Verificare che il comportamento sia corretto anche dopo aver configurato o modificato la modalità.
- Evitare stati intermedi nei quali il menu mostra sezioni non coerenti con la configurazione effettiva.

Vincoli

- Non introdurre "sleep", timer o ritardi artificiali.
- Non utilizzare CSS o JavaScript per nascondere temporaneamente il menu.
- Non modificare la logica di accesso ai database se non strettamente necessario.
- Non modificare funzionalità, layout o contenuti delle singole pagine.
- Non introdurre nuove dipendenze.
- Preservare la compatibilità con il futuro packaging desktop Windows e macOS.

Test e verifica

Esegui i test disponibili e, se necessario, aggiornali.

Aggiungi verifiche specifiche per:

- Modalità non configurata.
- Modalità locale.
- Modalità remota.
- Costruzione della navigazione corretta in ciascun caso.

Verifica inoltre che l'applicazione si avvii senza errori e che non siano stati introdotti riferimenti a percorsi inesistenti.

Consegna

Prima di modificare il codice, comunica brevemente la causa individuata.

Al termine, restituisci:

1. Causa effettiva del problema.
2. File modificati.
3. Modifiche architetturali eventualmente effettuate.
4. Test eseguiti e relativi risultati.
5. Eventuali verifiche che richiedono un test manuale su Windows o macOS.

Importante: intervento circoscritto. Non effettuare refactoring generali e non modificare altre funzionalità del gestionale