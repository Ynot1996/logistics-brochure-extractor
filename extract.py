"""PDF -> text -> AssetExtraction.

Two extractors share one output contract:
  * `extract_with_claude`  - Claude API + Pydantic structured output (main path)
  * `extract_with_rules`   - regex heuristics; offline fallback / baseline to compare against
"""
import base64
import hashlib
import os
import re
from pathlib import Path
from typing import Union

import pdfplumber

from schema import AssetExtraction, Evidence, TenancyLine

DEFAULT_MODEL = os.getenv("CLAUDE_MODEL", "claude-opus-5-5")


# ------------------------------------------------------------------ PDF text
def pdf_to_text(source: Union[str, Path, bytes]) -> str:
    import io
    fh = io.BytesIO(source) if isinstance(source, (bytes, bytearray)) else source
    pages = []
    with pdfplumber.open(fh) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            pages.append(f"--- page {i} ---\n{page.extract_text() or ''}")
    text = "\n".join(pages)
    # pdfplumber renders some bullet glyphs as "(cid:127)"; normalise them.
    return re.sub(r"\(cid:\d+\)", "•", text)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ Claude
SYSTEM_PROMPT = """You are a data analyst at a pan-European logistics real estate investor.
You turn agents' sales brochures into structured data for the investment database.

Rules:
- Extract only what the document states. If a value is not stated, return null (or an empty list). Never guess.
- Keep numbers in the unit and currency the document uses; do not convert. Conversion happens downstream.
- passing_rent_amount is the current contracted rent, with rent_period saying whether it is per year, quarter or month. Asking price, price guidance, ERV or "rent on request" are NOT passing rent.
- If the document gives occupancy instead of vacancy, vacancy = 100 - occupancy.
- For every non-null field add one evidence item with a short quote copied character-for-character from the document.
- If the document contradicts itself (e.g. two different areas), pick the figure in the most formal place
  (schedule/table > headline > marketing copy) and describe the conflict in notes.
- asking_price is the quoted price for the asset (e.g. "offers in excess of £29.55m" -> 29550000, price_basis
  "offers in excess of"). stated_niy_pct is the yield as printed; never compute it yourself.
- If there is a tenancy schedule table, copy its rows into tenancy_schedule (including vacant rows).
- Text may come from a multi-column layout, so sentences can be interleaved with table rows. Read carefully."""


MIN_TEXT_CHARS = 200  # below this the PDF is treated as scanned / image-only


def has_text_layer(text: str) -> bool:
    body = re.sub(r"--- page \d+ ---", "", text)
    return len(re.sub(r"\s", "", body)) >= MIN_TEXT_CHARS


def build_user_content(text: str, file_name: str, pdf_bytes: bytes | None = None) -> list[dict]:
    """Text layer if the PDF has one; otherwise send the PDF itself so Claude reads the page images."""
    ask = {"type": "text", "text": "Extract the asset data from this brochure."}
    if pdf_bytes is not None and not has_text_layer(text):
        return [{"type": "document", "title": file_name,
                 "source": {"type": "base64", "media_type": "application/pdf",
                            "data": base64.standard_b64encode(pdf_bytes).decode()}}, ask]
    return [{"type": "text", "text": f'<document filename="{file_name}">\n{text}\n</document>'}, ask]


def extract_with_claude(text: str, file_name: str, api_key: str | None = None,
                        model: str = DEFAULT_MODEL, pdf_bytes: bytes | None = None) -> AssetExtraction:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    response = client.messages.parse(
        model=model,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": build_user_content(text, file_name, pdf_bytes)}],
        output_format=AssetExtraction,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("Claude declined to process this document.")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Response was cut off (max_tokens).")
    return response.parsed_output


# ------------------------------------------------------------------ Rule-based baseline
NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
AREA_RE = re.compile(NUM + r"\s*(sq\.?\s?ft|sqft|square feet|sq\.?\s?m|sqm|m²|m2)", re.I)
UK_POSTCODE = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?\s\d[A-Z]{2})\b")
NL_POSTCODE = re.compile(r"\b(\d{4}\s[A-Z]{2})\s+([A-Z][a-z]+)")
EU_POSTCODE = re.compile(r"\b(\d{5})\s+([A-ZÀ-Ý][\wÀ-ÿ\-]+)")
RENT_RE = re.compile(r"(£|€|EUR|GBP)\s?([\d,]+(?:\.\d+)?)\s*(per annum|per year|pa\b|p\.a\.|per month|per quarter)", re.I)
PRICE_RE = re.compile(r"(offers in excess of|asking price|guide price|price)\s*:?\s*(£|€|EUR|GBP)\s?([\d,]+(?:\.\d+)?)\s*(m\b|million)?", re.I)
NIY_RE = re.compile(r"net initial yield (?:of )?(\d+(?:\.\d+)?)\s?%", re.I)
SCHEDULE_ROW = re.compile(r"^(?P<tenant>[A-Z][^\n]{2,60}?)\s+(?P<area>\d{1,3}(?:,\d{3})+)\s+(?P<rent>\d{1,3}(?:,\d{3})+|-)\s+(?:\d{4}|-)\s*$", re.M)
TENANT_RE = re.compile(r"\b([A-Z][\wÀ-ÿ&\.\-]*(?:\s[A-Z][\wÀ-ÿ&\.\-]*){0,4}\s(?:Ltd|Limited|plc|SAS|SA|S\.A\.|GmbH|BV|B\.V\.|NV|AB|Sp\. z o\.o\.))(?=[\s,.;)]|$)")
ESG_RE = re.compile(r"(BREEAM[\w\s\-]*?['‘’\"]?(Outstanding|Excellent|Very Good|Good|Pass)['’\"]?|EPC rating [A-G]\+?|DGNB \w+|LEED \w+)", re.I)


