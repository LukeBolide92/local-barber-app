import streamlit as st
from db.database import init_db
from services.database_mode_service import get_mode

st.set_page_config(
    page_title="Private Barber Manager",
    page_icon="✂️",
    layout="wide",
)

mode = get_mode()

if mode != "remote":
    init_db()

if mode is None:
    pg = st.navigation([
        st.Page("pages/7_Impostazioni.py", title="Impostazioni", default=True),
        st.Page("pages/8_Info.py", title="Info"),
    ])
elif mode == "remote":
    pg = st.navigation([
        st.Page("pages/1_Dashboard.py", title="Dashboard", default=True),
        st.Page("pages/2_Appuntamenti.py", title="Appuntamenti"),
        st.Page("pages/3_Clienti.py", title="Clienti"),
        st.Page("pages/4_Servizi.py", title="Servizi"),
        st.Page("pages/5_Collaboratori.py", title="Collaboratori"),
        st.Page("pages/6_Incassi.py", title="Incassi"),
        st.Page("pages/7_Impostazioni.py", title="Impostazioni"),
        st.Page("pages/8_Info.py", title="Info"),
    ])
else:
    pg = st.navigation([
        st.Page("pages/1_Dashboard.py", title="Dashboard", default=True),
        st.Page("pages/2_Appuntamenti.py", title="Appuntamenti"),
        st.Page("pages/3_Clienti.py", title="Clienti"),
        st.Page("pages/4_Servizi.py", title="Servizi"),
        st.Page("pages/5_Collaboratori.py", title="Collaboratori"),
        st.Page("pages/6_Incassi.py", title="Incassi"),
        st.Page("pages/7_Impostazioni.py", title="Impostazioni"),
        st.Page("pages/8_Info.py", title="Info"),
    ])

pg.run()
