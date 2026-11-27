"""Generate 3 fictional European logistics sales brochures as PDFs.

Each brochure deliberately uses a different layout and different conventions,
so the extractor has to cope with the kind of variety real agent particulars have:

1. Corby (UK)      - table-heavy "investment summary", sq ft, GBP, fully let.
2. Lyon (France)   - two-column narrative, sqm, EUR, multi-let with a tenancy schedule.
3. Duisburg (DE)   - marketing-style teaser, mixed units that DISAGREE, rent "on
                     application", no ESG rating. Built to trigger validation flags.
4. Venlo (NL)      - single-let XXL box; ERV and asking price sit next to the passing rent
                     (only one of them is the rent). Two area units that DO agree.
5. Lodz (PL)       - SCANNED brochure: image-only PDF with no text layer, rent quoted
                     per month (Polish market convention).

All assets, tenants and agents are invented for demo purposes.
"""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph,
    SimpleDocTemplate, Spacer, Table, TableStyle,
)

OUT = Path(__file__).parent / "sample_pdfs"
OUT.mkdir(exist_ok=True)
ss = getSampleStyleSheet()


def style(name, **kw):
    return ParagraphStyle(name, parent=ss["Normal"], **kw)


H1 = style("H1", fontName="Helvetica-Bold", fontSize=22, leading=26, spaceAfter=6)
H2 = style("H2", fontName="Helvetica-Bold", fontSize=13, leading=16, spaceBefore=10, spaceAfter=4)
BODY = style("Body", fontSize=9.5, leading=13)
SMALL = style("Small", fontSize=7.5, leading=9, textColor=colors.grey)


def kv_table(rows, col1=55 * mm, col2=110 * mm, header_bg=None):
    t = Table(rows, colWidths=[col1, col2])
    cmds = [
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    if header_bg:
        cmds.append(("BACKGROUND", (0, 0), (0, -1), header_bg))
    t.setStyle(TableStyle(cmds))
    return t


# ---------------------------------------------------------------- 1. Corby, UK
def corby():
    doc = SimpleDocTemplate(str(OUT / "01_Corby_Link_Logistics_Centre.pdf"), pagesize=A4,
                            leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm)
    navy = colors.HexColor("#1F3A5F")
    s = []
    s.append(Paragraph("FOR SALE - INVESTMENT OPPORTUNITY", style("tag", textColor=navy, fontName="Helvetica-Bold")))
    s.append(Paragraph("Corby Link Logistics Centre", H1))
    s.append(Paragraph("Unit 4, Phoenix Parkway, Corby, Northamptonshire NN17 5XY, United Kingdom", BODY))
    s.append(Spacer(1, 6))
    s.append(Paragraph("Investment Summary", H2))
    bullets = [
        "Grade A single-let distribution warehouse in the heart of the UK 'Golden Triangle'.",
        "Total gross internal area of <b>325,410 sq ft</b> (GIA) including 18,200 sq ft of two-storey offices.",
        "Let in its entirety to <b>Hartwell Retail Group Ltd</b> on a full repairing and insuring lease.",
        "Current passing rent of <b>£2,277,870 per annum</b>, reflecting £7.00 per sq ft.",
        "WAULT of 9.4 years to expiry (6.4 years to break).",
        "EPC rating A (22). BREEAM 'Very Good' certified.",
        "We are instructed to seek offers in excess of £41,500,000, reflecting a net initial yield of 5.15%.",
    ]
    for b in bullets:
        s.append(Paragraph("&bull; " + b, BODY))
    s.append(Paragraph("Key Facts", H2))
    s.append(kv_table([
        ["Site area", "16.2 acres (6.56 ha)"],
        ["Clear internal height", "15 m to underside of haunch"],
        ["Loading", "36 dock levellers, 4 level access doors"],
        ["Yard depth", "50 m"],
        ["Tenant", "Hartwell Retail Group Ltd (D&B rating 5A1)"],
        ["Lease start / expiry", "14 April 2021 / 13 April 2036"],
        ["Rent review", "5-yearly, CPI-linked, collar 1% / cap 4%"],
        ["Occupancy", "100% let"],
        ["Tenure", "Freehold"],
    ], header_bg=colors.HexColor("#E8EEF5")))
    s.append(Paragraph("Accommodation", H2))
    acc = Table([
        ["Element", "sq ft", "sq m"],
        ["Warehouse", "307,210", "28,541"],
        ["Offices (GF + FF)", "18,200", "1,691"],
        ["Total GIA", "325,410", "30,232"],
    ], colWidths=[70 * mm, 45 * mm, 45 * mm])
    acc.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), navy), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
    ]))
    s.append(acc)
    s.append(Spacer(1, 20))
    s.append(Paragraph("Fictional brochure produced for a data-extraction demo. Hargreave & Lowe Real Estate. "
                       "Misrepresentation Act 1967: these particulars do not form part of any contract.", SMALL))
    doc.build(s)


