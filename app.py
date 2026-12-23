"""Streamlit entry point:  streamlit run app.py

Two pages with fixed URLs, registered explicitly with st.navigation (more reliable on Streamlit Cloud than the
automatic pages/ folder):
  /       demo version: one brochure -> audit worksheet -> approve -> database
  /full   full version: all tabs (batch extract, database review, data quality, CSV import)
"""
import streamlit as st

st.set_page_config(page_title="Logistics Brochure Extractor", page_icon="🏭", layout="wide",
                   initial_sidebar_state="collapsed")

# Counts visits for the developer's portfolio: no cookies, no names, no stored addresses. It only takes visits
# from the live site, so nothing is counted while developing.
st.container(key="visits").html(
    '<style>[data-testid="stLayoutWrapper"]:has(> .st-key-visits) {position: absolute;}</style>'  # takes no room
    '<script defer src="https://portfolio-cms-eosin-sigma.vercel.app/api/visits/script.js"></script>',
    unsafe_allow_javascript=True)

pages = [st.Page("app_pages/demo.py", title="Demo", default=True),
         st.Page("app_pages/full.py", title="Full version", url_path="full")]
st.navigation(pages, position="hidden").run()
