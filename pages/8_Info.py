import streamlit as st

from services.database_mode_service import get_mode
from utils.page_header import render_page_header


def _render_bullet_list(items):
    """Renderizza una lista puntata semplice, adatta a un barbiere."""
    st.markdown("\n".join(f"- {item}" for item in items))

st.subheader("Benvenuto in Private Barber Manager ✂️ 🔒")

mode = get_mode()

st.write(
    "Questa pagina spiega il progetto, la filosofia, le scelte di architettura "
    "e le modalità con cui il gestionale può gestire i tuoi dati."
)

# if mode is None:
#     st.info(
#         "La configurazione iniziale non è ancora stata completata: "
#         "la modalità del database verrà scelta nelle impostazioni."
#     )
# elif mode == "local":
#     st.info("Modalità attualmente configurata: **database locale**.")
# else:
#     st.info("Modalità attualmente configurata: **database Supabase (remoto)**.")

# st.markdown("---")

# Panoramica delle sezioni
overview = [
    ("🧑‍💼", "Il progetto", "Perché nasce e qual è la filosofia del progetto."),
    ("🗄️", "Database locale e Supabase", "Le differenze tra le due modalità e i loro vantaggi e limiti."),
    ("💼", "Piani Free e Pro", "Il piano gratuito, le limitazioni e il passaggio al piano Pro."),
    ("🗓️", "Prenotazioni online (futuro)", "Le possibilità future per i clienti del barbiere."),
    ("🛤️", "La tua scelta", "Conclusione: la libertà di scelta dell'utente."),
]
overview_cols = st.columns(len(overview))
for overview_col, (icon, title, description) in zip(overview_cols, overview):
    with overview_col:
        st.markdown(f"### {icon} {title}")
        st.caption(description)

st.markdown("---")

# Sezione 1: Il progetto
st.header("🧑‍💼 Il progetto")

st.markdown(
    "Local Barber App nasce per offrire ai barbieri uno strumento semplice per "
    "gestire la propria attività, senza imporre necessariamente l'utilizzo di "
    "infrastrutture cloud."
)
st.markdown(
    "La filosofia del progetto è lasciare all'utente la libertà di scegliere "
    "dove conservare i propri dati."
)
st.markdown(
    "Il gestionale deve essere uno strumento al servizio dell'attività, non un "
    "sistema che obbliga il barbiere a dipendere da un particolare fornitore o abbonamento."
)
st.markdown(
    "Per questo motivo viene data grande importanza alla proprietà e al controllo dei propri dati: "
    "i dati appartengono a te, non al gestionale e non a un fornitore esterno."
)

# Sezione 2: Confronto tra modalità locale e Supabase
st.header("🗄️ Confronto tra modalità locale e Supabase")

st.markdown("**Database locale**")
_render_bullet_list([
    "I dati vengono conservati in un database sul computer utilizzato dal barbiere.",
    "Non è necessario avere un account Supabase.",
    "Non è necessario sottoscrivere un abbonamento cloud.",
    "I dati rimangono sotto il controllo dell'utente.",
    "Il gestionale può essere utilizzato anche senza una connessione Internet, nei limiti delle funzionalità che non richiedono servizi online.",
])

st.markdown("**Aspetti importanti del database locale**")
_render_bullet_list([
    "I dati locali non vengono automaticamente sincronizzati tra più computer.",
    "È responsabilità dell'utente effettuare backup periodici.",
    "Se il computer si rompe o viene perso, senza un backup i dati potrebbero andare persi.",
])

st.markdown("**Database Supabase (remoto)**")
st.markdown(
    "Supabase permette di utilizzare un database PostgreSQL ospitato su infrastruttura cloud."
)
_render_bullet_list([
    "I dati non sono legati esclusivamente al computer utilizzato.",
    "È possibile accedere al database da più dispositivi, se l'applicazione e gli accessi sono configurati per farlo.",
    "Il database è gestito attraverso un servizio dedicato.",
    "È possibile beneficiare delle funzionalità offerte dall'infrastruttura Supabase.",
])
st.markdown(
    "L'utente crea e gestisce il proprio progetto Supabase e mantiene il controllo del relativo account."
)

