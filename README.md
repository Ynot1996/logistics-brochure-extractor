# Logistics Brochure Extractor

Turns agents' sales brochures (PDF) for European logistics warehouses into a clean, validated investment
database. Built as a weekend-sized prototype of the "unstructured documents -> structured data" workflow.

**Live demo: https://logistics-brochure-extractor-n9em5e6c9es3aoffmes2gx.streamlit.app** (works without an API key
in rule-based mode: choose a brochure, click *Extract and check*, review the worksheet, approve; the full version with all tabs is linked at the bottom)

![Extract view](docs/screenshot_extract.png)

## What it does

```
PDF ──► pdfplumber text ──► Claude (Pydantic structured output) ──► Python validation ──► SQLite ──► Streamlit review ──► CSV
                       └──► rule-based regex baseline (offline) ──┘
```

| Step | File | Detail |
|---|---|---|
| 1. Parse | `extract.py` | `pdfplumber` text per page, cleans glyph artefacts such as `(cid:127)` bullets. Scanned / image-only PDFs (no text layer) are sent to Claude as a PDF document block instead |
| 2. Extract | `extract.py` | Claude returns an `AssetExtraction` Pydantic object: values **as stated** plus a verbatim evidence quote for each field |
| 3. Validate | `validate.py` | Deterministic Python, never the LLM (see below) |
| 4. Store | `storage.py` | SQLite, one row per (file hash, method); re-processing a file updates it instead of duplicating it |
| 5. Review | `app_pages/demo.py`, `app_pages/full.py` | Analyst edits values and ticks *reviewed*; CSV export; rent/sqm chart; list of open flags; side-by-side Claude vs rules comparison and the golden-set accuracy report |

Extracted fields: asset name, city, postcode, country, total area (normalised to **both sqm and sq ft**),
passing rent (+ EUR equivalent and EUR/sqm on let area), vacancy %, main tenants, ESG rating, **asking price**
(with its basis, e.g. "offers in excess of" or "price on application", and EUR/sqm capital value) and the
**stated net initial yield**.

## How data correctness is ensured

An extracted figure is only useful to an investment team if it can be trusted, so correctness is designed in at
five layers and **measured**, not assumed:

| Layer | What it does | Where |
|---|---|---|
| 1. Typed schema | Claude must return a Pydantic object: values *as stated* (unit, currency, rent period kept), plus a verbatim quote per field. No free text, no conversions inside the LLM | `schema.py` |
| 2. Source grounding | Every number must appear in its evidence quote (or the PDF text), every name (asset, city, postcode, tenant) must appear in the PDF, and the currency in the quote must match. Number formats such as `1.234,5`, `2 041 200` and `£41.5m` are parsed. Each field gets a status: verified / derived / mismatch / missing / manual | `verify.py` |
| 3. Business rules | Unit conversion, plausibility ranges, tenancy schedule must add up to the headline area and rent, NIY recalculated from rent and price, postcode formats, missing fields | `validate.py` |
| 4. Measured accuracy | Hand-labelled golden set scored field by field (`evaluate.py`), and an **error-injection test** (`robustness.py`) that corrupts known-correct extractions in 17 realistic ways and checks the right field is flagged: **34/34 caught** (26/34 without layer 2). Both run in CI and fail the build on regression | `evaluate.py`, `robustness.py`, `tests/` |
| 5. Human review | A record is `OK` only with zero warnings; otherwise *Needs review*. `storage.save_review` writes analyst corrections to an `edits` audit table (old value, new value, UTC time) | `storage.py` |

