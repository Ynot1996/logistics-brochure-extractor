"""SQLite persistence. One row per (file, method) so LLM and rule-based results can be compared."""
import json
import sqlite3
from pathlib import Path

import pandas as pd

from schema import AssetRecord

DB_PATH = Path(__file__).parent / "assets.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name TEXT NOT NULL,
    file_sha256 TEXT NOT NULL,
    method TEXT NOT NULL,
    model TEXT,
    extracted_at TEXT NOT NULL,
    asset_name TEXT,
    city TEXT,
    postcode TEXT,
    country TEXT,
    area_sqm REAL,
    area_sqft REAL,
    area_unit_reported TEXT,
    passing_rent_annual REAL,
    rent_period_reported TEXT,
    rent_currency TEXT,
    passing_rent_eur REAL,
    rent_eur_per_sqm REAL,
    vacancy_rate_pct REAL CHECK (vacancy_rate_pct IS NULL OR vacancy_rate_pct BETWEEN 0 AND 100),
    main_tenants TEXT,
    esg_rating TEXT,
    asking_price REAL,
    price_currency TEXT,
    price_basis TEXT,
    asking_price_eur REAL,
    price_eur_per_sqm REAL,
    stated_niy_pct REAL,
    calculated_niy_pct REAL,
    completeness_pct REAL,
    status TEXT,
    flag_count INTEGER,
    flags_json TEXT,
    evidence_json TEXT,
    reviewed INTEGER DEFAULT 0,
    UNIQUE (file_sha256, method)
);
"""

COLUMNS = ["file_name", "file_sha256", "method", "model", "extracted_at", "asset_name", "city", "postcode",
           "country", "area_sqm", "area_sqft", "area_unit_reported", "passing_rent_annual", "rent_period_reported", "rent_currency",
           "passing_rent_eur", "rent_eur_per_sqm", "vacancy_rate_pct", "main_tenants", "esg_rating",
           "asking_price", "price_currency", "price_basis", "asking_price_eur", "price_eur_per_sqm", "stated_niy_pct", "calculated_niy_pct",
           "completeness_pct", "status", "flag_count", "flags_json", "evidence_json"]


# Columns added after v1; ALTER TABLE keeps databases created by older versions working.
MIGRATIONS = {"rent_period_reported": "TEXT", "asking_price": "REAL", "price_currency": "TEXT", "price_basis": "TEXT", "asking_price_eur": "REAL", "price_eur_per_sqm": "REAL", "stated_niy_pct": "REAL", "calculated_niy_pct": "REAL"}


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    existing = {r[1] for r in con.execute("PRAGMA table_info(assets)")}
    for col, typ in MIGRATIONS.items():
        if col not in existing:
            con.execute(f"ALTER TABLE assets ADD COLUMN {col} {typ}")
    return con


def upsert(rec: AssetRecord, path: Path = DB_PATH) -> None:
    row = rec.model_dump()
    row["main_tenants"] = "; ".join(rec.main_tenants)
    row["flag_count"] = sum(f.severity != "info" for f in rec.flags)
    row["flags_json"] = json.dumps([f.model_dump() for f in rec.flags], ensure_ascii=False)
    row["evidence_json"] = json.dumps([e.model_dump() for e in rec.evidence], ensure_ascii=False)
    placeholders = ", ".join(f":{c}" for c in COLUMNS)
    updates = ", ".join(f"{c}=excluded.{c}" for c in COLUMNS if c not in ("file_sha256", "method"))
    with connect(path) as con:
        con.execute(f"INSERT INTO assets ({', '.join(COLUMNS)}) VALUES ({placeholders}) "
                    f"ON CONFLICT(file_sha256, method) DO UPDATE SET {updates}, reviewed=0",
                    {c: row.get(c) for c in COLUMNS})


def load(path: Path = DB_PATH) -> pd.DataFrame:
    with connect(path) as con:
        return pd.read_sql("SELECT * FROM assets ORDER BY extracted_at DESC", con)


def save_review(df: pd.DataFrame, path: Path = DB_PATH) -> None:
    """Write analyst corrections back (only the editable business fields)."""
    editable = ["asset_name", "city", "postcode", "area_sqm", "passing_rent_annual", "vacancy_rate_pct",
                "main_tenants", "esg_rating", "asking_price", "stated_niy_pct", "reviewed"]
    with connect(path) as con:
        for _, r in df.iterrows():
            vals = {c: (None if pd.isna(r[c]) else r[c]) for c in editable}
            if vals["area_sqm"] is not None:
                vals["area_sqft"] = round(float(vals["area_sqm"]) * 10.763910, 0)
            else:
                vals["area_sqft"] = None
            vals["reviewed"] = int(bool(vals["reviewed"]))
            sets = ", ".join(f"{c}=:{c}" for c in vals)
            con.execute(f"UPDATE assets SET {sets} WHERE id=:id", {**vals, "id": int(r["id"])})


def clear(path: Path = DB_PATH) -> None:
    with connect(path) as con:
        con.execute("DELETE FROM assets")
