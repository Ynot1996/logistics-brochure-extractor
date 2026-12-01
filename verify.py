"""Source grounding: is every extracted value actually in the PDF?

`validate.py` checks that values are *plausible* and *consistent* with each other. This module checks that they
are *traceable*: each value is matched back to the document, independently of the extractor.

  * Numbers (area, rent, price, yield, vacancy) must appear in their evidence quote, or failing that somewhere
    in the PDF text. Number formats are parsed both ways (1,234.5 and 1.234,5), with m / k / bn multipliers,
    so "£41.5m" supports 41,500,000. Vacancy may be derived from occupancy (100 - 85 % occupied).
  * The currency symbol or code in the quote must match the extracted currency.
  * Names (asset, city, postcode, tenants) must appear in the PDF text, accent- and case-insensitive.

Each field gets a status the analyst can see:
  verified  value found in the document            derived   computed from a stated value (e.g. occupancy)
  mismatch  value NOT in the document: flagged      missing   not stated / not extracted
  manual    cannot be checked automatically (scanned PDF, inferred country)
"""
import re
import unicodedata

from schema import AssetExtraction, FieldCheck

NUM = re.compile(r"(?<![\d.,])(\d{1,3}(?:[,.  ' ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)"
                 r"(?:\s?(bn|billion|mn|million|m|k))?(?![a-z²\d])", re.I)
MULT = {"bn": 1e9, "billion": 1e9, "mn": 1e6, "million": 1e6, "m": 1e6, "k": 1e3}
CURRENCY_MARKS = {"GBP": ("£", "gbp"), "EUR": ("€", "eur"), "PLN": ("pln", "zł", "zl"), "SEK": ("sek",),
                  "DKK": ("dkk",), "CZK": ("czk", "kč"), "CHF": ("chf",)}

# extracted field -> substrings that identify its evidence item (the LLM may name fields slightly differently)
EVIDENCE_ALIASES = {"area_sqm": ("area",), "passing_rent_annual": ("rent",), "asking_price": ("price",),
                    "stated_niy_pct": ("niy", "yield"), "vacancy_rate_pct": ("vacan", "occup", "let")}


