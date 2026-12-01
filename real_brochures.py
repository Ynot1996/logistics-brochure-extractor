"""Real, publicly marketed UK logistics brochures used as a live test.

The PDFs are NOT stored in this repository (third-party copyright). The app links to each agent's original public
URL and, on request, fetches the file on the server for one extraction, so it is analysed but never redistributed.

`reference` holds the headline figures as printed in each brochure (transcribed for checking, as-of the brochure
date). They are marketing claims from the vendor's agent, not verified facts, and some brochures are out of date.
"""
import urllib.request

MAX_BYTES = 25 * 1024 * 1024

BROCHURES = [
    {
        "id": "camberley",
        "title": "Unit 6, Watchmoor Park, Camberley",
        "agent": "JLL", "date": "Oct 2023",
        "url": "https://res.cloudinary.com/jll-global-cmg/image/upload/v1700042565/Prod/DealX/Doc/"
               "84598ce6-3eb8-40f3-8ddd-a63fc0306561.pdf",
        "reference": {"postcode": "GU15 3EX", "area_sqm": 84_690 / 10.76391, "passing_rent_annual": 790_000,
                      "rent_currency": "GBP", "asking_price": 16_500_000, "stated_niy_pct": 4.80,
                      "main_tenants": ["Safran Seats GB Limited"]},
        "why": "The stated 4.80% NIY assumes a rent review settling at £846,900; on the £790,000 passing rent the "
               "yield is lower. A good test of the NIY recalculation.",
    },
    {
        "id": "leicester",
        "title": "Unit 21 Grove Park, Enderby, Leicester",
        "agent": "MK2", "date": "Nov 2023",
        "url": "https://mk2.co.uk/wp-content/uploads/2023/11/Unit-21-Thorpe-Way-Leicester.pdf",
        "reference": {"postcode": "LE19 1SU", "area_sqm": 92_931 / 10.76391, "passing_rent_annual": 706_276,
                      "rent_currency": "GBP", "asking_price": 11_030_000, "stated_niy_pct": 6.00,
                      "main_tenants": ["White Stuff Limited"]},
        "why": "Stepped rent: £526,000 initially, topped up by the landlord to £706,276. The NIY is on the higher "
               "figure, so taking the first rent in the text gives a yield mismatch.",
    },
    {
        "id": "coventry",
        "title": "Unit 3, Progress Way, Coventry",
        "agent": "MK2", "date": "May 2025",
        "url": "https://mk2.co.uk/wp-content/uploads/2025/01/Unit-3-Progress-Way-Brochure-Live.pdf",
        "reference": {"postcode": "CV3 2NT", "area_sqm": 39_895 / 10.76391, "passing_rent_annual": 300_000,
                      "rent_currency": "GBP", "asking_price": 3_630_000, "stated_niy_pct": 7.75,
                      "main_tenants": ["HydroGarden Limited"]},
        "why": "Price reduced: the brochure says 'offers in excess of £3,630,000' but also 'Four Million Pounds' in "
               "words, an internal inconsistency a reviewer should catch.",
    },
]
BY_ID = {b["id"]: b for b in BROCHURES}


def fetch(brochure_id: str) -> bytes:
    """Download one of the listed brochures (only these URLs: the app never fetches arbitrary user URLs)."""
    b = BY_ID[brochure_id]
    req = urllib.request.Request(b["url"], headers={"User-Agent": "Mozilla/5.0 (brochure-extractor demo)"})
    with urllib.request.urlopen(req, timeout=25) as resp:
        data = resp.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("PDF is larger than 25 MB.")
    if not data.startswith(b"%PDF"):
        raise ValueError("The agent's server did not return a PDF (the link may have moved).")
    return data


def compare(rec, reference: dict) -> list[dict]:
    """Extracted value vs the figure printed in the brochure, field by field."""
    rows = []
    for field, exp in reference.items():
        got = getattr(rec, field)
        if field == "main_tenants":
            ok = any(exp[0].lower().split()[0] in t.lower() for t in got)
            got_s, exp_s = ", ".join(got) or "—", ", ".join(exp)
        elif isinstance(exp, (int, float)):
            ok = got is not None and abs(got - exp) <= 0.01 * abs(exp)
            fmt = "{:,.2f}" if field == "stated_niy_pct" else "{:,.0f}"
            got_s, exp_s = (fmt.format(got) if got is not None else "—"), fmt.format(exp)
        else:
            ok = bool(got) and got.replace(" ", "").upper() == str(exp).replace(" ", "").upper()
            got_s, exp_s = got or "—", exp
        rows.append({"": "✅" if ok else "❌", "field": field, "extracted": got_s, "in the brochure": exp_s})
    return rows
