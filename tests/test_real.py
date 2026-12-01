"""Real-brochure fetch (only listed URLs, PDF check) and the brochure comparison."""
import http.server
import threading
from pathlib import Path

import pytest

import real_brochures
from pipeline import process

SAMPLE = Path(__file__).resolve().parents[1] / "sample_pdfs" / "01_Corby_Link_Logistics_Centre.pdf"


@pytest.fixture()
def server(tmp_path):
    (tmp_path / "b.pdf").write_bytes(SAMPLE.read_bytes())
    (tmp_path / "moved.html").write_text("<html>moved</html>")
    handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=str(tmp_path), **k)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def test_fetch_returns_pdf_and_rejects_non_pdf(server, monkeypatch):
    monkeypatch.setitem(real_brochures.BY_ID, "t", {"url": f"{server}/b.pdf"})
    assert real_brochures.fetch("t").startswith(b"%PDF")
    monkeypatch.setitem(real_brochures.BY_ID, "t", {"url": f"{server}/moved.html"})
    with pytest.raises(ValueError, match="did not return a PDF"):
        real_brochures.fetch("t")


def test_only_listed_brochures_can_be_fetched():
    with pytest.raises(KeyError):
        real_brochures.fetch("https://example.com/anything.pdf")


def test_compare_against_brochure_figures(tmp_path):
    rec, _ = process(SAMPLE.read_bytes(), SAMPLE.name, "rules", db_path=tmp_path / "a.db")
    ref = {"postcode": "NN17 5XY", "area_sqm": 325_410 / 10.76391, "passing_rent_annual": 2_277_870,
           "asking_price": 41_500_000, "stated_niy_pct": 5.15, "main_tenants": ["Hartwell Retail Group Ltd"],
           "rent_currency": "EUR"}
    rows = {r["field"]: r[""] for r in real_brochures.compare(rec, ref)}
    assert rows.pop("rent_currency") == "❌" and set(rows.values()) == {"✅"}
