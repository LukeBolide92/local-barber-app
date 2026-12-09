import streamlit as st

st.markdown(
    """
# Benvenuto in Private Barber Manager ✂️ 🔒

Questa pagina spiega il progetto di gestionale privato che ho pensato per il tuo barber shop.

La differenza rispetto ad altri gestionali è che con questo software non avremo **NESSUN ACCESSO** ai tuoi dati, che rimarranno sempre gestiti da te.

---

## 🧑‍💼 Il progetto

Private Barber Manager nasce per offrire ai barbieri uno strumento semplice per gestire la propria attività, senza rinunciare alla privacy dei dati di clienti, appuntamenti, servizi e cash flow.

La filosofia del progetto è lasciare a te come utente la libertà di scegliere come conservare i tuoi dati, tra **modalità locale** e **modalità remota**, in modo che i tuoi dati non siano visibili a un fornitore esterno.

Scegliendo la modalità remota, il gestionale supporta l'integrazione con il servizio database innovativo [Supabase](https://supabase.com), che permette di configurare con semplicità il tuo gestionale e in futuro di agganciarci un'applicazione per le prenotazioni.

## 🗄️ Confronto tra modalità locale e Supabase

**Database locale**

- I dati vengono conservati in un database sul computer utilizzato dal barbiere.
- Non è necessario avere un account Supabase.
- Non è necessario sottoscrivere un abbonamento cloud.
- I dati rimangono sotto il controllo dell'utente.
- Il gestionale può essere utilizzato anche senza una connessione Internet, nei limiti delle funzionalità che non richiedono servizi online.

**Aspetti importanti del database locale**

- I dati locali non vengono automaticamente sincronizzati tra più computer.
- È responsabilità dell'utente effettuare backup periodici.
- Se il computer si rompe o viene perso, senza un backup i dati potrebbero andare persi.

**Database Supabase (remoto)**

Supabase permette di utilizzare un database PostgreSQL ospitato su infrastruttura cloud.

- I dati non sono legati esclusivamente al computer utilizzato.
- È possibile accedere al database da più dispositivi, se l'applicazione e gli accessi sono configurati per farlo.
- Il database è gestito attraverso un servizio dedicato.
- È possibile beneficiare delle funzionalità offerte dall'infrastruttura Supabase.

L'utente crea e gestisce il proprio progetto Supabase e mantiene il controllo del relativo account. Per la configurazione vedi la sezione dedicata nella pagina di Impostazioni.

## ⚠️ Piani Free e Pro di Supabase

È possibile iniziare utilizzando il piano Supabase Free, senza dover sostenere immediatamente un costo per il servizio.

**Il piano Free è utile per:**

- Iniziare a utilizzare il database remoto.
- Provare il gestionale.
- Avviare la propria attività con un'infrastruttura cloud.
- Comprendere se la soluzione risponde alle proprie esigenze.

Il piano gratuito presenta limitazioni rispetto al piano Pro: risorse disponibili, quote di utilizzo, funzionalità operative e caratteristiche di gestione.

Il piano gratuito non è un sostituto del piano Pro. Con la crescita dell'attività potrebbe diventare opportuno passare al piano Pro.

Il passaggio da Free a Pro può essere effettuato anche successivamente, direttamente dal tuo account Supabase. Non è necessario cambiare gestionale o ricreare l'applicazione per effettuare l'upgrade del piano.

**Precauzioni:**

- Il gestionale non conosce né controlla prezzi o quote di Supabase.
- Il gestionale non promette funzionalità che non sono ancora verificate.
- L'eventuale abbonamento Supabase è indipendente dal gestionale Local Barber App.
- Per conoscere condizioni e limiti aggiornati, consulta il sito ufficiale Supabase.

## 🗓️ [In futuro] Prenotazioni online per i clienti

La modalità Supabase rappresenta anche la base per le future evoluzioni di Private Barber Manager.

È prevista una futura applicazione dedicata ai clienti del barbiere, attraverso la quale i clienti potranno:

- Visualizzare i servizi offerti dal barbiere.
- Consultare le disponibilità.
- Prenotare autonomamente un appuntamento.
- Gestire le proprie prenotazioni.

**Perché scegliere Supabase?**

La modalità remota permette di costruire la base tecnologica necessaria per collegare il gestionale a questa futura applicazione.

Gli appuntamenti e le disponibilità potranno essere gestiti attraverso un database condiviso tra il gestionale e il sistema di prenotazione, evitando di dover sincronizzare manualmente i dati.

La modalità locale è una soluzione autonoma per chi preferisce conservare i propri dati esclusivamente sul proprio computer, ma non offre al momento le stesse possibilità di integrazione con un sistema di prenotazione online.

## ✉️ Contattami

Private Barber Manager è l'inizio di un progetto per l'autonomia dei dati sul tuo gestionale, che vuole evolvere in base ai tuoi feedback su semplicità di utilizzo, funzionamento ed esigenze personali.

Puoi contattarmi alla mail luca.buccheri.92@gmail.com, sarò felice di sentirti!
"""
)
