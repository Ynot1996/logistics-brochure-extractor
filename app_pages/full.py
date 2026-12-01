"""Full version of the app (all tabs: extract, database review, data quality). The demo landing page is app.py.

Works as a public demo (e.g. Streamlit Community Cloud):
  * the offline rule-based extractor needs no API key, so the demo always runs;
  * an ANTHROPIC_API_KEY set as a server secret is used server-side and never sent to the browser;
  * on a hosted deployment every visitor gets their own SQLite database, so viewers never see or clear
    each other's data. Run locally, the database is the persistent `assets.db`.
"""
import html
import json
import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

import importlib

import schema, extract, verify, validate, storage, pipeline, evaluate, robustness, real_brochures  # noqa: E401

# Streamlit re-runs this script on every interaction but keeps imported modules in memory. After a redeploy
# (git pull on Streamlit Cloud) that can leave an old schema.py loaded next to a new app.py, so reload the
# project's own modules, in dependency order, on each run. Costs a few milliseconds.
for _m in (schema, extract, verify, validate, storage, pipeline, evaluate, robustness, real_brochures):
    importlib.reload(_m)
DEFAULT_MODEL = extract.DEFAULT_MODEL
process = pipeline.process

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "sample_pdfs"
SEV_ICON = {"error": "🔴", "warning": "🟠", "info": "🔵"}
CHECK_ICON = {"verified": "✅", "derived": "🧮", "mismatch": "❌", "missing": "▫️", "manual": "👁️"}
CLAUDE_RUNS_PER_SESSION = 15  # protects the server-side API key on a public URL



# ---------------------------------------------------------------- config helpers
def secret(name: str) -> str:
    """Streamlit secret or environment variable, '' if neither is set."""
    try:
        val = st.secrets.get(name)
    except Exception:  # no secrets.toml
        val = None
    return str(val or os.getenv(name, "")).strip()


def hosted() -> bool:
    """True on Streamlit Community Cloud (repo is mounted under /mount/src) or when forced via PUBLIC_DEMO."""
    return secret("PUBLIC_DEMO").lower() in ("1", "true", "yes") or ROOT.resolve().parts[1:3] == ("mount", "src")


if "db_path" not in st.session_state:
    st.session_state.db_path = (Path(tempfile.mkdtemp(prefix="brochures_")) / "assets.db") if hosted() \
        else storage.DB_PATH
st.session_state.setdefault("claude_runs", 0)
DB: Path = st.session_state.db_path
st.session_state.setdefault("results", [])
st.session_state.setdefault("claude_runs", 0)
SERVER_KEY = secret("ANTHROPIC_API_KEY")