The app is one review worksheet: each field shows the extracted value, the PDF quote, the automated check and a
status (*Verified* automatically, or *Needs review* until the analyst confirms or corrects it). A record can only be
approved when nothing is left to check; the database shows *Approved* / *Pending review*, approved records carry the
corrected values, and only approved records are exported. The full version with all tabs (batch extraction, database review, data quality, CSV import of existing records) is `app_pages/full.py`, at the fixed URL [`/full`](https://logistics-brochure-extractor-n9em5e6c9es3aoffmes2gx.streamlit.app/full). Records can be deleted one by one or cleared in one click. "How do we know the numbers are right?" shows the
error-injection and golden-set results. Full latest report: [`docs/eval_report.md`](docs/eval_report.md).

### Validation checks (`validate.py`)

1. **Units**: area converted sqm <-> sq ft (1 sqm = 10.76391 sq ft); the reported unit is kept for audit.
2. **Cross-check against the raw text**: every headline area figure in the PDF is re-parsed independently of the LLM;
   disagreement > 3 % raises a warning (the Duisburg brochure says 215,000 sq ft *and* 18,600 m², a 7 % gap).
3. **Plausibility ranges**: area 1,000-400,000 sqm; rent EUR 25-200 / sqm / yr on let area.
4. **Logic**: vacancy within 0-100; part-let asset with no tenants; 100 % vacant with tenants; undisclosed tenants.
5. **Postcode format** by country (UK, FR, DE, NL, PL, ...).
6. **Missing values** flagged per field, with a completeness score.
7. **Rent period**: rent quoted per month or quarter (common in Poland and parts of CEE) is annualised and the
   original period is kept for audit.
8. **Tenancy schedule reconciliation**: when a brochure has a tenancy table, its rows must add up to the headline
   total area and passing rent (2 % tolerance), the vacant rows must match the stated vacancy, and every tenant in
   the table must appear in the tenant list. This catches a row that was dropped or mis-read.
9. **Price and yield**: the net initial yield is recalculated from rent and price,
   `NIY = rent / (price x (1 + purchaser's costs))`, with a per-country costs assumption (UK 6.8 %, NL 10.5 %, ...).
   A gap of more than 0.15 percentage points against the brochure's stated NIY is flagged, as are implausible
   capital values (e.g. "£29.55m" read as 29.55). On a real JLL brochure (rent £1,655,940, offers over £29.55m)
   the recalculated 5.25 % matches the stated 5.25 %.
10. **Hallucination guard**: each evidence quote from the LLM must actually appear in the PDF text.
   For scanned PDFs there is no text to check against, so the record is always sent to review.
11. **Source grounding** (`verify.py`): each extracted value must be found *inside* its quote or the text, so a
   correct quote with a mis-typed number, or a plausible tenant name that is not in the brochure, is still caught.

A record is `OK` only with zero errors/warnings; otherwise `Needs review`.

### Sample data

`generate_brochures.py` creates five **fictional** brochures with deliberately different layouts:

| File | Layout | Traps |
|---|---|---|
| 01 Corby (UK) | Bullet summary + tables | sq ft, GBP, office area that must not be taken as total |
| 02 Lyon (FR) | Two-column, tenancy schedule | Columns interleave in extracted text; occupancy given instead of vacancy; price "on application" is not rent |
| 03 Duisburg (DE) | Marketing teaser | Conflicting areas, rent "upon request", no ESG rating, tenant under NDA |
| 04 Venlo (NL) | Key-facts table | Passing rent, ERV and asking price side by side (only one is the rent); sqm and sq ft that *agree*, so no false alarm |
| 05 Łódź (PL) | **Scanned**: image-only PDF, no text layer | Rent quoted **per month**; the rule-based extractor cannot read it at all |

The rule-based baseline gets Corby right but silently misses the second Lyon tenant and the Duisburg vacancy,
which is the point: regex is brittle across layouts, the LLM handles layout, Python handles trust.

## Accuracy (golden set)

`golden/expected.json` holds hand-labelled answers for the five brochures. `evaluate.py` scores each field
(numbers within 1 %, null only when the truth is null, tenant lists must match exactly) and prints a table per method.
Latest offline run (`docs/eval_report.md`):

| Field | rules |
|---|---|
| asking price, stated NIY | 5/5 each |
| asset_name, postcode, rent, currency, ESG | 4/5 each |
| city, area, vacancy | 3/5 each |
| country, tenants | 2/5 each |
| **Overall** | **72%** (only the null fields "right" on the scanned Łódź brochure) |

With `ANTHROPIC_API_KEY` set, `python evaluate.py` adds a `claude` column next to it.

## Tests and CI

`pytest` (37 tests) covers source grounding (number formats, currency, hallucinated names), the error-injection
gate (every injected error must be caught), the review audit trail, the validation rules, rent annualisation, tenancy-schedule reconciliation,
price/yield reconciliation, scanned-PDF routing, SQLite upsert/review and schema migration, and a regression check on the rule-based baseline. GitHub Actions runs the tests, the offline eval and the error-injection report on every push (no API key needed).

## Run it

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...        # optional: without it, use the rule-based mode
streamlit run app.py                       # UI -> click "Use 5 sample brochures"

python pipeline.py sample_pdfs/            # batch / CLI mode, writes assets.db + assets_export.csv
python pipeline.py sample_pdfs/ --rules    # offline mode
python generate_brochures.py               # regenerate the sample PDFs
python evaluate.py                         # field-level accuracy vs golden set (rules, + Claude if key set)
python robustness.py                       # error-injection test of the validator
python -m pytest -q                        # tests
```

Model defaults to `claude-opus-5-5` (override with `CLAUDE_MODEL`). Effort is set to `low`; one brochure is about
3k input tokens.

## Deploy (Streamlit Community Cloud)

1. At [share.streamlit.io](https://share.streamlit.io) sign in with GitHub, click **Create app**, pick this repo,
   branch `main`, main file `app.py` (Advanced settings: Python 3.12).
2. Optional: in **Advanced settings → Secrets** add `ANTHROPIC_API_KEY = "sk-ant-..."` to enable the Claude
   method. Without it the app runs the offline rule-based extractor, so the demo never breaks.
3. To make the app viewable without a login: app **Share** settings → make it public.

Hosted behaviour: the server-side key is never sent to the browser, Claude runs are capped at 15 per visit, and
each visitor gets a private temporary SQLite database (set `PUBLIC_DEMO=1` to force this elsewhere).
Theme and upload limit live in `.streamlit/config.toml`.

## Design decisions

- **LLM extracts, code computes.** The model returns numbers in the document's own unit and currency; conversions,
  FX and derived metrics are deterministic and testable.
- **Evidence for every value**, so a reviewer can verify a number in seconds and the system can detect invented quotes.
- **Typed schema** (Pydantic + structured output) means the database never receives malformed JSON.
- **Human in the loop**: flags route records to review instead of silently entering the warehouse.

## Next steps

- Live FX table with as-of dates; currency of record per fund.
- Grow the golden set with real (anonymised) brochures and track Claude accuracy over time in CI.
- Load into the firm's data warehouse (Postgres/Snowflake) and schedule inbox ingestion.
- Entity resolution: match tenants and assets against CRM records.