def fold(s: str) -> str:
    """Lower-case, strip accents, collapse punctuation and whitespace: 'Kühllogistik GmbH' -> 'kuhllogistik gmbh'."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _readings(token: str) -> set[float]:
    """All plausible numeric readings of a token, e.g. '18.600' -> {18600, 18.6}."""
    t = re.sub(r"[  ' ]", "", token)
    if "," in t and "." in t:
        dec = "," if t.rfind(",") > t.rfind(".") else "."
        thou = "." if dec == "," else ","
        return {float(t.replace(thou, "").replace(dec, "."))}
    for sep in (",", "."):
        if sep in t:
            parts = t.split(sep)
            out = set()
            if all(len(p) == 3 for p in parts[1:]):
                out.add(float(t.replace(sep, "")))          # thousands separator
            if len(parts) == 2:
                out.add(float(t.replace(sep, ".")))          # decimal separator
            return out
    return {float(t)}


def numbers_in(text: str, pct_only: bool = False) -> set[float]:
    found = set()
    for m in NUM.finditer(text):
        if pct_only and not re.match(r"\s?%", text[m.end():m.end() + 2]):
            continue
        mult = MULT.get((m.group(2) or "").lower(), 1)
        found |= {v * mult for v in _readings(m.group(1))}
    return found


def _match(value: float, candidates: set[float]) -> bool:
    return any(abs(c - value) <= max(0.005 * abs(value), 0.01) for c in candidates)


def _quotes(ex: AssetExtraction, field: str) -> list[str]:
    keys = EVIDENCE_ALIASES[field]
    return [e.quote for e in ex.evidence if any(k in e.field.lower() for k in keys)]


def _currencies_in(quote: str) -> set[str]:
    q = quote.lower()
    return {cur for cur, marks in CURRENCY_MARKS.items() if any(m in q for m in marks)}


def check_fields(ex: AssetExtraction, raw_text: str, scanned: bool, add) -> list[FieldCheck]:
    checks: list[FieldCheck] = []
    src = fold(raw_text)

    def put(field, status, detail="", source=""):
        checks.append(FieldCheck(field=field, status=status, detail=detail, source=source[:160]))

    # ---- numbers ---------------------------------------------------------------------------
    numeric = [
        ("area_sqm", ex.total_area_value, f"{ex.total_area_value:,.0f} {ex.total_area_unit or ''}".strip()
         if ex.total_area_value is not None else "", False, None),
        ("passing_rent_annual", ex.passing_rent_amount, f"{ex.passing_rent_amount:,.0f} per {ex.rent_period or 'year'}"
         if ex.passing_rent_amount is not None else "", False, ex.rent_currency),
        ("asking_price", ex.asking_price, f"{ex.asking_price:,.0f}" if ex.asking_price is not None else "", False,
         ex.price_currency),
        ("stated_niy_pct", ex.stated_niy_pct, f"{ex.stated_niy_pct}%" if ex.stated_niy_pct is not None else "", True,
         None),
        ("vacancy_rate_pct", ex.vacancy_rate_pct, f"{ex.vacancy_rate_pct:g}%" if ex.vacancy_rate_pct is not None else "",
         True, None),
    ]
    for field, value, shown, is_pct, currency in numeric:
        if value is None:
            put(field, "missing", "price on application" if field == "asking_price" and
                ex.price_basis == "price on application" else "not stated or not extracted")
            continue
        if scanned:
            put(field, "manual", f"{shown}: scanned PDF, no text layer to check against")
            continue
        quotes = _quotes(ex, field)
        hit = next((q for q in quotes if _match(value, numbers_in(q, is_pct))), None)
        if hit is None and field == "vacancy_rate_pct":
            hit = next((q for q in quotes if _match(100 - value, numbers_in(q, True))), None)
            if hit is not None:
                put(field, "derived", f"{shown} = 100 - occupancy", hit)
                continue
        if hit is None and not quotes and _match(value, numbers_in(raw_text, is_pct)):
            put(field, "verified", f"{shown} found in the PDF text (no evidence quote given)")
            continue
        if hit is None:
            where = f"its evidence quote '{quotes[0][:70]}'" if quotes else "the PDF text"
            if field == "vacancy_rate_pct" and not quotes and _match(100 - value, numbers_in(raw_text, True)):
                put(field, "derived", f"{shown} = 100 - occupancy found in the PDF text")
                continue
            put(field, "mismatch", f"{shown} does not appear in {where}", quotes[0] if quotes else "")
            add(field, "warning", f"Source check: {shown} does not appear in {where}. Possible mis-read or "
                                  "hallucinated value.")
            continue
        cur_in_quote = _currencies_in(hit)
        if currency and cur_in_quote and currency not in cur_in_quote:
            put(field, "mismatch", f"currency {currency} but the quote shows {'/'.join(sorted(cur_in_quote))}", hit)
            add(field, "warning", f"Source check: extracted currency {currency} but the quote "
                                  f"'{hit[:60]}' is in {'/'.join(sorted(cur_in_quote))}.")
            continue
        put(field, "verified", shown, hit)

    # ---- names -----------------------------------------------------------------------------
    named = [("asset_name", ex.asset_name), ("city", ex.city), ("postcode", ex.postcode)]
    named += [("main_tenants", t) for t in ex.main_tenants]
    for field, value in named:
        if not value:
            put(field, "missing", "not stated or not extracted")
        elif scanned:
            put(field, "manual", f"{value}: scanned PDF")
        elif field == "main_tenants" and value.startswith("["):
            put(field, "manual", f"{value}: tenant not named in the brochure")
        elif fold(value) and f" {fold(value)} " in f" {src} ":
            put(field, "verified", value)
        else:
            put(field, "mismatch", f"'{value}' does not appear in the PDF text")
            add(field, "warning", f"Source check: '{value}' does not appear in the PDF text. "
                                  "Possible hallucination or normalised name; confirm.")

    if ex.esg_rating and not scanned:
        words = [w for w in fold(ex.esg_rating).split() if len(w) > 1]
        share = sum(f" {w} " in f" {src} " for w in words) / max(len(words), 1)
        if share >= 0.8:
            put("esg_rating", "verified", ex.esg_rating)
        else:
            put("esg_rating", "mismatch", f"only {share:.0%} of '{ex.esg_rating}' appears in the PDF text")
            add("esg_rating", "warning", f"Source check: '{ex.esg_rating}' is not in the PDF text.")
    else:
        put("esg_rating", "manual" if ex.esg_rating else "missing", ex.esg_rating or "not stated")

    if ex.country:
        put("country", "verified" if f" {fold(ex.country)} " in f" {src} " else "derived",
            ex.country if f" {fold(ex.country)} " in f" {src} " else f"{ex.country}: inferred from address/postcode")
    return checks