# ---------------------------------------------------------------- styling
st.markdown("""
<style>
:root { --navy:#0f2a44; --accent:#1f6feb; --ink:#1c2733; --muted:#5b6b7b; --line:#e3e8ef; --card:#ffffff; }
[data-testid="stAppDeployButton"], footer { display:none !important; }
.block-container { max-width: 1180px; padding-top: 4.2rem; padding-bottom: 4rem; }

.hero { background: linear-gradient(135deg, #0f2a44 0%, #1d4f7c 100%); color:#fff; border-radius:16px;
        padding: 1.6rem 1.8rem; margin-bottom: 1.2rem; }
.hero h1 { color:#fff; font-size:1.9rem; line-height:1.2; margin:0 0 .4rem 0; padding:0; font-weight:700; }
.hero p { color:#d6e2f0; margin:0; font-size:1rem; line-height:1.5; }
.pipeline { display:flex; flex-wrap:wrap; gap:.4rem; margin-top:1rem; }
.pipeline span { background:rgba(255,255,255,.12); border:1px solid rgba(255,255,255,.22); border-radius:999px;
                 padding:.2rem .7rem; font-size:.8rem; color:#fff; white-space:nowrap; }

.cards { display:grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap:.75rem; margin:.4rem 0 1rem; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:.85rem 1rem;
        box-shadow: 0 1px 2px rgba(15,42,68,.05); min-width:0; }
.card .lbl { color:var(--muted); font-size:.75rem; text-transform:uppercase; letter-spacing:.04em; }
.card .val { color:var(--ink); font-size:1.35rem; font-weight:700; margin:.15rem 0; overflow-wrap:anywhere; }
.card .sub { color:var(--muted); font-size:.8rem; line-height:1.35; overflow-wrap:anywhere; }

.badge { display:inline-block; border-radius:999px; padding:.15rem .65rem; font-size:.8rem; font-weight:600; }
.badge.ok { background:#e6f4ea; color:#1e6b34; } .badge.rev { background:#fff4e0; color:#8a5300; }
.badge.src { background:#e8f0fb; color:#1d4f7c; }
.layers { display:grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap:.75rem; margin:.4rem 0 1.2rem; }
.layer { background:var(--card); border:1px solid var(--line); border-left:4px solid var(--accent); border-radius:10px;
         padding:.75rem .9rem; }
.layer b { color:var(--ink); display:block; margin-bottom:.2rem; }
.layer span { color:var(--muted); font-size:.85rem; line-height:1.4; }
.meta { color:var(--muted); font-size:.9rem; margin:.2rem 0 .6rem; }
.flag { padding:.35rem 0; border-bottom:1px solid var(--line); font-size:.92rem; line-height:1.45; }
.flag:last-child { border-bottom:none; }
.flag code { font-size:.8rem; }

div[data-testid="stTabs"] button[role="tab"] p { font-size:1rem; font-weight:600; }
div[data-testid="stMetric"] { background:var(--card); border:1px solid var(--line); border-radius:12px;
                               padding:.7rem .9rem; }

@media (max-width: 640px) {
  .block-container { padding: 3.6rem .8rem 3rem; }
  .pipeline { display:none; }
  .hero { padding: 1.1rem 1.1rem; border-radius:12px; }
  .hero h1 { font-size:1.35rem; }
  .hero p { font-size:.9rem; }
  .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); gap:.5rem; }
  .card { padding:.65rem .7rem; }
  .layers { grid-template-columns: 1fr; gap:.5rem; }
  .card .val { font-size:1.05rem; }
  .card .sub { font-size:.72rem; }
  div[data-testid="stTabs"] button[role="tab"] p { font-size:.88rem; }
  div[data-testid="stMetricValue"] { font-size:1.3rem; }
}
</style>
""", unsafe_allow_html=True)

