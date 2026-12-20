"""Where should I move? Compare state laws and Census cost-of-living data.

Run locally:  streamlit run app.py
"""
import streamlit as st

st.set_page_config(page_title="Where should I move?", layout="wide")

pages = st.navigation([
    st.Page("views/laws.py", title="State laws at a glance", default=True),
    st.Page("views/explorer.py", title="Cost of living and laws"),
])
pages.run()
