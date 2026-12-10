Correggi esclusivamente i test PostgreSQL introdotti o modificati nell'ultimo commit ("35fc4ec").

Problema: alcuni test utilizzano date fisse ("2026-01-05"), ormai passate. La nuova validazione PostgreSQL rifiuta correttamente queste prenotazioni, causando il fallimento dei test.

Richieste:

1. Sostituisci le date fisse con date future calcolate dinamicamente, mantenendo invariati gli scenari e le verifiche.
2. Verifica che i test di persistenza e i quattro scenari di concorrenza continuino a testare realmente il comportamento previsto.
3. Esegui i test interessati, se è disponibile un PostgreSQL di test; altrimenti dichiara chiaramente cosa non è stato possibile eseguire.

Vincoli:

- Non modificare le funzioni SQL o le migrazioni.
- Non modificare altri test o componenti.
- Non fare refactoring.
- Non effettuare commit o push.

Al termine, mostrami file modificati, risultato dei test e eventuali problemi residui