# ---------------------------------------------------------------- 2. Lyon, France
def lyon():
    path = OUT / "02_Parc_Logistique_Lyon_Saint_Exupery.pdf"
    doc = BaseDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                          topMargin=15 * mm, bottomMargin=15 * mm)
    w, h = A4
    gap = 8 * mm
    colw = (w - 30 * mm - gap) / 2
    header = Frame(15 * mm, h - 60 * mm, w - 30 * mm, 45 * mm, id="header")
    left = Frame(15 * mm, 15 * mm, colw, h - 78 * mm, id="left")
    right = Frame(15 * mm + colw + gap, 15 * mm, colw, h - 78 * mm, id="right")
    full = Frame(15 * mm, 15 * mm, w - 30 * mm, h - 30 * mm, id="full")
    doc.addPageTemplates([
        PageTemplate(id="first", frames=[header, left, right]),
        PageTemplate(id="rest", frames=[full]),
    ])
    green = colors.HexColor("#2E6B4F")
    s = []
    s.append(Paragraph("Parc Logistique Lyon-Saint-Exupéry – Bâtiment C", style("t", fontName="Helvetica-Bold",
                                                                                 fontSize=20, leading=24, textColor=green)))
    s.append(Paragraph("Multi-let logistics platform | Zone Aéroportuaire, 69124 Colombier-Saugnieu, Lyon, France", BODY))
    s.append(Paragraph("Off-market sale of 100% of the share capital of SCI Bâtiment C Saint-Exupéry", SMALL))
    from reportlab.platypus import FrameBreak
    s.append(FrameBreak())
    s.append(Paragraph("The opportunity", H2))
    s.append(Paragraph(
        "Bâtiment C is a cross-docked XXL logistics building completed in 2019, offering a total lettable "
        "area of 42,850 m² split into six cells of approximately 6,000 m² each plus mezzanine offices. "
        "The asset benefits from direct access to the A432 and sits 2 km from Lyon-Saint-Exupéry airport, "
        "at the junction of the north-south European corridor.", BODY))
    s.append(Spacer(1, 4))
    s.append(Paragraph(
        "The building is currently 85% occupied by two tenants. One cell of 6,410 m² (15%) became vacant "
        "in Q3 2025 following the expiry of a short-term lease and is being actively marketed. The current "
        "headline rent roll stands at EUR 2,041,200 per year (excluding service charges and VAT).", BODY))
    s.append(Paragraph("Sustainability", H2))
    s.append(Paragraph(
        "The asset holds a BREEAM In-Use rating of 'Excellent' (2024) and a 1.2 MWp rooftop photovoltaic "
        "installation. A GRESB-aligned ESG data pack is available in the data room.", BODY))
    s.append(FrameBreak())
    s.append(Paragraph("Tenancy schedule", H2))
    ts = Table([
        ["Tenant", "Area (m²)", "Rent (€/yr)", "Expiry"],
        ["Transports Mercier SAS", "25,720", "1,286,000", "2031"],
        ["BioNord Pharma Logistique", "10,720", "755,200", "2029"],
        ["Vacant (Cell 6)", "6,410", "-", "-"],
        ["Total", "42,850", "2,041,200", ""],
    ], colWidths=[colw * 0.42, colw * 0.2, colw * 0.22, colw * 0.16])
    ts.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), green), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.3, colors.grey),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
    ]))
    s.append(ts)
    s.append(Paragraph("Technical specification", H2))
    for b in ["Clear height: 11.5 m", "Floor loading: 5 t/m²", "56 dock doors", "ICPE 1510 / 2662 / 2663 authorised",
              "Sprinklers ESFR", "Plot: 9.1 ha"]:
        s.append(Paragraph("&bull; " + b, BODY))
    s.append(Paragraph("Price guidance", H2))
    s.append(Paragraph("Price on application. Indicative net initial yield of 4.9% on the current rent roll.", BODY))
    s.append(Spacer(1, 10))
    s.append(Paragraph("Fictional brochure produced for a data-extraction demo. Agent: Marchand Duval Immobilier.", SMALL))
    doc.build(s)


