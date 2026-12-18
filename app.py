"""GPS Passport: one view of a player's running, whichever club or GPS system recorded it.

Run with:  streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="GPS Passport", page_icon="⚽", layout="wide")
nav = st.navigation([
    st.Page("upload.py", title="Upload", icon=":material/upload_file:", default=True),
    st.Page("views/1_Players.py", title="Players", icon=":material/person:"),
    st.Page("views/2_Squad.py", title="Squad", icon=":material/groups:"),
])
nav.run()
