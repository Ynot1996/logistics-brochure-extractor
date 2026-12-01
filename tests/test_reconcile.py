"""Rent annualisation and tenancy-schedule reconciliation."""
from schema import AssetExtraction, TenancyLine
from validate import validate

TEXT = "--- page 1 ---\n" + ("Bâtiment C, logistics park in Lyon 69124, total lettable area 42,850 m2, multi-let to "
                            "Transports Mercier SAS and BioNord Pharma Logistique. 85% occupied. Rent EUR 2,041,200 "
                            "per year. Price EUR 38,750,000, net initial yield 4.9%. BREEAM Excellent. ") * 5

SCHEDULE = [
    TenancyLine(tenant="Transports Mercier SAS", area_value=25720, annual_rent=1286000),
    TenancyLine(tenant="BioNord Pharma Logistique", area_value=10720, annual_rent=755200),
    TenancyLine(tenant="Vacant (Cell 6)", area_value=6410, annual_rent=None),
]


def run(**kw):
    base = dict(asset_name="Bâtiment C", city="Lyon", postcode="69124", country="France",
                total_area_value=42850, total_area_unit="sqm", passing_rent_amount=2041200, rent_period="year",
                rent_currency="EUR", asking_price=38_750_000, price_currency="EUR", stated_niy_pct=4.9, vacancy_rate_pct=14.96,
                main_tenants=["Transports Mercier SAS", "BioNord Pharma Logistique"],
                tenancy_schedule=SCHEDULE, esg_rating="BREEAM Excellent")
    base.update(kw)
    return validate(AssetExtraction(**base), TEXT, file_name="x.pdf", file_sha256="0", method="test")


def msgs(rec, field):
    return [f.message for f in rec.flags if f.field == field and f.severity != "info"]


def test_consistent_schedule_passes():
    rec = run()
    assert rec.status == "OK", rec.flags


def test_missing_schedule_row_is_flagged():
    rec = run(tenancy_schedule=SCHEDULE[:1] + SCHEDULE[2:])
    assert any("Schedule areas add up" in m for m in msgs(rec, "tenancy_schedule"))
    assert any("Schedule rents add up" in m for m in msgs(rec, "tenancy_schedule"))


def test_vacancy_disagrees_with_schedule():
    rec = run(vacancy_rate_pct=5)
    assert any("Vacant rows" in m for m in msgs(rec, "vacancy"))


def test_schedule_tenant_missing_from_main_tenants():
    rec = run(main_tenants=["Transports Mercier SAS"])
    assert any("BioNord" in m for m in msgs(rec, "main_tenants"))


def test_monthly_rent_is_annualised():
    rec = run(passing_rent_amount=170100, rent_period="month", tenancy_schedule=[])
    assert rec.passing_rent_annual == 170100 * 12
    assert rec.rent_period_reported == "month"


def test_missing_rent_period_assumes_year_but_warns():
    rec = run(rent_period=None, tenancy_schedule=[])
    assert rec.passing_rent_annual == 2041200
    assert any("period not stated" in m for m in msgs(rec, "passing_rent"))
