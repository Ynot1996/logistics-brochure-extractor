"""Generate 3 fictional European logistics sales brochures as PDFs.

Each brochure deliberately uses a different layout and different conventions,
so the extractor has to cope with the kind of variety real agent particulars have:

1. Corby (UK)      - table-heavy "investment summary", sq ft, GBP, fully let.
2. Lyon (France)   - two-column narrative, sqm, EUR, multi-let with a tenancy schedule.
3. Duisburg (DE)   - marketing-style teaser, mixed units that DISAGREE, rent "on
                     application", no ESG rating. Built to trigger validation flags.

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


if __name__ == "__main__":
    corby()
    lyon()
    duisburg()
    for p in sorted(OUT.glob("*.pdf")):
        print("wrote", p)
