"""Streamlit entry point:  streamlit run app.py

Two pages with fixed URLs, registered explicitly with st.navigation (more reliable on Streamlit Cloud than the
automatic pages/ folder):
  /       demo version: one brochure -> audit worksheet -> approve -> database
  /full   full version: all tabs (batch extract, database review, data quality, CSV import)
"""
import streamlit as st

st.set_page_config(page_title="Logistics Brochure Extractor", page_icon="🏭", layout="wide",
                   initial_sidebar_state="collapsed")

pages = [st.Page("app_pages/demo.py", title="Demo", default=True),
         st.Page("app_pages/full.py", title="Full version", url_path="full")]
st.navigation(pages, position="hidden").run()
