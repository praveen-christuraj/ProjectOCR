"""Generate a sample invoice PDF with text + table for testing DocuMind.

Usage:
    pip install reportlab
    python scripts/generate_sample.py [output.pdf]
"""
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def main(out: str = "samples/sample_invoice.pdf") -> None:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(out, pagesize=A4, topMargin=40, bottomMargin=40)
    story = [
        Paragraph("Acme Corporation — Quarterly Invoice", styles["Title"]),
        Spacer(1, 12),
        Paragraph("Invoice Summary", styles["Heading1"]),
        Paragraph(
            "This invoice summarises products sold during Q3 2026. All amounts are in USD. "
            "Payment is due within 30 days of issue. Please quote the invoice number on your payment.",
            styles["Normal"],
        ),
        Spacer(1, 12),
    ]
    data = [
        ["Item", "Quantity", "Unit Price", "Total"],
        ["Wireless Keyboard", "12", "$49.99", "$599.88"],
        ["USB-C Hub", "8", "$29.50", "$236.00"],
        ["Monitor Stand", "5", "$39.00", "$195.00"],
        ["Laptop Sleeve", "20", "$15.75", "$315.00"],
        ["Grand Total", "", "", "$1,345.88"],
    ]
    t = Table(data, colWidths=[180, 80, 90, 90])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4F46E5")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, colors.HexColor("#EEF2FF")]),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
    ]))
    story += [t, Spacer(1, 12), Paragraph("Notes", styles["Heading1"]),
              Paragraph("• Free shipping on orders over $500\n• 2-year warranty included\n• Support: billing@acme.example", styles["Normal"])]
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    doc.build(story)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "samples/sample_invoice.pdf")
