"""SQLite persistence. One row per (file, method) so LLM and rule-based results can be compared."""
import json
import sqlite3
from datetime import datetime, timezone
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
    field_checks_json TEXT,
    reviewed INTEGER DEFAULT 0,
    UNIQUE (file_sha256, method)
);
CREATE TABLE IF NOT EXISTS edits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asset_id INTEGER NOT NULL,
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    edited_at TEXT NOT NULL
);
"""

COLUMNS = ["file_name", "file_sha256", "method", "model", "extracted_at", "asset_name", "city", "postcode",
           "country", "area_sqm", "area_sqft", "area_unit_reported", "passing_rent_annual", "rent_period_reported", "rent_currency",
           "passing_rent_eur", "rent_eur_per_sqm", "vacancy_rate_pct", "main_tenants", "esg_rating",
           "asking_price", "price_currency", "price_basis", "asking_price_eur", "price_eur_per_sqm", "stated_niy_pct", "calculated_niy_pct",
           "completeness_pct", "status", "flag_count", "flags_json", "evidence_json", "field_checks_json"]


# Columns added after v1; ALTER TABLE keeps databases created by older versions working.
MIGRATIONS = {"rent_period_reported": "TEXT", "asking_price": "REAL", "price_currency": "TEXT", "price_basis": "TEXT", "asking_price_eur": "REAL", "price_eur_per_sqm": "REAL", "stated_niy_pct": "REAL", "calculated_niy_pct": "REAL", "field_checks_json": "TEXT"}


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
    row["field_checks_json"] = json.dumps([c.model_dump() for c in rec.field_checks], ensure_ascii=False)
    placeholders = ", ".join(f":{c}" for c in COLUMNS)
    updates = ", ".join(f"{c}=excluded.{c}" for c in COLUMNS if c not in ("file_sha256", "method"))
    with connect(path) as con:
        con.execute(f"INSERT INTO assets ({', '.join(COLUMNS)}) VALUES ({placeholders}) "
                    f"ON CONFLICT(file_sha256, method) DO UPDATE SET {updates}, reviewed=0",
                    {c: row.get(c) for c in COLUMNS})


def load(path: Path = DB_PATH) -> pd.DataFrame:
    with connect(path) as con:
        return pd.read_sql("SELECT * FROM assets ORDER BY extracted_at DESC", con)


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return str(a) == str(b)


def save_review(df: pd.DataFrame, path: Path = DB_PATH) -> int:
    """Write analyst corrections back (only the editable business fields).

    Every changed value is also written to the `edits` audit table (old -> new, UTC time), so a corrected
    figure can always be traced back to what the extractor originally produced. Returns the number of edits.
    """
    editable = ["asset_name", "city", "postcode", "area_sqm", "passing_rent_annual", "vacancy_rate_pct",
                "main_tenants", "esg_rating", "asking_price", "stated_niy_pct", "reviewed"]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    n_edits = 0
    with connect(path) as con:
        con.row_factory = sqlite3.Row
        for _, r in df.iterrows():
            vals = {c: (None if pd.isna(r[c]) else r[c]) for c in editable}
            old = con.execute(f"SELECT {', '.join(editable)} FROM assets WHERE id=?", (int(r["id"]),)).fetchone()
            if old is not None:
                for c in editable:
                    new = int(bool(vals[c])) if c == "reviewed" else vals[c]
                    if not _same(old[c], new):
                        con.execute("INSERT INTO edits (asset_id, field, old_value, new_value, edited_at) "
                                    "VALUES (?, ?, ?, ?, ?)", (int(r["id"]), c, None if old[c] is None else str(old[c]),
                                                               None if new is None else str(new), now))
                        n_edits += 1
            if vals["area_sqm"] is not None:
                vals["area_sqft"] = round(float(vals["area_sqm"]) * 10.763910, 0)
            else:
                vals["area_sqft"] = None
            vals["reviewed"] = int(bool(vals["reviewed"]))
            sets = ", ".join(f"{c}=:{c}" for c in vals)
            con.execute(f"UPDATE assets SET {sets} WHERE id=:id", {**vals, "id": int(r["id"])})
    return n_edits


def load_edits(path: Path = DB_PATH) -> pd.DataFrame:
    with connect(path) as con:
        return pd.read_sql("SELECT e.edited_at, a.asset_name, a.method, e.field, e.old_value, e.new_value "
                           "FROM edits e LEFT JOIN assets a ON a.id = e.asset_id ORDER BY e.id DESC", con)


def clear(path: Path = DB_PATH) -> None:
    with connect(path) as con:
        con.execute("DELETE FROM assets")
        con.execute("DELETE FROM edits")


def approve(file_sha256: str, method: str, values: dict, path: Path = DB_PATH) -> int:
    """Analyst sign-off for one record: write the confirmed / corrected values and mark it reviewed.

    `values` uses the database column names (e.g. {"area_sqm": 30231.6, "city": "Corby"}). Every change is logged
    in the `edits` audit table by `save_review`. Returns the number of logged edits.
    """
    df = load(path)
    row = df[(df["file_sha256"] == file_sha256) & (df["method"] == method)].head(1).copy()
    if row.empty:
        raise KeyError("record not found")
    for k, v in values.items():
        row[k] = v
    row["reviewed"] = 1
    return save_review(row, path)
