"""Error-injection test of the validator: does it catch the mistakes an extractor really makes?

Start from extractions that are known to be fully correct (they score 100 % on the golden set), inject one
realistic error at a time, and check that the record is sent to review with a flag on the right field.
A validator that never fires looks the same as one that works, so this measures it directly.

    python robustness.py            # prints a markdown table
"""
from pathlib import Path
from typing import Callable

from extract import extract_with_rules, pdf_to_text, sha256
from schema import AssetExtraction, Evidence
from validate import validate

ROOT = Path(__file__).parent
BASE_DOCS = ["01_Corby_Link_Logistics_Centre.pdf", "04_Venlo_Trade_Port_West_DC3.pdf"]


def _set(**kw) -> Callable[[AssetExtraction], AssetExtraction]:
    return lambda ex: ex.model_copy(update=kw)


def _scale(field: str, k: float) -> Callable[[AssetExtraction], AssetExtraction]:
    return lambda ex: ex.model_copy(update={field: getattr(ex, field) * k})


def _swap_digits(field: str) -> Callable[[AssetExtraction], AssetExtraction]:
    def f(ex):
        s = str(int(getattr(ex, field)))
        return ex.model_copy(update={field: float(s[0] + s[2] + s[1] + s[3:])})
    return f


def _fake_quote(ex: AssetExtraction) -> AssetExtraction:
    ev = [e if e.field != "passing_rent" else Evidence(field="passing_rent", quote="rent of 3,950,000 per annum")
          for e in ex.evidence]
    return ex.model_copy(update={"evidence": ev, "passing_rent_amount": 3_950_000.0})


# (error, realistic cause, mutation, fields where a flag is expected)
MUTATIONS = [
    ("Area off by 10 %", "typo / wrong figure picked", _scale("total_area_value", 1.10), {"area_sqm", "area"}),
    ("Area unit swapped", "sq ft read as sqm", lambda ex: ex.model_copy(update={
        "total_area_unit": "sqm" if ex.total_area_unit == "sqft" else "sqft"}), {"area", "passing_rent", "asking_price"}),
    ("Rent digits transposed", "OCR / transcription", _swap_digits("passing_rent_amount"),
     {"passing_rent_annual", "stated_niy"}),
    ("Monthly rent read as annual", "rent period confusion", _set(rent_period="month"), {"passing_rent", "stated_niy"}),
    ("Rent in wrong currency", "£ read as €", lambda ex: ex.model_copy(update={
        "rent_currency": "EUR" if ex.rent_currency == "GBP" else "GBP"}), {"passing_rent_annual", "asking_price"}),
    ("Price missing 'million'", "'£41.5m' read as 41.5", lambda ex: ex.model_copy(update={
        "asking_price": ex.asking_price / 1e6}), {"asking_price", "stated_niy"}),
    ("Yield mis-read", "5.15 % -> 6.15 %", lambda ex: ex.model_copy(update={
        "stated_niy_pct": (ex.stated_niy_pct or 5.0) + 1.0}), {"stated_niy_pct", "stated_niy"}),
    ("Occupancy taken as vacancy", "100 % let -> 100 % vacant", _set(vacancy_rate_pct=100.0),
     {"vacancy", "vacancy_rate_pct"}),
    ("Impossible vacancy", "120 %", _set(vacancy_rate_pct=120.0), {"vacancy", "vacancy_rate_pct"}),
    ("Hallucinated tenant", "plausible name not in the PDF", lambda ex: ex.model_copy(update={
        "main_tenants": ex.main_tenants + ["Amazon EU Sarl"]}), {"main_tenants"}),
    ("Hallucinated asset name", "name not in the PDF", _set(asset_name="Midlands Gateway Park"), {"asset_name"}),
    ("Wrong city", "neighbouring town", _set(city="Kettering"), {"city"}),
    ("Wrong postcode", "valid format, wrong code", _set(postcode="AB12 3CD"), {"postcode"}),
    ("Fabricated evidence quote", "LLM invents its source", _fake_quote, {"passing_rent", "passing_rent_annual"}),
    ("Value dropped", "field silently missed", _set(passing_rent_amount=None), {"passing_rent_annual"}),
    ("Wrong figure from the PDF", "office area taken as total", lambda ex: ex.model_copy(update={
        "total_area_value": ex.total_area_value * 0.06}), {"area", "area_sqm", "passing_rent", "asking_price"}),
    ("Tenant dropped", "only tenant missed", _set(main_tenants=[]), {"main_tenants"}),
]


def run() -> list[dict]:
    rows = []
    for doc in BASE_DOCS:
        data = (ROOT / "sample_pdfs" / doc).read_bytes()
        text = pdf_to_text(data)
        base = extract_with_rules(text, doc)
        clean = validate(base, text, file_name=doc, file_sha256=sha256(data), method="rules")
        assert clean.status == "OK", f"base extraction of {doc} must be clean"
        for name, cause, mutate, expect in MUTATIONS:
            try:
                ex = mutate(base)
            except (TypeError, ValueError):  # mutation not applicable to this document
                continue
            rec = validate(ex, text, file_name=doc, file_sha256=sha256(data), method="rules")
            bad = [f for f in rec.flags if f.severity in ("error", "warning")]
            fired = {f.field for f in bad}
            # same check with the source-grounding layer switched off, to show what it adds
            fired_wo = {f.field for f in bad if not f.message.startswith("Source check")}
            rows.append({"doc": doc, "error": name, "cause": cause, "caught": bool(fired & expect),
                         "caught_without_grounding": bool(fired_wo & expect), "flags": sorted(fired)})
    return rows


def report(rows: list[dict]) -> str:
    caught = sum(r["caught"] for r in rows)
    by_err: dict[str, list[dict]] = {}
    for r in rows:
        by_err.setdefault(r["error"], []).append(r)
    wo = sum(r["caught_without_grounding"] for r in rows)
    lines = [f"**Validator catches {caught}/{len(rows)} injected errors** "
             f"({len(by_err)} error types x {len(BASE_DOCS)} clean brochures). "
             f"Without the source-grounding layer it would catch {wo}/{len(rows)}.", "",
             "| Injected error | Realistic cause | Caught | Without grounding | Flagged fields |",
             "|---|---|---|---|---|"]
    for name, rs in by_err.items():
        ok = sum(r["caught"] for r in rs)
        ok_wo = sum(r["caught_without_grounding"] for r in rs)
        flags = sorted({f for r in rs for f in r["flags"]})
        lines.append(f"| {name} | {rs[0]['cause']} | {'✅' if ok == len(rs) else '❌'} {ok}/{len(rs)} | "
                     f"{ok_wo}/{len(rs)} | {', '.join(f'`{f}`' for f in flags)} |")
    return "\n".join(lines)


if __name__ == "__main__":
    print(report(run()))
