"""End-to-end pipeline + CLI.

    python pipeline.py sample_pdfs/            # Claude if ANTHROPIC_API_KEY is set, else rule-based
    python pipeline.py sample_pdfs/ --rules    # force offline mode
    python pipeline.py sample_pdfs/ --csv out.csv
"""
import argparse
import os
import sys
from pathlib import Path

import storage
from extract import (DEFAULT_MODEL, extract_with_claude, extract_with_rules, has_text_layer, pdf_to_text,
                     sha256)
from schema import AssetRecord, Flag
from validate import validate


def process(data: bytes, file_name: str, method: str = "claude", api_key: str | None = None,
            model: str = DEFAULT_MODEL, db_path: Path | None = None) -> tuple[AssetRecord, str]:
    text = pdf_to_text(data)
    if method == "claude":
        ex = extract_with_claude(text, file_name, api_key=api_key, model=model, pdf_bytes=data)
    else:
        ex = extract_with_rules(text, file_name)
        model = None
    rec = validate(ex, text, file_name=file_name, file_sha256=sha256(data), method=method, model=model)
    if method != "claude" and not has_text_layer(text):
        rec.flags.insert(0, Flag(field="document", severity="error",
                                 message="Scanned PDF with no text layer: the rule-based extractor cannot read it. "
                                         "Use Claude, which reads the page images."))
        rec.status = "Needs review"
    storage.upsert(rec, db_path or storage.DB_PATH)
    return rec, text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--rules", action="store_true", help="use the offline rule-based extractor")
    ap.add_argument("--csv", type=Path, default=Path("assets_export.csv"))
    args = ap.parse_args()

    method = "rules" if args.rules or not os.getenv("ANTHROPIC_API_KEY") else "claude"
    print(f"method = {method}")
    for pdf in sorted(args.folder.glob("*.pdf")):
        try:
            rec, _ = process(pdf.read_bytes(), pdf.name, method)
        except Exception as e:  # keep the batch running; report the failure
            print(f"FAIL {pdf.name}: {e}", file=sys.stderr)
            continue
        print(f"\n{pdf.name}: {rec.status}  completeness {rec.completeness_pct:.0f}%")
        print(f"  {rec.asset_name} | {rec.city} {rec.postcode} | {rec.area_sqm} sqm / {rec.area_sqft} sq ft | "
              f"rent {rec.passing_rent_annual} {rec.rent_currency} | vacancy {rec.vacancy_rate_pct}% | "
              f"tenants {rec.main_tenants} | ESG {rec.esg_rating}")
        for f in rec.flags:
            print(f"  [{f.severity:7}] {f.field}: {f.message}")
    df = storage.load()
    df.drop(columns=["flags_json", "evidence_json"]).to_csv(args.csv, index=False)
    print(f"\nexported {len(df)} rows -> {args.csv}")


if __name__ == "__main__":
    main()
