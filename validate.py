"""Deterministic normalisation + validation. The LLM extracts; Python checks.

Every check produces a Flag so a reviewer sees *why* a record needs attention.
"""
import re
from datetime import datetime, timezone

from extract import has_text_layer
from verify import check_fields
from schema import AssetExtraction, AssetRecord, Flag

SQFT_PER_SQM = 10.763910  # exact: 1 m = 3.28084 ft
# Demo FX rates (EUR per 1 unit). In production pull from a rates table with an as-of date.
FX_TO_EUR = {"EUR": 1.0, "GBP": 1.17, "PLN": 0.23, "SEK": 0.088, "DKK": 0.134, "CZK": 0.040, "CHF": 1.06}

# Plausibility ranges for European big-box / last-mile logistics
AREA_SQM_RANGE = (1_000, 400_000)
RENT_EUR_SQM_RANGE = (25, 200)          # EUR / sqm / year
AREA_CONFLICT_TOL = 0.03                # 3 %
RECON_TOL = 0.02                        # 2 % tolerance when reconciling schedule totals
PERIODS_PER_YEAR = {"year": 1, "quarter": 4, "month": 12}

# Typical purchaser's costs (transfer tax + fees) used to turn a price into a net initial yield:
# NIY = annual rent / (price x (1 + costs)). Demo values; in production keep a dated table per country.
PURCHASER_COSTS = {"United Kingdom": 0.068, "France": 0.075, "Germany": 0.070, "Netherlands": 0.105,
                   "Poland": 0.025, "Spain": 0.075, "Italy": 0.040, "Belgium": 0.125}
DEFAULT_PURCHASER_COSTS = 0.065
NIY_TOL_PP = 0.15                       # stated vs calculated yield, percentage points
NIY_RANGE = (2.5, 12.0)                 # plausible logistics NIY, %
PRICE_EUR_SQM_RANGE = (300, 6_000)      # plausible capital value, EUR / sqm

POSTCODE_PATTERNS = {
    "United Kingdom": r"^[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}$",
    "France": r"^\d{5}$", "Germany": r"^\d{5}$", "Spain": r"^\d{5}$", "Italy": r"^\d{5}$",
    "Netherlands": r"^\d{4} ?[A-Z]{2}$", "Poland": r"^\d{2}-\d{3}$", "Belgium": r"^\d{4}$",
}

CORE_FIELDS = ["asset_name", "city", "postcode", "area_sqm", "passing_rent_annual",
               "vacancy_rate_pct", "main_tenants", "esg_rating"]

AREA_MENTION = re.compile(r"(\d{1,3}(?:,\d{3})+|\d{4,})\s*(sq\.?\s?ft|sqft|square feet|sq\.?\s?m|sqm|m²|m2)", re.I)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def to_sqm(value: float, unit: str) -> float:
    return value / SQFT_PER_SQM if unit == "sqft" else value


def area_mentions_sqm(text: str) -> list[tuple[str, float, str]]:
    """Every area figure in the raw text, converted to sqm (independent of the LLM), with context."""
    found = []
    for m in AREA_MENTION.finditer(text):
        v = float(m.group(1).replace(",", ""))
        unit = "sqft" if re.search(r"ft|feet", m.group(2), re.I) else "sqm"
        ctx = text[max(0, m.start() - 40): m.end() + 40].lower()
        found.append((m.group(0), to_sqm(v, unit), ctx))
    return found


def check_price_and_yield(ex: AssetExtraction, rec: AssetRecord, add) -> None:
    rec.asking_price, rec.price_currency = ex.asking_price, ex.price_currency
    rec.price_basis, rec.stated_niy_pct = ex.price_basis, ex.stated_niy_pct

    if ex.asking_price is None:
        if ex.price_basis == "price on application":
            add("asking_price", "info", "Price on application: no figure in the brochure.")
        else:
            add("asking_price", "warning", "No asking price found.")
    elif not ex.price_currency:
        add("asking_price", "error", "Price found but currency unknown.")
    else:
        rec.asking_price_eur = round(ex.asking_price * FX_TO_EUR[ex.price_currency], 0)
        if rec.area_sqm:
            rec.price_eur_per_sqm = round(rec.asking_price_eur / rec.area_sqm, 0)
            lo, hi = PRICE_EUR_SQM_RANGE
            if not lo <= rec.price_eur_per_sqm <= hi:
                add("asking_price", "warning", f"Capital value EUR {rec.price_eur_per_sqm:,.0f}/sqm is outside "
                                               f"the typical range EUR {lo:,}-{hi:,}.")

    if ex.asking_price and rec.passing_rent_annual and ex.price_currency and rec.rent_currency:
        if ex.price_currency != rec.rent_currency:
            add("asking_price", "warning", "Rent and price are in different currencies; yield not calculated.")
        else:
            costs = PURCHASER_COSTS.get(rec.country or "", DEFAULT_PURCHASER_COSTS)
            niy = 100 * rec.passing_rent_annual / (ex.asking_price * (1 + costs))
            rec.calculated_niy_pct = round(niy, 2)
            if ex.stated_niy_pct is not None:
                gap = niy - ex.stated_niy_pct
                if abs(gap) > NIY_TOL_PP:
                    add("stated_niy", "warning", f"Stated NIY {ex.stated_niy_pct:.2f}% but rent / (price x "
                                                 f"{1 + costs:.3f}) gives {niy:.2f}% ({gap:+.2f} pp). "
                                                 "Check rent, price or the purchaser's costs assumption.")
                else:
                    add("stated_niy", "info", f"Stated NIY {ex.stated_niy_pct:.2f}% reconciles with rent and price "
                                              f"({niy:.2f}% at {costs:.1%} purchaser's costs).")
            else:
                add("stated_niy", "info", f"No yield stated; calculated NIY {niy:.2f}% at {costs:.1%} "
                                          "purchaser's costs.")
            lo, hi = NIY_RANGE
            if not lo <= niy <= hi:
                add("stated_niy", "warning", f"Calculated NIY {niy:.2f}% is outside the plausible range {lo}-{hi}%.")


