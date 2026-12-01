"""Streamlit front end:  streamlit run app.py

One page, one flow:  pick a brochure  ->  Extract  ->  every field with a check mark and the PDF quote  ->  export.

Hosted demo behaviour: the offline rule-based extractor needs no API key; a server-side ANTHROPIC_API_KEY
(Streamlit secret) switches on Claude and is never sent to the browser; each visitor has a private database.
"""
import hashlib
import html
import importlib
import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

import schema, extract, verify, validate, storage, pipeline, evaluate, robustness, real_brochures  # noqa: E401

# Streamlit keeps imported modules in memory between runs; after a redeploy that can mix old and new code.
for _m in (schema, extract, verify, validate, storage, pipeline, evaluate, robustness, real_brochures):
    importlib.reload(_m)

ROOT = Path(__file__).parent
SAMPLES = sorted((ROOT / "sample_pdfs").glob("*.pdf"))
CLAUDE_RUNS_PER_SESSION = 15
CODE_VERSION = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(ROOT.glob("*.py")))).hexdigest()[:12]

st.set_page_config(page_title="Logistics Brochure Extractor", page_icon="🏭", layout="centered",
                   initial_sidebar_state="collapsed")


def secret(name: str) -> str:
    try:
        val = st.secrets.get(name)
    except Exception:
        val = None
    return str(val or os.getenv(name, "")).strip()


def hosted() -> bool:
    return secret("PUBLIC_DEMO").lower() in ("1", "true", "yes") or ROOT.resolve().parts[1:3] == ("mount", "src")


if "db_path" not in st.session_state:
    st.session_state.db_path = (Path(tempfile.mkdtemp(prefix="brochures_")) / "assets.db") if hosted() \
        else storage.DB_PATH
    st.session_state.result = None      # (AssetRecord, raw text, real-brochure id or None)
    st.session_state.claude_runs = 0
DB: Path = st.session_state.db_path
API_KEY = secret("ANTHROPIC_API_KEY")

# ---------------------------------------------------------------- style
st.markdown("""
<style>
:root { --ink:#1c2733; --muted:#6b7a89; --line:#e3e8ef; --ok:#1e7b3c; --warn:#a15c00; --bad:#b42318; }
[data-testid="stAppDeployButton"], footer, [data-testid="stSidebarCollapsedControl"] { display:none !important; }
.block-container { padding-top: 3.2rem; padding-bottom: 4rem; }
h1.title { font-size: 1.7rem; margin: 0; padding: 0; color: var(--ink); }
p.sub { color: var(--muted); margin: .2rem 0 1.2rem; }
.step { font-weight: 700; color: var(--ink); margin: .6rem 0 .2rem; }
.head { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem; margin:.2rem 0 .8rem; }
.head b { font-size:1.15rem; color:var(--ink); }
.pill { border-radius:999px; padding:.15rem .7rem; font-size:.82rem; font-weight:600; }
.pill.ok { background:#e6f4ea; color:var(--ok); } .pill.rev { background:#fff4e0; color:var(--warn); }
.pill.src { background:#e8f0fb; color:#1d4f7c; }
.row { display:grid; grid-template-columns: 1.6rem 8.5rem 1fr; gap:.1rem .6rem; padding:.55rem 0;
       border-bottom:1px solid var(--line); align-items:start; }
.row .ic { font-size:1rem; line-height:1.4; } .row .lbl { color:var(--muted); font-size:.9rem; line-height:1.5; }
.row .val { color:var(--ink); font-weight:600; line-height:1.5; overflow-wrap:anywhere; }
.row .q { grid-column: 3; color:var(--muted); font-size:.8rem; font-style:italic; overflow-wrap:anywhere; }
.row .iss { grid-column: 2 / 4; color:var(--warn); font-size:.85rem; }
.row .ref { grid-column: 3; font-size:.8rem; color:#1d4f7c; }
.trust { display:grid; grid-template-columns: repeat(3, 1fr); gap:.6rem; margin:.4rem 0 .6rem; }
.trust div { border:1px solid var(--line); border-radius:10px; padding:.6rem .7rem; background:#fff; }
.trust b { display:block; font-size:1.3rem; color:var(--ink); } .trust span { font-size:.78rem; color:var(--muted); }
@media (max-width: 640px) {
  .block-container { padding: 3rem .9rem 3rem; }
  h1.title { font-size: 1.35rem; }
  .row { grid-template-columns: 1.4rem 1fr; } .row .lbl { grid-column: 2; } .row .val, .row .q, .row .ref { grid-column: 2; }
  .row .iss { grid-column: 2; }
  .trust { grid-template-columns: 1fr 1fr 1fr; gap:.4rem; } .trust b { font-size:1.05rem; }
}
</style>
""", unsafe_allow_html=True)

st.markdown('<h1 class="title">🏭 Logistics Brochure Extractor</h1>'
            '<p class="sub">Turn a warehouse sales brochure (PDF) into checked investment data.</p>',
            unsafe_allow_html=True)

