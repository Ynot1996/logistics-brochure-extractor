import storage
from schema import AssetRecord


def test_upsert_is_idempotent_and_review_resets(tmp_path):
    db = tmp_path / "t.db"
    rec = AssetRecord(file_name="a.pdf", file_sha256="abc", method="rules", extracted_at="2026-01-01T00:00:00",
                      asset_name="A", area_sqm=1000.0)
    storage.upsert(rec, db)
    df = storage.load(db)
    df.loc[0, "reviewed"] = 1
    storage.save_review(df, db)
    assert storage.load(db).loc[0, "reviewed"] == 1

    storage.upsert(rec.model_copy(update={"asset_name": "A2"}), db)
    df = storage.load(db)
    assert len(df) == 1 and df.loc[0, "asset_name"] == "A2" and df.loc[0, "reviewed"] == 0


def _rec(sha, name):
    return AssetRecord(file_name=f"{name}.pdf", file_sha256=sha, method="rules", extracted_at="2026-01-01T00:00:00",
                       asset_name=name, area_sqm=1000.0)


def test_delete_removes_record_and_its_audit_entries(tmp_path):
    db = tmp_path / "t.db"
    storage.upsert(_rec("a", "A"), db)
    storage.upsert(_rec("b", "B"), db)
    storage.approve("a", "rules", {"area_sqm": 1200.0}, db)
    ida = int(storage.load(db).query("file_sha256 == 'a'")["id"].iloc[0])
    assert storage.delete([ida], db) == 1
    assert list(storage.load(db)["asset_name"]) == ["B"] and storage.load_edits(db).empty
    storage.clear(db)
    assert storage.load(db).empty


def test_import_csv_round_trips_an_export_and_does_not_duplicate(tmp_path):
    import pandas as pd
    src, dst = tmp_path / "s.db", tmp_path / "d.db"
    storage.upsert(_rec("a", "Corby"), src)
    storage.approve("a", "rules", {}, src)
    csv = tmp_path / "export.csv"
    storage.load(src).drop(columns=["flags_json", "evidence_json"]).to_csv(csv, index=False)
    assert storage.import_csv(pd.read_csv(csv), dst) == 1
    assert storage.import_csv(pd.read_csv(csv), dst) == 1          # re-import updates, no duplicate
    df = storage.load(dst)
    assert len(df) == 1 and df.loc[0, "asset_name"] == "Corby" and df.loc[0, "reviewed"] == 1

    deals = pd.DataFrame({"asset_name": ["Own deal"], "city": ["Leeds"], "area_sqm": ["12,000"],
                          "stated_niy_pct": [5.5]})
    storage.import_csv(deals, dst, source="deals.csv")
    own = storage.load(dst).query("asset_name == 'Own deal'").iloc[0]
    assert own["method"] == "imported" and own["area_sqm"] == 12000 and own["file_name"] == "deals.csv"


def test_import_csv_rejects_bad_rows(tmp_path):
    import pandas as pd
    import pytest
    with pytest.raises(ValueError):
        storage.import_csv(pd.DataFrame({"city": ["X"]}), tmp_path / "t.db")
    with pytest.raises(ValueError):
        storage.import_csv(pd.DataFrame({"asset_name": ["X"], "vacancy_rate_pct": [150]}), tmp_path / "t.db")