def to_float(s: str) -> float:
    return float(re.sub(r"[,\s]", "", s))


def unit_of(u: str) -> str:
    return "sqft" if re.search(r"ft|feet", u, re.I) else "sqm"


def extract_with_rules(text: str, file_name: str = "") -> AssetExtraction:
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("--- page")]
    ev: list[Evidence] = []
    out = AssetExtraction()

    # Asset name: first heading-like line(s), skipping "FOR SALE" style tags.
    head = [l for l in lines[:4] if "FOR SALE" not in l.upper()]
    if head and head[0].isupper() and len(head) > 1 and head[1].isupper():
        out.asset_name = f"{head[0]} {head[1]}".title()
    elif head:
        out.asset_name = head[0]

    if m := UK_POSTCODE.search(text):
        out.postcode, out.country = m.group(1), "United Kingdom"
        line = next(l for l in lines if m.group(1) in l)
        parts = [p.strip() for p in line.split(",")]
        idx = next(i for i, p in enumerate(parts) if m.group(1) in p)
        if idx >= 1:
            out.city = parts[idx - 1]
        ev.append(Evidence(field="postcode", quote=line))
    elif m := NL_POSTCODE.search(text):
        out.postcode, out.city, out.country = m.group(1), m.group(2), "Netherlands"
        ev.append(Evidence(field="postcode", quote=m.group(0)))
    elif m := EU_POSTCODE.search(text):
        out.postcode, out.city = m.group(1), m.group(2)
        ev.append(Evidence(field="postcode", quote=m.group(0)))

    # Area: prefer a figure near "total / GIA / lettable".
    best = None
    for m in AREA_RE.finditer(text):
        ctx = text[max(0, m.start() - 60): m.end() + 15].lower()
        score = sum(k in ctx for k in ("total", "gia", "lettable", "gla"))
        if best is None or score > best[0]:
            best = (score, m)
    if best:
        m = best[1]
        out.total_area_value, out.total_area_unit = to_float(m.group(1)), unit_of(m.group(2))
        ev.append(Evidence(field="total_area", quote=m.group(0)))

    if m := RENT_RE.search(text):
        out.passing_rent_amount = to_float(m.group(2))
        period = m.group(3).lower()
        out.rent_period = "month" if "month" in period else "quarter" if "quarter" in period else "year"
        out.rent_currency = "GBP" if m.group(1) in ("£", "GBP") else "EUR"
        ev.append(Evidence(field="passing_rent", quote=m.group(0)))

    if m := PRICE_RE.search(text):
        mult = 1_000_000 if m.group(4) else 1
        out.asking_price = to_float(m.group(3)) * mult
        out.price_currency = "GBP" if m.group(2) in ("£", "GBP") else "EUR"
        basis = m.group(1).lower()
        out.price_basis = basis if basis != "price" else "asking price"
        ev.append(Evidence(field="asking_price", quote=m.group(0)))
    elif re.search(r"price (?:on|upon) (?:application|request)", text, re.I):
        out.price_basis = "price on application"
    if m := NIY_RE.search(text):
        out.stated_niy_pct = float(m.group(1))
        ev.append(Evidence(field="stated_niy", quote=m.group(0)))

    if m := re.search(r"(\d+(?:\.\d+)?)\s?%\s*(vacant|occupied|let)\b", text, re.I):
        pct = float(m.group(1))
        out.vacancy_rate_pct = pct if m.group(2).lower() == "vacant" else 100 - pct
        ev.append(Evidence(field="vacancy", quote=m.group(0)))

    seen = []
    for m in TENANT_RE.finditer(text):
        name = re.sub(r"^(Let|Tenant|to)\s+", "", m.group(1)).strip()
        if name not in seen:
            seen.append(name)
    out.main_tenants = seen[:5]

    out.tenancy_schedule = [
        TenancyLine(tenant=m["tenant"].strip(), area_value=to_float(m["area"]),
                    annual_rent=None if m["rent"] == "-" else to_float(m["rent"]))
        for m in SCHEDULE_ROW.finditer(text) if not m["tenant"].lower().startswith("total")
    ]

    esg = [m.group(0).strip() for m in ESG_RE.finditer(text)]
    if esg:
        out.esg_rating = "; ".join(dict.fromkeys(esg))
        ev.append(Evidence(field="esg_rating", quote=esg[0]))

    out.evidence = ev
    out.notes = ["Rule-based extraction: brittle baseline, use for comparison only."]
    return out
