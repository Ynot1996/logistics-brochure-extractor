"""Source grounding (verify.py) and the error-injection harness (robustness.py)."""
import pandas as pd

import robustness
import storage
from schema import AssetExtraction, Evidence
from validate import validate
from verify import numbers_in

TEXT = ("--- page 1 ---\nAcme Logistics Park, 69124 Lyon, France. Total lettable area of 42.850 m². "
        "Let to Transports Mercier SAS. Rent €2.041.200 per year. 85% occupied. Price €38,75m. "
        "BREEAM Excellent. ") * 3


def run(**kw):
    base = dict(asset_name="Acme Logistics Park", city="Lyon", postcode="69124", country="France",
                total_area_value=42850, total_area_unit="sqm", passing_rent_amount=2041200, rent_period="year",
                rent_currency="EUR", asking_price=38_750_000, price_currency="EUR", vacancy_rate_pct=15,
                main_tenants=["Transports Mercier SAS"], esg_rating="BREEAM Excellent",
                evidence=[Evidence(field="passing_rent", quote="Rent €2.041.200 per year")])
    base.update(kw)
    return validate(AssetExtraction(**base), TEXT, file_name="x.pdf", file_sha256="0", method="test")


def status(rec, field):
    return next(c.status for c in rec.field_checks if c.field == field)


def test_number_formats():
    assert {1234567.0} <= numbers_in("£1,234,567")
    assert 1234567.0 in numbers_in("1.234.567 EUR") and 2041200.0 in numbers_in("2 041 200 €")
    assert 41_500_000 in numbers_in("offers over £41.5m") and 38_750_000 in numbers_in("€38,75m")
    assert 18600.0 in numbers_in("18.600 m²") and 4.9 in numbers_in("4,9 %")
    assert numbers_in("NIY 5.25% on 120 units", pct_only=True) == {5.25}


def test_european_formats_and_derived_vacancy_are_grounded():
    rec = run()
    assert status(rec, "area_sqm") == "verified" and status(rec, "passing_rent_annual") == "verified"
    assert status(rec, "asking_price") == "verified" and status(rec, "vacancy_rate_pct") == "derived"
    assert not [f for f in rec.flags if f.message.startswith("Source check")], rec.flags


def test_value_not_in_quote_is_flagged():
    rec = run(passing_rent_amount=2_401_200)  # digits transposed, quote still says 2.041.200
    assert status(rec, "passing_rent_annual") == "mismatch"
    assert any(f.field == "passing_rent_annual" and f.severity == "warning" for f in rec.flags)


def test_currency_must_match_quote():
    rec = run(rent_currency="GBP")
    assert status(rec, "passing_rent_annual") == "mismatch"


def test_hallucinated_names_are_flagged():
    rec = run(main_tenants=["Transports Mercier SAS", "Amazon EU Sarl"], city="Marseille")
    assert status(rec, "city") == "mismatch"
    assert [c.status for c in rec.field_checks if c.field == "main_tenants"] == ["verified", "mismatch"]
    assert rec.status == "Needs review"


def test_every_injected_error_is_caught():
    rows = robustness.run()
    missed = [(r["doc"], r["error"]) for r in rows if not r["caught"]]
    assert len(rows) >= 30 and not missed, missed


def test_review_edits_are_audited(tmp_path):
    from pathlib import Path
    from pipeline import process
    db = tmp_path / "a.db"
    pdf = Path(__file__).resolve().parents[1] / "sample_pdfs" / "01_Corby_Link_Logistics_Centre.pdf"
    process(pdf.read_bytes(), pdf.name, "rules", db_path=db)
    df = storage.load(db)
    df.loc[0, "city"], df.loc[0, "reviewed"] = "Corby, Northants", 1
    assert storage.save_review(df, db) == 2
    log = storage.load_edits(db)
    assert set(log["field"]) == {"city", "reviewed"}
    assert log.set_index("field").loc["city", "old_value"] == "Corby"
    assert storage.save_review(storage.load(db), db) == 0  # saving unchanged data logs nothing
