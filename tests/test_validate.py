from schema import AssetExtraction, Evidence
from validate import validate

TEXT = ("--- page 1 ---\nAcme Logistics Park, 69124 Lyon, France. Total lettable area of 42,850 m2. "
        "Let to Transports Mercier SAS. Rent EUR 2,041,200 per year. BREEAM Excellent. "
        "100% let. Asking price EUR 38,750,000, a net initial yield of 4.9%. " * 3)


def run(**kw):
    base = dict(asset_name="Acme Logistics Park", city="Lyon", postcode="69124", country="France",
                total_area_value=42850, total_area_unit="sqm", passing_rent_amount=2041200, rent_period="year",
                rent_currency="EUR", asking_price=38_750_000, price_currency="EUR", stated_niy_pct=4.9,
                vacancy_rate_pct=0, main_tenants=["Transports Mercier SAS"], esg_rating="BREEAM Excellent")
    base.update(kw)
    return validate(AssetExtraction(**base), TEXT, file_name="x.pdf", file_sha256="0", method="test")


def kinds(rec, field):
    return [f.severity for f in rec.flags if f.field == field]


def test_clean_record_is_ok():
    rec = run()
    assert rec.status == "OK" and rec.completeness_pct == 100
    assert rec.rent_eur_per_sqm == round(2041200 / 42850, 2)


def test_sqft_converted_to_sqm():
    rec = run(total_area_value=325410, total_area_unit="sqft")
    assert abs(rec.area_sqm - 30231.6) < 1


def test_area_conflict_with_text_is_flagged():
    rec = run(total_area_value=50000)  # text says 42,850 m2 total
    assert "warning" in kinds(rec, "area")


def test_invented_evidence_quote_is_flagged():
    rec = run(evidence=[Evidence(field="passing_rent", quote="rent of EUR 9,999,999 guaranteed")])
    assert "warning" in kinds(rec, "passing_rent")


def test_bad_postcode_and_vacancy():
    rec = run(postcode="ABC", vacancy_rate_pct=120)
    assert "warning" in kinds(rec, "postcode") and "error" in kinds(rec, "vacancy")


def test_missing_area_is_error():
    rec = run(total_area_value=None, total_area_unit=None)
    assert "error" in kinds(rec, "area_sqm") and rec.status == "Needs review"


def test_scanned_pdf_skips_quote_check_but_needs_review():
    rec = validate(AssetExtraction(asset_name="X", evidence=[Evidence(field="asset_name", quote="X")]),
                   "--- page 1 ---\n", file_name="s.pdf", file_sha256="0", method="test")
    assert kinds(rec, "evidence") == ["warning"]
    assert not any("not found in the PDF text" in f.message for f in rec.flags)