# ---------------------------------------------------------------- 3. Duisburg, Germany
def duisburg():
    doc = SimpleDocTemplate(str(OUT / "03_RheinRuhr_LastMile_Hub_Duisburg.pdf"), pagesize=A4,
                            leftMargin=18 * mm, rightMargin=18 * mm, topMargin=20 * mm)
    orange = colors.HexColor("#C4511F")
    s = []
    s.append(Paragraph("RHEIN-RUHR<br/>LAST-MILE HUB", style("big", fontName="Helvetica-Bold", fontSize=30,
                                                            leading=34, textColor=orange, alignment=TA_CENTER)))
    s.append(Spacer(1, 6))
    s.append(Paragraph("Urban logistics in Europe's largest inland port", style("sub", fontSize=13,
                                                                               alignment=TA_CENTER)))
    s.append(Spacer(1, 14))
    s.append(Paragraph(
        "Located at Am Logport 12, 47229 Duisburg-Rheinhausen, the Rhein-Ruhr Last-Mile Hub offers c. 215,000 sq ft "
        "of modern cross-dock space designed for parcel and e-commerce operators. Within a 30-minute drive the "
        "hub reaches more than 5 million consumers across the Ruhr metropolitan region.", BODY))
    s.append(Spacer(1, 10))
    hl = Table([[
        Paragraph("<b>18,600 m²</b><br/>lettable area", BODY),
        Paragraph("<b>78%</b><br/>let", BODY),
        Paragraph("<b>2 tenants</b><br/>in occupation", BODY),
        Paragraph("<b>2022</b><br/>completed", BODY),
    ]], colWidths=[43 * mm] * 4)
    hl.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, orange), ("INNERGRID", (0, 0), (-1, -1), 0.5, orange),
                            ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    s.append(hl)
    s.append(Spacer(1, 10))
    s.append(Paragraph("Occupiers", H2))
    s.append(Paragraph(
        "The hub is let to a leading international parcel carrier (under NDA, name disclosed upon signing of a "
        "confidentiality agreement) and to Kessler Kühllogistik GmbH, a temperature-controlled food distributor. "
        "Approximately 4,100 m² remains available for letting.", BODY))
    s.append(Paragraph("Specification", H2))
    s.append(kv_table([
        ["Clear height", "10 m"],
        ["Loading", "48 cross-dock doors, 120 van parking spaces"],
        ["Power", "2.5 MVA, EV-ready van charging"],
        ["Rent", "Upon request"],
        ["Sustainability", "Certification in progress"],
        ["Tenure", "Heritable building right (Erbbaurecht) until 2081"],
    ], header_bg=colors.HexColor("#FBE9E1")))
    s.append(Spacer(1, 14))
    s.append(Paragraph("Fictional brochure produced for a data-extraction demo. Agent: Brandt & Vogel Industrial.", SMALL))
    doc.build(s)


