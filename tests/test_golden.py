"""Regression test on the labelled sample brochures (offline, rule-based)."""
import evaluate

SCANNED = "05_Lodz_East_Logistics_Park_SCANNED.pdf"


def test_rules_baseline_accuracy_does_not_regress():
    res = evaluate.run("rules")
    assert all(res["01_Corby_Link_Logistics_Centre.pdf"].values()), "Corby should be fully correct"
    text_pdfs = {k: v for k, v in res.items() if k != SCANNED}
    assert evaluate.accuracy(text_pdfs) >= 70


def test_rules_cannot_read_scanned_pdf():
    # Documents the limitation that motivates sending the PDF itself to Claude.
    res = evaluate.run("rules")
    truth = evaluate.json.loads(evaluate.GOLDEN.read_text(encoding="utf-8"))[SCANNED]
    stated = [f for f in evaluate.FIELDS if truth.get(f if f != "esg_rating" else "esg_keywords") is not None]
    assert stated and not any(res[SCANNED][f] for f in stated)


def test_scorer_tenants():
    assert evaluate._tenants_ok(["[Undisclosed carrier]", "Kessler Kühllogistik GmbH"],
                                ["[undisclosed]", "Kessler Kuhllogistik GmbH"])
    assert not evaluate._tenants_ok(["Transports Mercier SAS"],
                                    ["Transports Mercier SAS", "BioNord Pharma Logistique"])