# ---------------------------------------------------------------- 1. pick a brochure
SAMPLE_FLAGS = {"01": "🇬🇧", "02": "🇫🇷", "03": "🇩🇪", "04": "🇳🇱", "05": "🇵🇱"}
choices = {f"{SAMPLE_FLAGS.get(p.name[:2], '')} {p.stem[3:].replace('_', ' ')} · sample": ("sample", p) for p in SAMPLES}
choices |= {f"🇬🇧 {b['title']} · real, {b['agent']}": ("real", b["id"]) for b in real_brochures.BROCHURES}
UPLOAD = "📎 Upload my own PDF"
choices[UPLOAD] = ("upload", None)

st.markdown('<div class="step">1 · Choose a brochure</div>', unsafe_allow_html=True)
pick = st.selectbox("Brochure", list(choices), label_visibility="collapsed")
kind, ref = choices[pick]
upload = st.file_uploader("PDF", type="pdf", label_visibility="collapsed") if kind == "upload" else None
if kind == "sample":
    st.download_button("⬇ Download this PDF to try the upload yourself", ref.read_bytes(), file_name=ref.name,
                       mime="application/pdf", on_click="ignore", type="tertiary")
elif kind == "real":
    b = real_brochures.BY_ID[ref]
    st.caption(f"Public brochure by {b['agent']}, {b['date']} · [open original]({b['url']}) · not stored here")

use_claude = False
if API_KEY:
    use_claude = st.toggle("Use Claude (LLM)", value=True, help="Off = offline rule-based extractor")
else:
    st.caption("Running offline with the rule-based extractor (no API key on this server).")

st.markdown('<div class="step">2 · Extract</div>', unsafe_allow_html=True)
go = st.button("Extract data", type="primary", width="stretch", disabled=kind == "upload" and not upload)

if go:
    method = "claude" if use_claude else "rules"
    if method == "claude" and st.session_state.claude_runs >= CLAUDE_RUNS_PER_SESSION:
        st.warning("Demo limit reached for Claude; switched to the rule-based extractor.")
        method = "rules"
    try:
        with st.spinner("Reading the PDF and checking every value …"):
            if kind == "sample":
                name, data = ref.name, ref.read_bytes()
            elif kind == "real":
                name, data = real_brochures.BY_ID[ref]["url"].rsplit("/", 1)[-1], real_brochures.fetch(ref)
            else:
                name, data = upload.name, upload.getvalue()
            rec, text = pipeline.process(data, name, method, api_key=API_KEY or None, db_path=DB)
        if method == "claude":
            st.session_state.claude_runs += 1
        st.session_state.result = (rec, text, ref if kind == "real" else None)
    except Exception as e:
        hint = " Open the original, download it and choose “Upload my own PDF”." if kind == "real" else ""
        st.error(f"Could not process this brochure: {e}.{hint}")


# ---------------------------------------------------------------- 3. result
def fmt_money(v, cur) -> str:
    sym = {"GBP": "£", "EUR": "€"}.get(cur, (cur or "") + " ")
    return f"{sym}{v / 1e6:,.2f}m"


ROWS = [  # (field in field_checks, label, flag fields that belong to this row)
    ("asset_name", "Asset", {"asset_name"}),
    ("city", "City", {"city"}),
    ("postcode", "Postcode", {"postcode"}),
    ("area_sqm", "Total area", {"area", "area_sqm"}),
    ("passing_rent_annual", "Passing rent", {"passing_rent", "passing_rent_annual"}),
    ("vacancy_rate_pct", "Vacancy", {"vacancy", "vacancy_rate_pct"}),
    ("main_tenants", "Tenants", {"main_tenants", "tenancy_schedule"}),
    ("asking_price", "Asking price", {"asking_price"}),
    ("stated_niy_pct", "Net initial yield", {"stated_niy", "stated_niy_pct"}),
    ("esg_rating", "ESG", {"esg_rating"}),
]


def display_value(rec, field) -> str:
    if field == "area_sqm" and rec.area_sqm:
        return f"{rec.area_sqm:,.0f} sqm ({rec.area_sqft:,.0f} sq ft)"
    if field == "passing_rent_annual" and rec.passing_rent_annual:
        return fmt_money(rec.passing_rent_annual, rec.rent_currency) + " a year"
    if field == "asking_price":
        if rec.asking_price:
            return fmt_money(rec.asking_price, rec.price_currency) + (f" ({rec.price_basis})" if rec.price_basis else "")
        return "Price on application" if rec.price_basis == "price on application" else "—"
    if field == "stated_niy_pct" and rec.stated_niy_pct is not None:
        calc = f" · recalculated {rec.calculated_niy_pct:.2f}%" if rec.calculated_niy_pct is not None else ""
        return f"{rec.stated_niy_pct:.2f}%{calc}"
    if field == "vacancy_rate_pct" and rec.vacancy_rate_pct is not None:
        return f"{rec.vacancy_rate_pct:.0f}%"
    if field == "main_tenants":
        return ", ".join(rec.main_tenants) or "—"
    val = getattr(rec, field, None)
    return str(val) if val not in (None, "") else "—"


