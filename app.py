"""Streamlit front end:  streamlit run app.py"""
import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

import storage
from extract import DEFAULT_MODEL
from pipeline import process

SAMPLES = Path(__file__).parent / "sample_pdfs"
SEV_ICON = {"error": "🔴", "warning": "🟠", "info": "🔵"}

st.set_page_config(page_title="Logistics Brochure Extractor", page_icon="🏭", layout="wide")
st.title("🏭 Logistics Brochure → Investment Database")
st.caption("Upload agents' sales particulars (PDF). Key metrics are extracted with Claude into a typed schema, "
           "normalised and validated in Python, stored in SQLite and exportable to CSV.")

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Settings")
    env_key = os.getenv("ANTHROPIC_API_KEY", "")
    api_key = st.text_input("Anthropic API key", value=env_key, type="password",
                            help="Leave empty to use the offline rule-based extractor.")
    method_label = st.radio("Extraction method",
                            ["Claude (LLM, structured output)", "Rule-based (offline baseline)"],
                            index=0 if api_key else 1)
    method = "claude" if method_label.startswith("Claude") else "rules"
    model = st.text_input("Model", value=DEFAULT_MODEL, disabled=method != "claude")
    st.divider()
    if st.button("🗑️ Clear database"):
        storage.clear()
        st.success("Database cleared.")

tab_extract, tab_db, tab_cmp = st.tabs(["1 · Extract", "2 · Database & export", "3 · Compare & accuracy"])

# ---------------------------------------------------------------- extract tab
with tab_extract:
    uploads = st.file_uploader("Drop brochure PDFs here", type="pdf", accept_multiple_files=True)
    c1, c2 = st.columns([1, 4])
    use_samples = c1.button(f"Use {len(list(SAMPLES.glob('*.pdf')))} sample brochures")
    run = c2.button("▶ Extract", type="primary", disabled=not uploads)

    files: list[tuple[str, bytes]] = []
    if use_samples:
        files = [(p.name, p.read_bytes()) for p in sorted(SAMPLES.glob("*.pdf"))]
    elif run and uploads:
        files = [(u.name, u.getvalue()) for u in uploads]

    if files and method == "claude" and not api_key:
        st.error("Add an API key in the sidebar, or switch to the rule-based method.")
        files = []

    for name, data in files:
        with st.spinner(f"Processing {name} …"):
            try:
                rec, text = process(data, name, method, api_key=api_key or None, model=model)
            except Exception as e:
                st.error(f"{name}: {e}")
                continue

        badge = "✅ OK" if rec.status == "OK" else "⚠️ Needs review"
        with st.expander(f"{badge} — {rec.asset_name or name}  ·  completeness {rec.completeness_pct:.0f}%",
                         expanded=True):
            sym = {"GBP": "£", "EUR": "€"}
            money = lambda v, cur: f"{sym.get(cur, (cur or '') + ' ')}{v / 1e6:,.2f}m"
            cards = [
                ("Location", rec.city or "—", rec.postcode or "no postcode"),
                ("Total area", f"{rec.area_sqm:,.0f} sqm" if rec.area_sqm else "—",
                 f"{rec.area_sqft:,.0f} sq ft (reported in {rec.area_unit_reported})" if rec.area_sqft else ""),
                ("Vacancy", f"{rec.vacancy_rate_pct:.0f}%" if rec.vacancy_rate_pct is not None else "—", ""),
                ("Passing rent p.a.",
                 money(rec.passing_rent_annual, rec.rent_currency) if rec.passing_rent_annual else "—",
                 (f"€{rec.rent_eur_per_sqm:,.0f} / sqm / yr on let area" if rec.rent_eur_per_sqm else "")
                 + (f" · quoted per {rec.rent_period_reported}" if rec.rent_period_reported not in (None, "year") else "")),
                ("Asking price",
                 money(rec.asking_price, rec.price_currency) if rec.asking_price else
                 ("POA" if rec.price_basis == "price on application" else "—"),
                 (rec.price_basis or "") + (f" · €{rec.price_eur_per_sqm:,.0f} / sqm" if rec.price_eur_per_sqm else "")),
                ("Net initial yield",
                 f"{rec.stated_niy_pct:.2f}%" if rec.stated_niy_pct is not None else "—",
                 f"recalculated from rent and price: {rec.calculated_niy_pct:.2f}%"
                 if rec.calculated_niy_pct is not None else ""),
            ]
            for row in (cards[:3], cards[3:]):
                for col, (label, value, sub) in zip(st.columns(3), row):
                    col.metric(label, value)
                    if sub:
                        col.caption(sub)
            st.write(f"**Tenants:** {', '.join(rec.main_tenants) or '—'}   ·   **ESG:** {rec.esg_rating or '—'}")

            left, right = st.columns(2)
            with left:
                st.markdown("**Validation flags**")
                if not rec.flags:
                    st.write("No issues found.")
                for f in rec.flags:
                    st.write(f"{SEV_ICON[f.severity]} `{f.field}` — {f.message}")
            with right:
                st.markdown("**Evidence (verbatim quotes from the PDF)**")
                if rec.evidence:
                    st.dataframe(pd.DataFrame([e.model_dump() for e in rec.evidence]),
                                 hide_index=True, width="stretch")
            with st.popover("Show raw PDF text"):
                st.text(text)
    if files:
        st.success("Saved to SQLite. See the Database tab to review and export.")

