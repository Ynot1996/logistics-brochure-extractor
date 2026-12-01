"""SQLite persistence. One row per (file, method) so LLM and rule-based results can be compared."""
import hashlib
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


def delete(ids, path: Path = DB_PATH) -> int:
    """Delete records by id (and their audit entries). Returns the number of records removed."""
    ids = [int(i) for i in ids]
    if not ids:
        return 0
    marks = ", ".join("?" * len(ids))
    with connect(path) as con:
        con.execute(f"DELETE FROM edits WHERE asset_id IN ({marks})", ids)
        return con.execute(f"DELETE FROM assets WHERE id IN ({marks})", ids).rowcount


IMPORT_NUMERIC = ["area_sqm", "area_sqft", "passing_rent_annual", "passing_rent_eur", "rent_eur_per_sqm",
                  "vacancy_rate_pct", "asking_price", "asking_price_eur", "price_eur_per_sqm", "stated_niy_pct",
                  "calculated_niy_pct", "completeness_pct"]


def import_csv(df: pd.DataFrame, path: Path = DB_PATH, source: str = "import.csv") -> int:
    """Add existing records (e.g. an earlier export, or the team's own deal list) to the database.

    Columns are matched by name to the database columns (an exported CSV round-trips unchanged); unknown columns
    are ignored. Rows without an extractor are stored as method 'imported'. Imported rows keep their own
    `reviewed` value, so data the team already trusts can be compared with new extractions. Re-importing the
    same file updates the rows instead of duplicating them. Returns the number of rows written.
    """
    known = [c for c in df.columns if c in COLUMNS or c == "reviewed"]
    if "asset_name" not in known:
        raise ValueError("The CSV needs at least an 'asset_name' column.")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    n = 0
    with connect(path) as con:
        for _, r in df[known].iterrows():
            row = {c: (None if pd.isna(r[c]) else r[c]) for c in known}
            if not row.get("asset_name"):
                continue
            for c in IMPORT_NUMERIC:
                if row.get(c) is not None:
                    try:
                        row[c] = float(str(row[c]).replace(",", ""))
                    except ValueError:
                        raise ValueError(f"'{row[c]}' in column {c} is not a number.") from None
            v = row.get("vacancy_rate_pct")
            if v is not None and not 0 <= v <= 100:
                raise ValueError(f"vacancy_rate_pct {v} is outside 0-100 for {row['asset_name']}.")
            row.setdefault("file_name", source)
            row["file_name"] = row["file_name"] or source
            row["method"] = row.get("method") or "imported"
            row["status"] = row.get("status") or "Imported"
            row["extracted_at"] = row.get("extracted_at") or now
            if not row.get("file_sha256"):
                key = "|".join(str(row.get(c)) for c in ("asset_name", "postcode", "city"))
                row["file_sha256"] = "import:" + hashlib.sha256(key.encode()).hexdigest()[:16]
            row["reviewed"] = int(bool(row.get("reviewed") or 0)) if not isinstance(row.get("reviewed"), str) \
                else int(row["reviewed"].strip().lower() in ("1", "true", "yes", "approved"))
            cols = [c for c in COLUMNS if c in row] + ["reviewed"]
            updates = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in ("file_sha256", "method"))
            con.execute(f"INSERT INTO assets ({', '.join(cols)}) VALUES ({', '.join(':' + c for c in cols)}) "
                        f"ON CONFLICT(file_sha256, method) DO UPDATE SET {updates}", {c: row.get(c) for c in cols})
            n += 1
    return n
