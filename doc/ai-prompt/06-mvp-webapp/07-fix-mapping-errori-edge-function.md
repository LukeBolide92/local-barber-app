# Prompt — correzione mapping errori Edge Function

Nel file `supabase/functions/public-booking/index.ts`, correggi esclusivamente le stringhe in `RPC_VALIDATION_FRAGMENTS` affinché corrispondano esattamente ai messaggi sollevati dalle funzioni SQL.

Verifica e correggi questi tre casi:

- `Data e ora non valide` (attualmente indicato come `Date e ora non valide`)
- `Data precedente alla data corrente` (attualmente indicato come `Date precedente alla data corrente`)
- `Prenotazione che supera l'orario di chiusura o la mezzanotte` (attualmente il frammento non corrisponde al messaggio SQL completo)

Obiettivo: questi errori devono essere mappati a HTTP 400, non a HTTP 500.

## Vincoli

- Modifica soltanto `RPC_VALIDATION_FRAGMENTS` in `index.ts`.
- Non modificare SQL, migrazioni, altri endpoint, logica applicativa o README.
- Non introdurre refactoring o ulteriori hardening.

## Verifica

Controlla i messaggi effettivi nella migrazione SQL e verifica che tutti e tre i frammenti corrispondano. Esegui i test pertinenti disponibili.

Al termine, indica il file modificato, i test eseguiti e il commit creato.