st.page_link("app_pages/demo.py", label="← Back to the demo version")
st.markdown("""
<div class="hero">
  <h1>🏭 Logistics Brochure → Investment Database</h1>
  <p>Agents' sales particulars (PDF) are turned into a typed, validated record: area, rent, vacancy,
     tenants, ESG, asking price and net initial yield, each with a verbatim quote from the PDF as evidence.</p>
  <div class="pipeline"><span>PDF</span><span>→ text / page images</span><span>→ Claude structured output</span>
     <span>→ Python validation</span><span>→ SQLite</span><span>→ analyst review &amp; CSV</span></div>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------- sidebar (advanced settings)
with st.sidebar:
    st.header("Settings")
    if SERVER_KEY:
        st.success("Claude API key configured on the server.")
        user_key = ""
    else:
        user_key = st.text_input("Anthropic API key (optional)", type="password",
                                 help="Only kept in this browser session. Without a key the offline "
                                      "rule-based extractor is used.")
    model = st.text_input("Model", value=DEFAULT_MODEL)
    st.divider()
    if st.button("🗑️ Clear my database", width="stretch"):
        storage.clear(DB)
        st.session_state.results = []
        st.success("Database cleared.")
    if hosted():
        st.caption("Each visitor has a private, temporary database that is discarded when the session ends.")

api_key = SERVER_KEY or user_key
claude_ok = bool(api_key)

tab_extract, tab_db, tab_cmp = st.tabs(["📄 Extract", "🗂️ Database", "✅ Data quality"])


# ---------------------------------------------------------------- rendering helpers
def card(label: str, value: str, sub: str = "") -> str:
    return (f'<div class="card"><div class="lbl">{html.escape(label)}</div>'
            f'<div class="val">{html.escape(value)}</div><div class="sub">{html.escape(sub)}</div></div>')


def money(v: float, cur: str | None) -> str:
    sym = {"GBP": "£", "EUR": "€"}
    return f"{sym.get(cur, (cur or '') + ' ')}{v / 1e6:,.2f}m"


def render_record(rec, text: str) -> None:
    ok = rec.status == "OK"
    title = f"{'✅' if ok else '⚠️'} {rec.asset_name or rec.file_name}"
    with st.expander(title, expanded=True):
        badge = '<span class="badge ok">OK</span>' if ok else '<span class="badge rev">Needs review</span>'
        checks = [c for c in getattr(rec, 'field_checks', []) if c.status != "missing"]
        traced = sum(c.status in ("verified", "derived") for c in checks)
        st.markdown(f'{badge} <span class="badge src">🔎 {traced}/{len(checks)} values traced to the PDF</span>'
                    f' <span class="meta">&nbsp;{html.escape(rec.file_name)} · '
                    f'{"Claude" if rec.method == "claude" else "rule-based"} · '
                    f'completeness {rec.completeness_pct:.0f}%</span>', unsafe_allow_html=True)
        rent_sub = (f"€{rec.rent_eur_per_sqm:,.0f} / sqm / yr on let area" if rec.rent_eur_per_sqm else "") + \
                   (f" · quoted per {rec.rent_period_reported}" if rec.rent_period_reported not in (None, "year") else "")
        price_val = money(rec.asking_price, rec.price_currency) if rec.asking_price else \
            ("POA" if rec.price_basis == "price on application" else "—")
        price_sub = (rec.price_basis or "") + (f" · €{rec.price_eur_per_sqm:,.0f} / sqm" if rec.price_eur_per_sqm else "")
        cards = [
            card("Location", rec.city or "—", " ".join(x for x in (rec.postcode, rec.country) if x) or "no postcode"),
            card("Total area", f"{rec.area_sqm:,.0f} sqm" if rec.area_sqm else "—",
                 f"{rec.area_sqft:,.0f} sq ft · reported in {rec.area_unit_reported}" if rec.area_sqft else ""),
            card("Vacancy", f"{rec.vacancy_rate_pct:.0f}%" if rec.vacancy_rate_pct is not None else "—"),
            card("Passing rent p.a.",
                 money(rec.passing_rent_annual, rec.rent_currency) if rec.passing_rent_annual else "—", rent_sub),
            card("Asking price", price_val, price_sub),
            card("Net initial yield", f"{rec.stated_niy_pct:.2f}%" if rec.stated_niy_pct is not None else "—",
                 f"recalculated: {rec.calculated_niy_pct:.2f}%" if rec.calculated_niy_pct is not None else ""),
            card("Tenants", ", ".join(rec.main_tenants) or "—"),
            card("ESG rating", rec.esg_rating or "—"),
        ]
        st.markdown(f'<div class="cards">{"".join(cards)}</div>', unsafe_allow_html=True)

        n_issues = sum(f.severity != "info" for f in rec.flags)
        src_tab, flags, evidence, raw = st.tabs([f"🔎 Source {traced}/{len(checks)}", f"Flags {n_issues}",
                                                 "Evidence", "Text"])
        with src_tab:
            st.dataframe(pd.DataFrame([{"": CHECK_ICON[c.status], "field": c.field,
                                        "value / reason": c.detail, "status": c.status, "source quote": c.source}
                                       for c in getattr(rec, 'field_checks', [])]),
                         hide_index=True, width="stretch",
                         column_config={"": st.column_config.TextColumn(width=40)})
            st.caption("Every value is matched back to the PDF independently of the extractor: numbers must appear "
                       "in their quote (formats such as 1.234,5 and £41.5m are understood), names must appear in "
                       "the text. ❌ mismatch = possible mis-read or hallucination, sent to review.")
        with flags:
            if not rec.flags:
                st.write("No issues found.")
            st.markdown("".join(
                f'<div class="flag">{SEV_ICON[f.severity]} <code>{html.escape(f.field)}</code> '
                f'{html.escape(f.message)}</div>' for f in rec.flags), unsafe_allow_html=True)
        with evidence:
            if rec.evidence:
                st.dataframe(pd.DataFrame([e.model_dump() for e in rec.evidence]), hide_index=True, width="stretch")
            else:
                st.caption("No evidence quotes.")
        with raw:
            st.code(text or "(no text layer)", language=None, wrap_lines=True, height=320)


# ---------------------------------------------------------------- extract tab
with tab_extract:
    options = ["Claude (LLM)", "Rule-based (offline)"]
    method_label = st.segmented_control(
        "Extraction method", options, default=options[0] if claude_ok else options[1], width="stretch",
        help="Claude reads the brochure and returns a typed schema. The rule-based regex extractor is the "
             "offline baseline it is compared against.")
    method = "claude" if method_label == options[0] else "rules"
    if method == "claude" and not claude_ok:
        st.info("Claude needs an API key (sidebar ›). The rule-based extractor works without one.")

    n_samples = len(list(SAMPLES.glob("*.pdf")))
    use_samples = st.button(f"✨ Run the {n_samples} sample brochures", type="primary", width="stretch")
    uploads = st.file_uploader("…or upload your own brochure PDFs", type="pdf", accept_multiple_files=True)
    run = st.button(f"▶ Extract {len(uploads)} uploaded PDF(s)", width="stretch") if uploads else False
    with st.expander("📥 No PDF at hand? Download a sample brochure, then upload it above"):
        st.caption("Five fictional agents' brochures with deliberately different layouts and traps "
                   "(sq ft vs sqm, two-column text, conflicting areas, a scanned image-only PDF).")
        blurbs = {"01": "UK · sq ft, GBP, price and NIY", "02": "France · two-column, tenancy schedule",
                  "03": "Germany · conflicting areas, rent on request", "04": "Netherlands · key-facts table",
                  "05": "Poland · scanned, no text layer"}
        for p in sorted(SAMPLES.glob("*.pdf")):
            left, right = st.columns([3, 2], vertical_alignment="center")
            left.markdown(f"**{p.stem[3:].replace('_', ' ')}**  \n"
                          f"<span class='meta'>{blurbs.get(p.name[:2], '')} · {p.stat().st_size / 1024:.0f} KB</span>",
                          unsafe_allow_html=True)
            right.download_button("⬇️ Download PDF", p.read_bytes(), file_name=p.name, mime="application/pdf",
                                  key=f"dl_{p.name}", width="stretch", on_click="ignore")

    real_pick = None
    with st.expander("🌍 Real brochures from agents' websites (live test on real layouts)"):
        st.caption("Publicly marketed UK logistics investments. The PDFs are not stored in this app: open the "
                   "original on the agent's site, or let the server fetch it for one extraction. The result is "
                   "compared with the headline figures printed in the brochure. Figures are as at the brochure "
                   "date and are the agent's marketing claims.")
        for b in real_brochures.BROCHURES:
            st.markdown(f"**{b['title']}**  \n<span class='meta'>{b['agent']} · {b['date']} · {b['why']}</span>",
                        unsafe_allow_html=True)
            c1, c2 = st.columns(2)
            c1.link_button("↗ Open the original PDF", b["url"], width="stretch")
            if c2.button("⚡ Fetch & extract", key=f"real_{b['id']}", width="stretch"):
                real_pick = b["id"]

    files: list[tuple[str, bytes]] = []
    if use_samples:
        files = [(p.name, p.read_bytes()) for p in sorted(SAMPLES.glob("*.pdf"))]
        st.session_state.real_ids = {}
    elif run and uploads:
        files = [(u.name, u.getvalue()) for u in uploads]
        st.session_state.real_ids = {}
    elif real_pick:
        try:
            with st.spinner("Downloading the brochure from the agent's website …"):
                data = real_brochures.fetch(real_pick)
            name = real_brochures.BY_ID[real_pick]["url"].rsplit("/", 1)[-1]
            files = [(name, data)]
            st.session_state.real_ids = {name: real_pick}
        except Exception as e:
            st.error(f"Could not fetch the brochure ({e}). Use 'Open the original PDF', download it and upload it "
                     "above instead.")

    if files and method == "claude":
        if not claude_ok:
            st.error("Add an API key in the sidebar, or switch to the rule-based method.")
            files = []
        elif SERVER_KEY and st.session_state.claude_runs + len(files) > CLAUDE_RUNS_PER_SESSION:
            st.warning(f"Demo limit: {CLAUDE_RUNS_PER_SESSION} Claude extractions per visit. "
                       "Switch to rule-based to keep exploring.")
            files = []

    if files:
        results, bar = [], st.progress(0.0, text="Starting …")
        for i, (name, data) in enumerate(files):
            bar.progress(i / len(files), text=f"Processing {name} …")
            try:
                rec, text = process(data, name, method, api_key=api_key or None, model=model, db_path=DB)
                results.append((rec, text))
                if method == "claude":
                    st.session_state.claude_runs += 1
            except Exception as e:
                st.error(f"{name}: {e}")
        bar.empty()
        st.session_state.results = results

    if st.session_state.results:
        res = st.session_state.results
        n_ok = sum(r.status == "OK" for r, _ in res)
        st.success(f"{len(res)} brochure(s) extracted and saved to SQLite: {n_ok} OK, "
                   f"{len(res) - n_ok} need review. Open the Database tab to review and export.")
        for rec, text in res:
            rid = st.session_state.get("real_ids", {}).get(rec.file_name)
            if rid:
                b = real_brochures.BY_ID[rid]
                rows = real_brochures.compare(rec, b["reference"])
                hits = sum(r[""] == "✅" for r in rows)
                st.markdown(f"##### Real brochure check: {hits}/{len(rows)} headline figures match the brochure")
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
                st.caption(f"Source: [{b['agent']} brochure, {b['date']}]({b['url']}). {b['why']}")
            render_record(rec, text)
    else:
        st.caption("Tip: run the samples once with each method, then open the Data quality tab.")

# ---------------------------------------------------------------- database tab
with tab_db:
    with st.expander("Import existing data (CSV)"):
        st.caption("Add records you already have, e.g. an earlier export from this app or a deal list, to compare "
                   "and analyse them next to new extractions. Columns are matched by name (asset_name, city, "
                   "postcode, area_sqm, passing_rent_annual, rent_currency, asking_price, stated_niy_pct, ...); "
                   "only asset_name is required. An exported CSV can be imported back unchanged.")
        up_csv = st.file_uploader("CSV file", type=["csv"], key="csv_import", label_visibility="collapsed")
        if up_csv is not None:
            try:
                incoming = pd.read_csv(up_csv)
                st.dataframe(incoming.head(5), hide_index=True, width="stretch")
                if st.button(f"Import {len(incoming)} row(s)", type="primary"):
                    n = storage.import_csv(incoming, DB, source=up_csv.name)
                    st.toast(f"Imported {n} record(s).")
                    st.rerun()
            except (ValueError, pd.errors.ParserError) as e:
                st.error(f"Could not import this file: {e}")
    df = storage.load(DB)
    if df.empty:
        st.info("No records yet. Extract some brochures first.")
    else:
        assets = df.drop_duplicates("file_sha256")
        st.markdown('<div class="cards">' + "".join([
            card("Assets", f"{assets.shape[0]}", f"{len(df)} extraction(s)"),
            card("Total area", f"{assets['area_sqm'].sum() / 1000:,.0f}k sqm"),
            card("Needs review", f"{int((~df['status'].isin(['OK', 'Imported'])).sum())}",
                 f"{int((df['method'] == 'imported').sum())} imported" if (df['method'] == 'imported').any() else ""),
            card("Avg completeness", "—" if df['completeness_pct'].isna().all()
                 else f"{df['completeness_pct'].mean():.0f}%"),
        ]) + "</div>", unsafe_allow_html=True)

        st.markdown("##### Review & correct")
        st.caption("Edit cells, tick *reviewed*, then save. Analyst edits overwrite the extracted values "
                   "(sq ft is recalculated from sqm).")
        show = ["id", "reviewed", "status", "method", "asset_name", "city", "postcode", "country",
                "area_sqm", "area_sqft", "passing_rent_annual", "rent_currency", "rent_eur_per_sqm",
                "vacancy_rate_pct", "main_tenants", "esg_rating", "asking_price", "price_currency",
                "stated_niy_pct", "calculated_niy_pct", "price_eur_per_sqm", "completeness_pct", "flag_count",
                "file_name"]
        view = df[show].copy()
        view["reviewed"] = view["reviewed"].astype(bool)
        edited = st.data_editor(
            view, hide_index=True, width="stretch",
            disabled=["id", "status", "method", "file_name", "area_sqft", "rent_eur_per_sqm", "price_currency",
                      "calculated_niy_pct", "price_eur_per_sqm",
                      "completeness_pct", "flag_count", "country", "rent_currency"],
            column_config={
                "id": None,
                "reviewed": st.column_config.CheckboxColumn("✓", width="small", pinned=True),
                "asset_name": st.column_config.TextColumn("Asset", pinned=True),
                "area_sqm": st.column_config.NumberColumn(format="%.0f"),
                "area_sqft": st.column_config.NumberColumn(format="%.0f"),
                "passing_rent_annual": st.column_config.NumberColumn(format="%.0f"),
                "asking_price": st.column_config.NumberColumn(format="%.0f"),
                "stated_niy_pct": st.column_config.NumberColumn("NIY stated %", format="%.2f"),
                "calculated_niy_pct": st.column_config.NumberColumn("NIY calc. %", format="%.2f"),
                "vacancy_rate_pct": st.column_config.NumberColumn(min_value=0, max_value=100),
            },
        )
        b1, b2 = st.columns(2)
        if b1.button("💾 Save review", width="stretch"):
            n = storage.save_review(edited, DB)
            st.toast(f"Saved. {n} change(s) written to the audit trail.")
            st.rerun()
        b2.download_button("⬇️ Export CSV", df.drop(columns=["flags_json", "evidence_json"]).to_csv(index=False),
                           file_name="logistics_assets.csv", mime="text/csv", width="stretch")

        label = {int(r.id): f"{r.asset_name or r.file_name} · {r.method}" for r in df.itertuples()}
        d1, d2 = st.columns([3, 1], vertical_alignment="bottom")
        to_delete = d1.multiselect("Delete records", list(label), format_func=label.get,
                                   placeholder="Choose records to delete")
        if d2.button("Delete", width="stretch", disabled=not to_delete):
            n = storage.delete(to_delete, DB)
            st.session_state.results = [r for r in st.session_state.results
                                        if r[0].file_sha256 in set(storage.load(DB)["file_sha256"])]
            st.toast(f"Deleted {n} record(s).")
            st.rerun()

        st.markdown("##### Rent per sqm on let area (EUR / yr)")
        chart = df.dropna(subset=["rent_eur_per_sqm"]).drop_duplicates("file_sha256")
        if not chart.empty:
            st.bar_chart(chart.set_index("asset_name")["rent_eur_per_sqm"], horizontal=True,
                         color="#1d4f7c", height=260)

        st.markdown("##### Open flags")
        rows = [{"asset": r.asset_name or r.file_name, "method": r.method, **f}
                for r in df.itertuples() for f in json.loads(r.flags_json or "[]") if f["severity"] != "info"]
        if rows:
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        else:
            st.caption("No open warnings or errors.")

        st.markdown("##### Audit trail")
        edits = storage.load_edits(DB)
        if edits.empty:
            st.caption("No analyst edits yet. Every corrected value is logged here with its original value and time, "
                       "so nothing in the database is changed without a trace.")
        else:
            st.dataframe(edits, hide_index=True, width="stretch")

# ---------------------------------------------------------------- compare tab
import hashlib

# Cache key includes a hash of the project's code, so results cached by an older deployment are never reused.
CODE_VERSION = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(ROOT.glob("*.py")))).hexdigest()[:12]


@st.cache_data(show_spinner=False)
def robustness_rows(code_version: str) -> list[dict]:
    return robustness.run()


@st.cache_data(show_spinner=False)
def golden_eval(method: str, code_version: str) -> dict:
    return evaluate.run(method)


with tab_cmp:
    st.markdown("##### How each value is made trustworthy")
    st.markdown("""<div class="layers">
      <div class="layer"><b>1 · Typed schema</b><span>Claude must return a Pydantic object: values as stated,
        units, currency, rent period, plus a verbatim quote per field. No free text.</span></div>
      <div class="layer"><b>2 · Source grounding</b><span>Every number must appear in its quote, every name in the
        PDF text, the currency must match. Checked by code, not by the model.</span></div>
      <div class="layer"><b>3 · Business rules</b><span>Units, plausibility ranges, tenancy schedule totals, NIY
        recalculated from rent and price, postcode formats.</span></div>
      <div class="layer"><b>4 · Measured accuracy</b><span>Hand-labelled golden set scored field by field, and an
        error-injection test that proves the checks fire. Both run in CI.</span></div>
      <div class="layer"><b>5 · Human review</b><span>Anything flagged is "Needs review"; analyst edits are logged
        old → new in an audit trail.</span></div>
    </div>""", unsafe_allow_html=True)

    st.markdown("##### Does the validator catch real mistakes?")
    rows = robustness_rows(CODE_VERSION)
    caught, wo = sum(r["caught"] for r in rows), sum(r["caught_without_grounding"] for r in rows)
    m1, m2, m3 = st.columns(3)
    m1.markdown(card("Injected errors caught", f"{caught}/{len(rows)}", "record sent to review, right field flagged"),
                unsafe_allow_html=True)
    m2.markdown(card("Without source grounding", f"{wo}/{len(rows)}", "what layer 2 adds"), unsafe_allow_html=True)
    m3.markdown(card("Error types", f"{len(robustness.MUTATIONS)}", "on 2 brochures known to be correct"),
                unsafe_allow_html=True)
    st.dataframe(pd.DataFrame([{"injected error": r["error"], "cause": r["cause"], "brochure": r["doc"][3:-4],
                                "caught": "✅" if r["caught"] else "❌",
                                "w/o grounding": "✅" if r["caught_without_grounding"] else "❌",
                                "flagged": ", ".join(r["flags"])} for r in rows]),
                 hide_index=True, width="stretch", height=280)

    st.markdown("##### Accuracy on the hand-labelled golden set")
    st.caption("5 brochures x 12 fields, labelled by hand. Numbers within 1 %, a null only counts as correct when the "
               "brochure really does not state the value, tenant lists must match exactly.")
    run_claude = False
    if SERVER_KEY:
        run_claude = st.button("▶ Score Claude on the golden set now (5 API calls)", width="stretch")
    results = {"rules": golden_eval("rules", CODE_VERSION)}
    if SERVER_KEY and (run_claude or "golden_claude" in st.session_state):
        if run_claude and "golden_claude" not in st.session_state:
            if st.session_state.claude_runs + 5 > CLAUDE_RUNS_PER_SESSION:
                st.warning("Demo limit reached for this visit.")
            else:
                with st.spinner("Claude is reading the 5 brochures …"):
                    try:
                        st.session_state.golden_claude = evaluate.run("claude", api_key=SERVER_KEY)
                        st.session_state.claude_runs += 5
                    except Exception as e:
                        st.error(f"Claude evaluation failed: {e}")
        if "golden_claude" in st.session_state:
            results["claude"] = st.session_state.golden_claude
    acc = st.columns(len(results))
    for col, (m, res) in zip(acc, results.items()):
        col.markdown(card(f"{'Claude' if m == 'claude' else 'Rule-based'} accuracy", f"{evaluate.accuracy(res):.0f}%",
                          f"{sum(v for row in res.values() for v in row.values())}/"
                          f"{sum(len(row) for row in res.values())} fields correct"), unsafe_allow_html=True)
    grid = pd.DataFrame({f: {f"{m} · {doc[3:-4]}": "✅" if res[doc][f] else "❌" for m, res in results.items()
                             for doc in res} for f in evaluate.FIELDS})
    st.dataframe(grid, width="stretch")

    st.markdown("##### Claude vs rule-based, per brochure")
    st.caption("Run the same PDFs with both methods and the differences are highlighted.")
    df = storage.load(DB)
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

