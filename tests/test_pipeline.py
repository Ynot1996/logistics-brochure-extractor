import sqlite3
from pathlib import Path

import storage
from extract import extract_with_rules, pdf_to_text
from pipeline import process

PDFS = Path(__file__).resolve().parents[1] / "sample_pdfs"


def test_rules_parse_lyon_schedule_and_rent_period():
    ex = extract_with_rules(pdf_to_text((PDFS / "02_Parc_Logistique_Lyon_Saint_Exupery.pdf").read_bytes()))
    assert ex.rent_period == "year" and ex.passing_rent_amount == 2041200
    assert any(r.tenant == "Transports Mercier SAS" and r.area_value == 25720 for r in ex.tenancy_schedule)


def test_rules_on_scanned_pdf_is_an_error_not_silent(tmp_path):
    data = (PDFS / "05_Lodz_East_Logistics_Park_SCANNED.pdf").read_bytes()
    rec, _ = process(data, "lodz.pdf", method="rules", db_path=tmp_path / "t.db")
    assert rec.status == "Needs review"
    assert rec.flags[0].field == "document" and rec.flags[0].severity == "error"


def test_old_database_is_migrated(tmp_path):
    db = tmp_path / "old.db"
    with sqlite3.connect(db) as con:  # a v1 table without the newer column
        con.execute("CREATE TABLE assets (id INTEGER PRIMARY KEY, file_name TEXT, file_sha256 TEXT, method TEXT, "
                    "extracted_at TEXT, UNIQUE (file_sha256, method))")
    with storage.connect(db) as con:
        cols = {r[1] for r in con.execute("PRAGMA table_info(assets)")}
    assert "rent_period_reported" in cols
