"""Demo page (the landing page). Run the app with:  streamlit run app.py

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

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = sorted((ROOT / "sample_pdfs").glob("*.pdf"))
CLAUDE_RUNS_PER_SESSION = 15
CODE_VERSION = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(ROOT.glob("*.py")))).hexdigest()[:12]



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
st.session_state.setdefault("result", None)      # (AssetRecord, raw text, real-brochure id or None)
st.session_state.setdefault("claude_runs", 0)
DB: Path = st.session_state.db_path
API_KEY = secret("ANTHROPIC_API_KEY")

# ---------------------------------------------------------------- style
st.markdown("""
<style>
:root { --ink:#1c2733; --muted:#6b7a89; --line:#e3e8ef; --ok:#1e7b3c; --warn:#a15c00; --bad:#b42318; }
[data-testid="stAppDeployButton"], footer, [data-testid="stSidebarCollapsedControl"] { display:none !important; }
.block-container { padding-top: 3.2rem; padding-bottom: 4rem; max-width: 1180px; }
.meta { color: var(--muted); font-size: .88rem; margin: 0 0 .6rem; }
h1.title { font-size: 1.7rem; margin: 0; padding: 0; color: var(--ink); }
p.sub { color: var(--muted); margin: .2rem 0 1.2rem; }
.step { font-weight: 700; color: var(--ink); margin: .6rem 0 .2rem; }
.head { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem; margin:.2rem 0 .8rem; }
.head b { font-size:1.15rem; color:var(--ink); }
.pill { border-radius:999px; padding:.15rem .7rem; font-size:.82rem; font-weight:600; }
.pill { border:1px solid var(--line); } .pill.ok { background:#eef7f0; color:var(--ok); } .pill.rev { background:#fdf6ec; color:var(--warn); }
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
            '<p class="sub">Turn a warehouse sales brochure (PDF) into reviewed investment data.</p>',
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
go = st.button("Extract and check", type="primary", width="stretch", disabled=kind == "upload" and not upload)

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


# ---------------------------------------------------------------- 3. review worksheet
FIELDS = [  # (db column / field_checks name, label, unit, flag fields that belong to this row)
    ("asset_name", "Asset name", "", {"asset_name"}),
    ("city", "City", "", {"city"}),
    ("postcode", "Postcode", "", {"postcode"}),
    ("area_sqm", "Total area", "sqm", {"area", "area_sqm"}),
    ("passing_rent_annual", "Passing rent", "per year", {"passing_rent", "passing_rent_annual"}),
    ("vacancy_rate_pct", "Vacancy", "%", {"vacancy", "vacancy_rate_pct"}),
    ("main_tenants", "Tenants", "", {"main_tenants", "tenancy_schedule"}),
    ("asking_price", "Asking price", "", {"asking_price"}),
    ("stated_niy_pct", "Net initial yield", "%", {"stated_niy", "stated_niy_pct"}),
    ("esg_rating", "ESG rating", "", {"esg_rating"}),
]
NUMERIC = {"area_sqm", "passing_rent_annual", "vacancy_rate_pct", "asking_price", "stated_niy_pct"}
STATUSES = ["Verified", "Needs review", "Confirmed"]


def raw_value(rec, field) -> str:
    v = getattr(rec, field, None)
    if field == "main_tenants":
        return "; ".join(v or [])
    if v is None or v == "":
        return ""
    if field in NUMERIC:
        return f"{v:,.2f}" if field in ("stated_niy_pct",) else f"{v:,.0f}"
    return str(v)


def unit_of(rec, field, unit) -> str:
    if field == "passing_rent_annual":
        return f"{rec.rent_currency or ''} per year".strip()
    if field == "asking_price":
        return rec.price_currency or ""
    return unit


def parse_value(field, text):
    text = (text or "").strip()
    if field == "main_tenants":
        return text or None
    if field in NUMERIC:
        if not text:
            return None
        return float(text.replace(",", "").replace("£", "").replace("€", "").replace("%", "").strip())
    return text or None


def worksheet(rec, real_id) -> pd.DataFrame:
    checks = getattr(rec, "field_checks", [])
    issues = [f for f in rec.flags if f.severity in ("error", "warning")]
    ref_rows = {r["field"]: r for r in real_brochures.compare(rec, real_brochures.BY_ID[real_id]["reference"])} \
        if real_id else {}
    rows = []
    for field, label, unit, flag_fields in FIELDS:
        fc = [c for c in checks if c.field == field]
        fl = [f for f in issues if f.field in flag_fields]
        st_set = {c.status for c in fc}
        if fl:
            check = fl[0].message
        elif "mismatch" in st_set:
            check = next(c.detail for c in fc if c.status == "mismatch")
        elif st_set and st_set <= {"verified", "derived"}:
            check = "Derived from the brochure" if "derived" in st_set else "Found in the PDF"
        elif "manual" in st_set:
            check = "Scanned PDF: compare with the page"
        else:
            check = "Not stated in the brochure"
        ok = not fl and st_set and st_set <= {"verified", "derived"}
        row = {"Field": label, "Extracted value": raw_value(rec, field), "Unit": unit_of(rec, field, unit),
               "Source (PDF quote)": next((c.source for c in fc if c.source), ""),
               "Automated check": check, "Status": "Verified" if ok else "Needs review", "_field": field}
        if ref_rows:
            r = ref_rows.get(field)
            row["Brochure figure"] = str(r["in the brochure"]) if r else ""
        rows.append(row)
    return pd.DataFrame(rows)


def db_row(rec):
    df = storage.load(DB)
    m = df[(df["file_sha256"] == rec.file_sha256) & (df["method"] == rec.method)]
    return m.iloc[0] if not m.empty else None


def render(rec, text, real_id) -> None:
    stored = db_row(rec)
    approved = stored is not None and bool(stored["reviewed"])
    sheet = worksheet(rec, real_id)
    n_open = int((sheet["Status"] == "Needs review").sum())
    st.markdown('<div class="step">3 · Review</div>', unsafe_allow_html=True)
    state = "Approved" if approved else f"Pending review · {n_open} of {len(sheet)} fields to check"
    st.markdown(f'<div class="head"><b>{html.escape(rec.asset_name or rec.file_name)}</b>'
                f'<span class="pill {"ok" if approved else "rev"}">{state}</span></div>'
                f'<div class="meta">{html.escape(rec.file_name)} · '
                f'{"Claude" if rec.method == "claude" else "rule-based extractor"} · '
                f'{sum(sheet["Status"] == "Verified")} fields verified automatically against the PDF</div>',
                unsafe_allow_html=True)

    cols = ["Field", "Extracted value", "Unit", "Source (PDF quote)", "Automated check", "Status"]
    if "Brochure figure" in sheet:
        cols.insert(4, "Brochure figure")
    edited = st.data_editor(
        sheet[cols], hide_index=True, width="stretch", key=f"ws_{rec.file_sha256}_{rec.method}",
        disabled=[c for c in cols if c not in ("Extracted value", "Status")],
        column_config={
            "Field": st.column_config.TextColumn(width="medium", pinned=True),
            "Extracted value": st.column_config.TextColumn(width="medium", help="Edit to correct the value"),
            "Unit": st.column_config.TextColumn(width="small"),
            "Source (PDF quote)": st.column_config.TextColumn(width="medium"),
            "Automated check": st.column_config.TextColumn(width="large"),
            "Status": st.column_config.SelectboxColumn(options=STATUSES, required=True, width="small",
                                                       help="Set to Confirmed once you have checked the field"),
        })
    st.caption("Verified = matched to the PDF by the automated checks. Needs review = check it against the PDF, "
               "correct the value if needed, then set it to Confirmed.")

    still_open = int((edited["Status"] == "Needs review").sum())
    changed = [(f, new) for f, old, new in zip(sheet["_field"], sheet["Extracted value"], edited["Extracted value"])
               if (new or "") != (old or "")]
    c1, c2 = st.columns([1, 1])
    approve = c1.button(f"Approve record" + (f" ({still_open} fields still to check)" if still_open else ""),
                        type="primary", width="stretch", disabled=bool(still_open),
                        key=f"ap_{rec.file_sha256}_{rec.method}")
    with c2.popover("Show the PDF text", width="stretch"):
        st.code(text or "(no text layer: scanned PDF)", language=None, wrap_lines=True, height=320)
    if approve:
        try:
            values = {f: parse_value(f, v) for f, v in changed}
        except ValueError:
            st.error("A corrected number could not be read. Use digits only, e.g. 18600 or 4.9.")
            return
        n = storage.approve(rec.file_sha256, rec.method, values, DB)
        st.toast(f"Approved. {len(values)} value(s) corrected, {n} change(s) logged in the audit trail.")
        st.rerun()


if st.session_state.result:
    render(*st.session_state.result)

# ---------------------------------------------------------------- 4. database
df = storage.load(DB)
if not df.empty:
    st.markdown('<div class="step">4 · Database</div>', unsafe_allow_html=True)
    df["Review"] = df["reviewed"].map(lambda r: "Approved" if r else "Pending review")
    df["Automated checks"] = df["flag_count"].map(lambda n: "Not run (imported)" if pd.isna(n) else
                                                  "All passed" if not n else f"{int(n)} issue(s)")
    view = df[["Review", "asset_name", "city", "postcode", "area_sqm", "passing_rent_annual", "rent_currency",
               "vacancy_rate_pct", "main_tenants", "asking_price", "stated_niy_pct", "esg_rating",
               "Automated checks", "method", "file_name"]].rename(columns={
        "asset_name": "Asset", "city": "City", "postcode": "Postcode", "area_sqm": "Area (sqm)",
        "passing_rent_annual": "Rent p.a.", "rent_currency": "Currency", "vacancy_rate_pct": "Vacancy %",
        "main_tenants": "Tenants", "asking_price": "Asking price", "stated_niy_pct": "NIY %",
        "esg_rating": "ESG", "method": "Extractor", "file_name": "Source file"})
    n_ok = int(df["reviewed"].sum())
    st.markdown(f'<div class="meta">{len(df)} record(s): {n_ok} approved, {len(df) - n_ok} pending review. '
                f'Approved records carry the analyst-confirmed values; every correction is in the audit log.</div>',
                unsafe_allow_html=True)
    picked = st.dataframe(view, hide_index=True, width="stretch", key="db_table",
                 on_select="rerun", selection_mode="multi-row",
                 column_config={"Area (sqm)": st.column_config.NumberColumn(format="localized"),
                                "Rent p.a.": st.column_config.NumberColumn(format="localized"),
                                "Asking price": st.column_config.NumberColumn(format="localized"),
                                "Review": st.column_config.TextColumn(pinned=True)})
    sel_ids = df.iloc[picked.selection.rows]["id"].tolist() if picked and picked.selection.rows else []
    st.caption("Tick rows on the left of the table to delete them.")

    def forget(ids=None):
        """Drop the worksheet on screen if its record is gone, so Approve can never hit a deleted row."""
        res = st.session_state.result
        if res and (ids is None or res[0].file_sha256 in set(df[df["id"].isin(ids)]["file_sha256"])):
            st.session_state.result = None

    d1, d2 = st.columns(2)
    if d1.button(f"Delete selected ({len(sel_ids)})", width="stretch", disabled=not sel_ids):
        forget(sel_ids)
        n = storage.delete(sel_ids, DB)
        st.toast(f"Deleted {n} record(s).")
        st.rerun()
    with d2.popover("Clear all data", width="stretch"):
        st.write(f"Delete all {len(df)} record(s) and the audit log?")
        if st.button("Yes, clear everything", type="primary", width="stretch"):
            forget()
            storage.clear(DB)
            st.toast("Database cleared.")
            st.rerun()

    approved_df = df[df["reviewed"] == 1].drop(columns=["flags_json", "evidence_json", "field_checks_json",
                                                         "Review", "Automated checks"], errors="ignore")
    e1, e2 = st.columns(2)
    e1.download_button(f"Export approved records ({len(approved_df)}) · CSV", approved_df.to_csv(index=False),
                       file_name="approved_assets.csv", mime="text/csv", width="stretch",
                       disabled=approved_df.empty, on_click="ignore")
    with e2.popover("Audit log", width="stretch"):
        log = storage.load_edits(DB)
        if log.empty:
            st.caption("No analyst changes yet.")
        else:
            st.dataframe(log.rename(columns={"edited_at": "Time (UTC)", "asset_name": "Asset", "method": "Extractor",
                                             "field": "Field", "old_value": "Before", "new_value": "After"}),
                         hide_index=True, width="stretch")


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

st.page_link("app_pages/full.py", label="Full version (all tabs, CSV import) →")