def reconcile_schedule(ex: AssetExtraction, add) -> None:
    """Totals in a tenancy schedule must agree with the headline area, rent and vacancy."""
    rows = ex.tenancy_schedule
    if not rows:
        return
    total_area = ex.total_area_value
    areas = [r.area_value for r in rows if r.area_value is not None]
    if total_area and areas:
        s = sum(areas)
        if abs(s - total_area) / total_area > RECON_TOL:
            add("tenancy_schedule", "warning", f"Schedule areas add up to {s:,.0f} but the total area is "
                                               f"{total_area:,.0f} ({(s - total_area) / total_area:+.1%}). "
                                               "A row may be missing or mis-read.")
        vacant = sum(r.area_value or 0 for r in rows if "vacant" in r.tenant.lower())
        if ex.vacancy_rate_pct is not None and abs(100 * vacant / total_area - ex.vacancy_rate_pct) > 1.0:
            add("vacancy", "warning", f"Vacant rows in the schedule are {100 * vacant / total_area:.1f}% of the area, "
                                      f"but stated vacancy is {ex.vacancy_rate_pct:.1f}%.")
    rents = [r.annual_rent for r in rows if r.annual_rent is not None]
    if rents and ex.passing_rent_amount and (ex.rent_period or "year") == "year":
        s = sum(rents)
        if abs(s - ex.passing_rent_amount) / ex.passing_rent_amount > RECON_TOL:
            add("tenancy_schedule", "warning", f"Schedule rents add up to {s:,.0f} but passing rent is "
                                               f"{ex.passing_rent_amount:,.0f}.")
    named = [r.tenant for r in rows if "vacant" not in r.tenant.lower()]
    missing = [t for t in named if not any(_norm(t) in _norm(m) or _norm(m) in _norm(t) for m in ex.main_tenants)]
    if missing:
        add("main_tenants", "warning", f"In the tenancy schedule but not in main tenants: {', '.join(missing)}.")


