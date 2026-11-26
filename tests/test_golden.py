"""Regression test on the labelled sample brochures (offline, rule-based)."""
import evaluate


def test_rules_baseline_accuracy_does_not_regress():
    res = evaluate.run("rules")
    assert all(res["01_Corby_Link_Logistics_Centre.pdf"].values()), "Corby should be fully correct"
    assert evaluate.accuracy(res) >= 60


def test_scorer_tenants():
    assert evaluate._tenants_ok(["[Undisclosed carrier]", "Kessler Kühllogistik GmbH"],
                                ["[undisclosed]", "Kessler Kuhllogistik GmbH"])
    assert not evaluate._tenants_ok(["Transports Mercier SAS"],
                                    ["Transports Mercier SAS", "BioNord Pharma Logistique"])