st.markdown("**Limiti della modalità Supabase**")
_render_bullet_list([
    "Per utilizzare la modalità Supabase è necessario avere una connessione Internet.",
    "Il database è ospitato dal servizio Supabase; resta sotto il controllo del progetto che l'utente crea e gestisce.",
    "Per collegare il gestionale alla modalità Supabase è necessario configurare le credenziali del progetto (vedi la pagina Impostazioni).",
])

# Sezione 3: Piani Free e Pro
st.header("💼 Piani Free e Pro")

st.markdown(
    "È possibile iniziare utilizzando il piano Supabase Free, senza dover sostenere "
    "immediatamente un costo per il servizio."
)
st.markdown("**Il piano Free è utile per:**")
_render_bullet_list([
    "Iniziare a utilizzare il database remoto.",
    "Provare il gestionale.",
    "Avviare la propria attività con un'infrastruttura cloud.",
    "Comprendere se la soluzione risponde alle proprie esigenze.",
])
st.markdown(
    "Il piano gratuito presenta limitazioni rispetto al piano Pro: risorse disponibili, "
    "quote di utilizzo, funzionalità operative e caratteristiche di gestione."
)
st.markdown(
    "Il piano gratuito non è un sostituto del piano Pro. Con la crescita dell'attività potrebbe diventare opportuno passare al piano Pro."
)
st.markdown(
    "Il passaggio da Free a Pro può essere effettuato anche successivamente, direttamente dal tuo account Supabase. "
    "Non è necessario cambiare gestionale o ricreare l'applicazione per effettuare l'upgrade del piano."
)
st.markdown("**Precauzioni:**")
_render_bullet_list([
    "Il gestionale non conosce né controlla prezzi o quote di Supabase.",
    "Il gestionale non promette funzionalità che non sono ancora verificate.",
    "L'eventuale abbonamento Supabase è indipendente dal gestionale Local Barber App.",
    "Per conoscere condizioni e limiti aggiornati, consulta il sito ufficiale Supabase.",
])

# Sezione 4: Il futuro: prenotazioni online per i clienti
st.header("🗓️ Il futuro: prenotazioni online per i clienti")

st.markdown(
    "La modalità Supabase rappresenta anche la base per le future evoluzioni di Local Barber App."
)
st.markdown(
    "È prevista una futura applicazione dedicata ai clienti del barbiere, attraverso la quale i clienti potranno:"
)
_render_bullet_list([
    "Visualizzare i servizi offerti dal barbiere.",
    "Consultare le disponibilità.",
    "Prenotare autonomamente un appuntamento.",
    "Gestire le proprie prenotazioni.",
])
st.markdown(
    "L'obiettivo è offrire ai clienti un'esperienza di prenotazione moderna e semplice, "
    "riducendo la necessità di gestire manualmente ogni richiesta."
)
st.markdown("**Perché scegliere Supabase?**")
st.markdown(
    "La modalità remota permette di costruire la base tecnologica necessaria per collegare "
    "il gestionale a questa futura applicazione."
)
st.markdown(
    "Gli appuntamenti e le disponibilità potranno essere gestiti attraverso un database condiviso "
    "tra il gestionale e il sistema di prenotazione, evitando di dover sincronizzare manualmente i dati."
)
st.markdown("**Attenzione:** questa funzionalità è prevista per il futuro e non è ancora disponibile.")
st.markdown("Non è una funzionalità già inclusa nel gestionale.")
st.markdown(
    "La modalità locale continuerà a essere una soluzione autonoma per chi preferisce conservare i "
    "propri dati esclusivamente sul proprio computer, ma non offrirà le stesse possibilità di integrazione "
    "con un sistema di prenotazione online."
)

# Sezione 5: La libertà di scelta
st.header("🛤️ La libertà di scelta")

st.markdown(
    "Local Barber App non impone un'unica modalità di utilizzo. Ogni barbiere può scegliere "
    "la soluzione più adatta alle proprie esigenze, iniziare in locale oppure utilizzare Supabase "
    "e, se necessario, modificare nel tempo la propria infrastruttura."
)
st.markdown(
    "Chi sceglie Supabase può iniziare gratuitamente, crescere nel tempo e prepararsi alle "
    "future funzionalità di prenotazione online."
)
st.markdown("La scelta dell'infrastruttura deve rimanere sempre nelle mani del barbiere.")
