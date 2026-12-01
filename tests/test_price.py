"""Asking price, capital value and net initial yield (NIY) reconciliation."""
from schema import AssetExtraction
from validate import validate

TEXT = "--- page 1 ---\n" + ("Unit 1, new build logistics unit in Wolverhampton WV10 6QD, 201,265 sq ft GIA, 100% let to "
                            "P.J.H. Group Limited at £1,655,940 per annum. EPC A+. Offers in excess of £29.55m, "
                            "a net initial yield of 5.25%. ") * 4


def run(**kw):
    # Figures from a real UK investment brochure: £1,655,940 rent, offers over £29.55m, stated NIY 5.25%.
    base = dict(asset_name="Unit 1", city="Wolverhampton", postcode="WV10 6QD", country="United Kingdom",
                total_area_value=201265, total_area_unit="sqft", passing_rent_amount=1_655_940, rent_period="year",
                rent_currency="GBP", vacancy_rate_pct=0, main_tenants=["P.J.H. Group Limited"], esg_rating="EPC A+",
                asking_price=29_550_000, price_currency="GBP", price_basis="offers in excess of", stated_niy_pct=5.25)
    base.update(kw)
    return validate(AssetExtraction(**base), TEXT, file_name="x.pdf", file_sha256="0", method="test")


def flags(rec, field, severity="warning"):
    return [f.message for f in rec.flags if f.field == field and f.severity == severity]


def test_stated_yield_reconciles_with_rent_and_price():
    rec = run()
    assert abs(rec.calculated_niy_pct - 5.25) < 0.01      # 1,655,940 / (29.55m x 1.068)
    assert rec.status == "OK", rec.flags
    assert flags(rec, "stated_niy", "info")


def test_yield_mismatch_is_flagged():
    rec = run(stated_niy_pct=6.0)
    assert any("Stated NIY 6.00%" in m for m in flags(rec, "stated_niy"))


def test_price_mistaken_for_millions_is_caught():
    rec = run(asking_price=29.55)     # "£29.55m" read without the multiplier
    assert flags(rec, "asking_price") and rec.status == "Needs review"


def test_price_on_application_is_info_not_warning():
    rec = run(asking_price=None, price_currency=None, price_basis="price on application")
    assert flags(rec, "asking_price", "info") and not flags(rec, "asking_price")


def test_missing_price_is_a_warning():
    rec = run(asking_price=None, price_currency=None, price_basis=None)
    assert flags(rec, "asking_price")


def test_capital_value_per_sqm_in_eur():
    rec = run()
    assert rec.price_eur_per_sqm == round(29_550_000 * 1.17 / rec.area_sqm, 0)


def test_no_stated_yield_still_calculates_one():
    rec = run(stated_niy_pct=None)
    assert rec.calculated_niy_pct and any("No yield stated" in m for m in flags(rec, "stated_niy", "info"))
