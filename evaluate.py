"""Field-level accuracy against a hand-labelled golden set.

    python evaluate.py                 # rules (always) + Claude (if ANTHROPIC_API_KEY is set)
    python evaluate.py --rules         # offline only
    python evaluate.py --out docs/eval_report.md

Scoring is deliberately strict but unit-aware: numbers must be within 1 %, a null is only correct
when the truth is null, and tenant lists must contain every expected tenant and nothing extra.
"""
import argparse
import json
import os
import re
import unicodedata
from pathlib import Path

from extract import extract_with_claude, extract_with_rules, pdf_to_text, sha256
from schema import AssetRecord
from validate import validate

ROOT = Path(__file__).parent
GOLDEN = ROOT / "golden" / "expected.json"
PDF_DIR = ROOT / "sample_pdfs"
FIELDS = ["asset_name", "city", "postcode", "country", "area_sqm", "passing_rent_annual",
          "rent_currency", "vacancy_rate_pct", "main_tenants", "esg_rating", "asking_price", "stated_niy_pct"]
NUM_TOL = 0.01


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _num_ok(got, exp) -> bool:
    if exp is None or got is None:
        return got is None and exp is None
    return abs(got - exp) <= NUM_TOL * max(abs(exp), 1)


def _tenants_ok(got: list[str], exp: list[str]) -> bool:
    if len(got) != len(exp):
        return False
    named = [_norm(t) for t in got if not t.startswith("[")]
    for e in exp:
        if e.startswith("["):
            if not any(t.startswith("[") for t in got):
                return False
        elif not any(_norm(e) in n or n in _norm(e) for n in named):
            return False
    return True


def field_correct(field: str, rec: AssetRecord, truth: dict) -> bool:
    got = getattr(rec, field)
    if field == "esg_rating":
        kws = truth["esg_keywords"]
        return got is None if kws is None else bool(got) and all(_norm(k) in _norm(got) for k in kws)
    exp = truth[field]
    if field in ("area_sqm", "passing_rent_annual", "vacancy_rate_pct", "asking_price", "stated_niy_pct"):
        return _num_ok(got, exp)
    if field == "main_tenants":
        return _tenants_ok(got, exp)
    if exp is None or got is None:
        return got is None and exp is None
    if field == "city":  # "Duisburg-Rheinhausen" is acceptable for "Duisburg"
        return _norm(exp) in _norm(got)
    return _norm(got) == _norm(exp)


def run(method: str, api_key: str | None = None) -> dict[str, dict[str, bool]]:
    truth = json.loads(GOLDEN.read_text(encoding="utf-8"))
    results = {}
    for name, t in truth.items():
        data = (PDF_DIR / name).read_bytes()
        text = pdf_to_text(data)
        ex = (extract_with_claude(text, name, api_key=api_key, pdf_bytes=data) if method == "claude"
              else extract_with_rules(text, name))
        rec = validate(ex, text, file_name=name, file_sha256=sha256(data), method=method)
        results[name] = {f: field_correct(f, rec, t) for f in FIELDS}
    return results


def accuracy(results: dict[str, dict[str, bool]]) -> float:
    cells = [ok for row in results.values() for ok in row.values()]
    return 100 * sum(cells) / len(cells)


def report(all_results: dict[str, dict]) -> str:
    methods = list(all_results)
    lines = ["| Field | " + " | ".join(methods) + " |", "|---|" + "---|" * len(methods)]
    for f in FIELDS:
        cells = []
        for m in methods:
            hits = sum(row[f] for row in all_results[m].values())
            cells.append(f"{hits}/{len(all_results[m])}")
        lines.append(f"| {f} | " + " | ".join(cells) + " |")
    lines.append("| **Overall** | " + " | ".join(f"**{accuracy(all_results[m]):.0f}%**" for m in methods) + " |")
    misses = [f"- `{m}` · {doc}: {', '.join(f for f, ok in row.items() if not ok)}"
              for m in methods for doc, row in all_results[m].items() if not all(row.values())]
    return "\n".join(lines) + ("\n\nMisses:\n" + "\n".join(misses) if misses else "")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", action="store_true", help="skip Claude even if a key is set")
    ap.add_argument("--out", type=Path, help="also write the markdown report to this file")
    args = ap.parse_args()

    methods = ["rules"] + ([] if args.rules or not os.getenv("ANTHROPIC_API_KEY") else ["claude"])
    md = report({m: run(m) for m in methods})
    print(md)
    if args.out:
        args.out.write_text(md + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