# ---------------------------------------------------------------- 4. Venlo, Netherlands
def venlo():
    doc = SimpleDocTemplate(str(OUT / "04_Venlo_Trade_Port_West_DC3.pdf"), pagesize=A4,
                            leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm)
    blue = colors.HexColor("#00507A")
    s = [
        Paragraph("Venlo Trade Port West – DC 3", style("vt", fontName="Helvetica-Bold", fontSize=22, leading=26,
                                                         textColor=blue)),
        Paragraph("Edisonstraat 21, 5928 PG Venlo, the Netherlands", BODY),
        Spacer(1, 8),
        Paragraph("Executive summary", H2),
        Paragraph("DC 3 is a 2020-built XXL distribution centre of 54,300 m² GLA (c. 585,000 sq ft) on the Dutch "
                  "'logistics hotspot' corridor between Rotterdam and the Ruhr. The building is 100% let to "
                  "<b>Fenwick Electronics Europe B.V.</b> on a triple-net lease expiring in December 2034.", BODY),
        Spacer(1, 6),
        kv_table([
            ["Passing rent", "€3,420,900 per annum (€63.00/m²)"],
            ["Estimated rental value (ERV)", "€68.00/m² per annum"],
            ["Asking price", "€68,500,000 (k.k.)"],
            ["WALT", "8.1 years"],
            ["Sustainability", "BREEAM-NL 'Outstanding', energy label A++++"],
            ["Indexation", "Annual CPI (NL), uncapped"],
        ], header_bg=colors.HexColor("#E3EEF4")),
        Paragraph("Building", H2),
    ]
    for b in ["Clear height 12.2 m", "64 loading docks", "Mezzanine 4,800 m² (included in GLA)",
              "Rooftop PV 3.4 MWp", "Freehold (eigendom)"]:
        s.append(Paragraph("&bull; " + b, BODY))
    s += [Spacer(1, 16), Paragraph("Fictional brochure produced for a data-extraction demo. "
                                   "Agent: Van Dijk & Hoekstra Bedrijfshuisvesting.", SMALL)]
    doc.build(s)


def _unicode_fonts() -> tuple[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    candidates = [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
        ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ]
    for regular, bold in candidates:
        if Path(regular).exists() and Path(bold).exists():
            pdfmetrics.registerFont(TTFont("Uni", regular))
            pdfmetrics.registerFont(TTFont("Uni-Bold", bold))
            return "Uni", "Uni-Bold"
    return "Helvetica", "Helvetica-Bold"


# ---------------------------------------------------------------- 5. Lodz, Poland (scanned)
def lodz():
    """Build a normal PDF, rasterise it, then wrap the image in a new PDF: no text layer."""
    import io

    import pypdfium2 as pdfium
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    # Helvetica has no Polish glyphs (Ł, ż); use a Unicode TTF when one is available.
    font, bold = _unicode_fonts()
    h1 = ParagraphStyle("PLH1", parent=H1, fontName=bold)
    h2 = ParagraphStyle("PLH2", parent=H2, fontName=bold)
    body = ParagraphStyle("PLBody", parent=BODY, fontName=font)
    small = ParagraphStyle("PLSmall", parent=SMALL, fontName=font)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=22 * mm, rightMargin=22 * mm, topMargin=22 * mm)
    s = [
        Paragraph("Łódź East Logistics Park – Hall B", h1),
        Paragraph("ul. Logistyczna 8, 95-100 Zgierz (Łódź agglomeration), Poland", body),
        Spacer(1, 8),
        Paragraph("Investment highlights", h2),
        Paragraph("Hall B offers 31,200 sqm of GLA and is 92% let to two tenants: "
                  "Polmarket Dystrybucja Sp. z o.o. and NordCargo Polska S.A. "
                  "Current passing rent: EUR 117,686 per month (headline EUR 4.10 / sqm / month).", body),
        Spacer(1, 6),
        kv_table([[Paragraph(a, body), Paragraph(b, body)] for a, b in [
            ["Vacant unit", "2,496 sqm (8%)"],
            ["Certification", "BREEAM 'Very Good'"],
            ["Clear height", "11 m"],
            ["Docks", "28"],
            ["Title", "Perpetual usufruct (użytkowanie wieczyste)"],
        ]]),
        Spacer(1, 16),
        Paragraph("Fictional brochure produced for a data-extraction demo. Agent: Nowak Industrial Advisory.", small),
    ]
    doc.build(s)

    page = pdfium.PdfDocument(buf.getvalue())[0]
    img = page.render(scale=2).to_pil().convert("L")      # greyscale, like a photocopy
    img = img.rotate(0.6, expand=False, fillcolor=255)      # slightly skewed scan
    out = canvas.Canvas(str(OUT / "05_Lodz_East_Logistics_Park_SCANNED.pdf"), pagesize=A4)
    w, h = A4
    out.drawImage(ImageReader(img), 0, 0, width=w, height=h)
    out.save()


if __name__ == "__main__":
    corby()
    lyon()
    duisburg()
    venlo()
    lodz()
    for p in sorted(OUT.glob("*.pdf")):
        print("wrote", p)