def validate(ex: AssetExtraction, raw_text: str, *, file_name: str, file_sha256: str,
             method: str, model: str | None = None) -> AssetRecord:
    flags: list[Flag] = []
    add = lambda f, s, m: flags.append(Flag(field=f, severity=s, message=m))

    rec = AssetRecord(
        file_name=file_name, file_sha256=file_sha256, method=method, model=model,
        extracted_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        asset_name=ex.asset_name, city=ex.city, postcode=(ex.postcode or None), country=ex.country,
        rent_currency=ex.rent_currency, rent_period_reported=ex.rent_period,
        vacancy_rate_pct=ex.vacancy_rate_pct, main_tenants=ex.main_tenants, esg_rating=ex.esg_rating,
        evidence=ex.evidence, notes=ex.notes,
    )

    # 1. Units: normalise area to both sqm and sq ft ----------------------------------------
    if ex.total_area_value and ex.total_area_unit:
        sqm = to_sqm(ex.total_area_value, ex.total_area_unit)
        rec.area_sqm, rec.area_sqft = round(sqm, 1), round(sqm * SQFT_PER_SQM, 0)
        rec.area_unit_reported = ex.total_area_unit
        if ex.total_area_unit == "sqft":
            add("area", "info", f"Converted {ex.total_area_value:,.0f} sq ft -> {sqm:,.0f} sqm.")
        lo, hi = AREA_SQM_RANGE
        if not lo <= sqm <= hi:
            add("area", "warning", f"Area {sqm:,.0f} sqm is outside the expected range {lo:,}-{hi:,} sqm.")
        # Cross-check against every area figure in the raw text
        # only headline-style mentions ("total", "lettable", "c. ...") that are a similar size,
        # so component areas such as "offices 18,200 sq ft" are ignored
        mentions = [(q, v) for q, v, ctx in area_mentions_sqm(raw_text)
                    if v > 0.5 * sqm and re.search(r"total|gia|gla|lettable|offers|approx|c\.\s", ctx)]
        for quote, v in mentions:
            if abs(v - sqm) / sqm > AREA_CONFLICT_TOL:
                add("area", "warning", f"Document also says '{quote}' (= {v:,.0f} sqm), "
                                       f"{(v - sqm) / sqm:+.1%} vs the extracted total. Check which is correct.")
    elif ex.total_area_value and not ex.total_area_unit:
        add("area", "error", "Area value found but the unit is unknown.")

    # 2. Rent: annualise, FX to EUR and rent per sqm sanity check -----------------------------
    if ex.passing_rent_amount is not None:
        period = ex.rent_period or "year"
        if not ex.rent_period:
            add("passing_rent", "warning", "Rent period not stated; assumed per year.")
        rec.passing_rent_annual = round(ex.passing_rent_amount * PERIODS_PER_YEAR[period], 0)
        if period != "year":
            add("passing_rent", "info", f"Annualised rent quoted per {period}: {ex.passing_rent_amount:,.0f} x "
                                        f"{PERIODS_PER_YEAR[period]} = {rec.passing_rent_annual:,.0f}.")
        if not ex.rent_currency:
            add("passing_rent", "error", "Rent found but currency unknown.")
        else:
            rate = FX_TO_EUR[ex.rent_currency]
            rec.passing_rent_eur = round(rec.passing_rent_annual * rate, 0)
            if ex.rent_currency != "EUR":
                add("passing_rent", "info", f"Converted {ex.rent_currency} to EUR at demo rate {rate}.")
            if rec.area_sqm:
                let_share = 1 - (ex.vacancy_rate_pct or 0) / 100
                per_sqm = rec.passing_rent_eur / (rec.area_sqm * let_share) if let_share > 0 else None
                if per_sqm:
                    rec.rent_eur_per_sqm = round(per_sqm, 2)
                    lo, hi = RENT_EUR_SQM_RANGE
                    if not lo <= per_sqm <= hi:
                        add("passing_rent", "warning", f"Rent of EUR {per_sqm:,.0f}/sqm/yr on let area is outside "
                                                       f"the typical logistics range EUR {lo}-{hi}.")

    # 2a. Price and yield: recompute NIY from rent and price, compare with the stated one --------
    check_price_and_yield(ex, rec, add)

    # 2b. Reconcile the tenancy schedule against the headline figures --------------------------
    reconcile_schedule(ex, add)

    # 3. Vacancy ------------------------------------------------------------------------------
    v = ex.vacancy_rate_pct
    if v is not None:
        if not 0 <= v <= 100:
            add("vacancy", "error", f"Vacancy {v}% is not between 0 and 100.")
        if v >= 100 and ex.main_tenants:
            add("vacancy", "warning", "Vacancy is 100% but tenants are listed.")
        if v < 100 and not ex.main_tenants:
            add("main_tenants", "warning", "Asset is (partly) let but no tenant was extracted.")
    if any(t.startswith("[") for t in ex.main_tenants):
        add("main_tenants", "info", "At least one tenant is undisclosed in the brochure.")

    # 4. Postcode format by country ---------------------------------------------------------
    if rec.postcode and rec.country in POSTCODE_PATTERNS:
        if not re.match(POSTCODE_PATTERNS[rec.country], rec.postcode.upper()):
            add("postcode", "warning", f"'{rec.postcode}' does not look like a valid {rec.country} postcode.")

    # 5. Missing values -----------------------------------------------------------------------
    present = 0
    for f in CORE_FIELDS:
        val = getattr(rec, f)
        if val in (None, "", []):
            sev = "error" if f in ("asset_name", "area_sqm") else "warning"
            add(f, sev, "Missing - not stated in the document or not extracted.")
        else:
            present += 1
    rec.completeness_pct = round(100 * present / len(CORE_FIELDS), 0)

    # 6. Hallucination guard: every evidence quote must exist in the source text ------------
    src = _norm(raw_text)
    scanned = not has_text_layer(raw_text)
    if scanned:
        add("evidence", "warning", "Scanned / image-only PDF: Claude read the page images, so evidence quotes "
                                   "cannot be checked against a text layer. Verify values manually.")
    for e in ([] if scanned else ex.evidence):
        q = _norm(e.quote)
        if q and q not in src:
            words = q.split()
            hit = sum(w in src for w in words) / max(len(words), 1)
            if hit < 0.9:
                add(e.field, "warning", f"Evidence quote not found in the PDF text: '{e.quote[:60]}'.")

    # 7. Source grounding: every value must be traceable to the document (verify.py) ---------
    rec.field_checks = check_fields(ex, raw_text, scanned, add)

    for n in ex.notes:
        if "rule-based" not in n.lower():
            add("model_note", "info", n)

    rec.flags = flags
    rec.status = "OK" if not any(f.severity in ("error", "warning") for f in flags) else "Needs review"
    return rec
