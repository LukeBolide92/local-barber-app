import streamlit as st
from db.database import init_db
from services.database_mode_service import get_mode

st.set_page_config(
    page_title="Private Barber Manager",
    page_icon="✂️",
    layout="wide",
)

mode = get_mode()

if mode is None:
    pg = st.navigation([
        st.Page("app_pages/8_Info.py", title="Info", default=True),
        st.Page("app_pages/7_Impostazioni.py", title="Impostazioni"),
    ])
else:
    pg = st.navigation([
        st.Page("app_pages/1_Dashboard.py", title="Dashboard", default=True),
        st.Page("app_pages/2_Appuntamenti.py", title="Appuntamenti"),
        st.Page("app_pages/3_Clienti.py", title="Clienti"),
        st.Page("app_pages/4_Servizi.py", title="Servizi"),
        st.Page("app_pages/5_Collaboratori.py", title="Collaboratori"),
        st.Page("app_pages/6_Incassi.py", title="Incassi"),
        st.Page("app_pages/7_Impostazioni.py", title="Impostazioni"),
        st.Page("app_pages/8_Info.py", title="Info"),
    ])

if mode != "remote":
    init_db()

pg.run()