def render(rec, text, real_id) -> None:
    checks = getattr(rec, "field_checks", [])
    issues = [f for f in rec.flags if f.severity in ("error", "warning")]
    counted = [c for c in checks if c.status != "missing"]
    traced = sum(c.status in ("verified", "derived") for c in counted)
    ok = rec.status == "OK"
    st.markdown('<div class="step">3 · Result</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="head"><b>{html.escape(rec.asset_name or rec.file_name)}</b>'
                f'<span class="pill {"ok" if ok else "rev"}">{"✓ Ready" if ok else "⚠ Needs review"}</span>'
                f'<span class="pill src">{traced}/{len(counted)} values found in the PDF</span></div>',
                unsafe_allow_html=True)

    reference = real_brochures.BY_ID[real_id]["reference"] if real_id else {}
    ref_rows = {r["field"]: r for r in real_brochures.compare(rec, reference)} if reference else {}
    used_flags = set()
    out = []
    for field, label, flag_fields in ROWS:
        fc = [c for c in checks if c.field == field]
        fl = [f for f in issues if f.field in flag_fields]
        used_flags |= {id(f) for f in fl}
        statuses = {c.status for c in fc}
        if fl or "mismatch" in statuses:
            icon = "⚠️"
        elif statuses <= {"missing"}:
            icon = "▫️"
        elif statuses & {"verified", "derived"}:
            icon = "✅"
        else:
            icon = "👁️"
        quote = next((c.source for c in fc if c.source), "")
        row = (f'<div class="row"><span class="ic">{icon}</span><span class="lbl">{label}</span>'
               f'<span class="val">{html.escape(display_value(rec, field))}</span>')
        if quote:
            row += f'<span class="q">“{html.escape(quote)}”</span>'
        if field in ref_rows:
            r = ref_rows[field]
            row += f'<span class="ref">{r[""]} brochure says {html.escape(str(r["in the brochure"]))}</span>'
        for f in fl[:2]:
            row += f'<span class="iss">{html.escape(f.message)}</span>'
        out.append(row + "</div>")
    st.markdown("".join(out), unsafe_allow_html=True)

    other = [f for f in issues if id(f) not in used_flags]
    for f in other:
        st.warning(f.message, icon="⚠️")
    st.caption("✅ found in the PDF · ⚠️ check this · ▫️ not in the brochure · 👁️ check by eye (scanned PDF)")
    with st.expander("Show the PDF text"):
        st.code(text or "(no text layer: scanned PDF)", language=None, wrap_lines=True, height=280)


if st.session_state.result:
    render(*st.session_state.result)

# ---------------------------------------------------------------- 4. saved data
df = storage.load(DB)
if not df.empty:
    st.markdown('<div class="step">4 · Your database</div>', unsafe_allow_html=True)
    view = df[["asset_name", "city", "area_sqm", "passing_rent_annual", "rent_currency", "asking_price",
               "stated_niy_pct", "status"]].rename(columns={
        "asset_name": "Asset", "city": "City", "area_sqm": "Area sqm", "passing_rent_annual": "Rent p.a.",
        "rent_currency": "Cur.", "asking_price": "Price", "stated_niy_pct": "NIY %", "status": "Status"})
    st.dataframe(view, hide_index=True, width="stretch",
                 column_config={"Area sqm": st.column_config.NumberColumn(format="localized"),
                                "Rent p.a.": st.column_config.NumberColumn(format="localized"),
                                "Price": st.column_config.NumberColumn(format="localized")})
    st.download_button("⬇ Export CSV", df.drop(columns=["flags_json", "evidence_json", "field_checks_json"],
                                               errors="ignore").to_csv(index=False),
                       file_name="logistics_assets.csv", mime="text/csv", width="stretch")


# ---------------------------------------------------------------- how we know it's right
@st.cache_data(show_spinner=False)
def quality(code_version: str) -> tuple[int, int, float]:
    rows = robustness.run()
    return sum(r["caught"] for r in rows), len(rows), evaluate.accuracy(evaluate.run("rules"))


with st.expander("How do we know the numbers are right?"):
    caught, total, acc = quality(CODE_VERSION)
    st.markdown(f'<div class="trust"><div><b>{caught}/{total}</b><span>planted errors caught</span></div>'
                f'<div><b>{acc:.0f}%</b><span>fields correct on 5 hand-checked brochures (offline mode)</span></div>'
                f'<div><b>3</b><span>independent checks per value</span></div></div>', unsafe_allow_html=True)
    st.markdown("1. **Found in the PDF**: every number and name must appear in the brochure text.  \n"
                "2. **Adds up**: yield is recalculated from rent and price; areas, units and ranges are checked.  \n"
                "3. **Tested**: we plant realistic mistakes (wrong digits, £ vs €, invented tenant) and confirm "
                "each one is flagged.")
