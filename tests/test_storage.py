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