# ---------------------------------------------------------------- database tab
with tab_db:
    df = storage.load()
    if df.empty:
        st.info("No records yet. Extract some brochures first.")
    else:
        k = st.columns(4)
        k[0].metric("Assets", df["file_sha256"].nunique())
        k[1].metric("Total area", f"{df.drop_duplicates('file_sha256')['area_sqm'].sum():,.0f} sqm")
        k[2].metric("Needs review", int((df["status"] != "OK").sum()))
        k[3].metric("Avg completeness", f"{df['completeness_pct'].mean():.0f}%")

        st.markdown("**Review & correct** – edit cells, tick *reviewed*, then save. Analyst edits overwrite the "
                    "extracted values (sq ft is recalculated from sqm).")
        show = ["id", "reviewed", "status", "method", "file_name", "asset_name", "city", "postcode", "country",
                "area_sqm", "area_sqft", "passing_rent_annual", "rent_currency", "rent_eur_per_sqm",
                "vacancy_rate_pct", "main_tenants", "esg_rating", "asking_price", "price_currency",
                "stated_niy_pct", "calculated_niy_pct", "price_eur_per_sqm", "completeness_pct", "flag_count"]
        view = df[show].copy()
        view["reviewed"] = view["reviewed"].astype(bool)
        edited = st.data_editor(
            view, hide_index=True, width="stretch",
            disabled=["id", "status", "method", "file_name", "area_sqft", "rent_eur_per_sqm", "price_currency",
                      "calculated_niy_pct", "price_eur_per_sqm",
                      "completeness_pct", "flag_count", "country", "rent_currency"],
            column_config={
                "area_sqm": st.column_config.NumberColumn(format="%.0f"),
                "area_sqft": st.column_config.NumberColumn(format="%.0f"),
                "passing_rent_annual": st.column_config.NumberColumn(format="%.0f"),
                "asking_price": st.column_config.NumberColumn(format="%.0f"),
                "stated_niy_pct": st.column_config.NumberColumn("NIY stated %", format="%.2f"),
                "calculated_niy_pct": st.column_config.NumberColumn("NIY calc. %", format="%.2f"),
                "vacancy_rate_pct": st.column_config.NumberColumn(min_value=0, max_value=100),
            },
        )
        b1, b2 = st.columns([1, 4])
        if b1.button("💾 Save review"):
            storage.save_review(edited)
            st.success("Saved.")
            st.rerun()
        b2.download_button("⬇️ Export CSV", df.drop(columns=["flags_json", "evidence_json"]).to_csv(index=False),
                           file_name="logistics_assets.csv", mime="text/csv")

        st.markdown("**Rent per sqm on let area (EUR)**")
        chart = df.dropna(subset=["rent_eur_per_sqm"]).drop_duplicates("file_sha256")
        if not chart.empty:
            st.bar_chart(chart.set_index("asset_name")["rent_eur_per_sqm"])

        st.markdown("**All open flags**")
        rows = [{"asset": r.asset_name, "method": r.method, **f}
                for r in df.itertuples() for f in json.loads(r.flags_json) if f["severity"] != "info"]
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

# ---------------------------------------------------------------- compare tab
with tab_cmp:
    st.markdown("**Claude vs rule-based, per brochure.** Run the same PDFs with both methods (switch in the sidebar) "
                "and differences are highlighted.")
    df = storage.load()
    if df.empty or df["method"].nunique() < 2:
        st.info("Extract the brochures with both methods to compare them here.")
    else:
        fields = ["asset_name", "city", "postcode", "area_sqm", "passing_rent_annual", "rent_currency",
                  "vacancy_rate_pct", "main_tenants", "esg_rating", "asking_price", "stated_niy_pct", "status"]
        long = df.drop_duplicates(["file_sha256", "method"]).melt(
            id_vars=["file_name", "method"], value_vars=fields, var_name="field")
        wide = long.pivot_table(index=["file_name", "field"], columns="method", values="value",
                                aggfunc="first").reset_index()
        methods = [c for c in wide.columns if c not in ("file_name", "field")]
        wide["differs"] = wide[methods].astype(str).nunique(axis=1) > 1
        only_diff = st.toggle("Show differences only", value=True)
        view = wide[wide["differs"]] if only_diff else wide
        st.dataframe(view.style.apply(lambda r: ["background-color: #fff3cd" if r["differs"] else ""] * len(r),
                                      axis=1), hide_index=True, width="stretch",
                     column_order=["file_name", "field", *methods])

    st.markdown("**Accuracy on the hand-labelled golden set** (`python evaluate.py`)")
    report = Path(__file__).parent / "docs" / "eval_report.md"
    if report.exists():
        st.markdown(report.read_text(encoding="utf-8"))
    else:
        st.caption("Run `python evaluate.py --out docs/eval_report.md` to generate the report.")
