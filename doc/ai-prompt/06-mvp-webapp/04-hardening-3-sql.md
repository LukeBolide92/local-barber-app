Correggi esclusivamente "tests/test_api_public_functions_postgres.py".

Nell'ultimo commit hai introdotto "FUTURE_DATE" e "FUTURE_WEEKEND_DATE", ma i test continuano a utilizzare date hardcoded ("2026-12-11" e "2026-12-12").

Richieste:

1. Sostituisci tutte le date hardcoded con le costanti dinamiche appropriate.
2. Usa "FUTURE_DATE" anche per l'appuntamento iniziale inserito nel fixture.
3. Mantieni invariati gli scenari e le asserzioni dei test.
4. Verifica che il test del giorno non lavorativo utilizzi effettivamente il sabato.
5. Esegui i test PostgreSQL interessati, se disponibile il database.

Non modificare SQL, migrazioni o altri componenti. Non effettuare commit o push. 