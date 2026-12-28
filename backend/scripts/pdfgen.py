"""Tiny helper to render HTML pages into a PDF with PyMuPDF (embedded Unicode fonts)."""

from pathlib import Path

import pymupdf

CSS = """
* { font-family: sans-serif; }
body { font-size: 10pt; line-height: 1.35; color: #111; }
h1 { font-size: 15pt; margin: 0 0 6pt 0; }
h2 { font-size: 11pt; margin: 10pt 0 3pt 0; }
p { margin: 0 0 5pt 0; }
.small { font-size: 8pt; color: #555; }
table { border-collapse: collapse; width: 100%; }
td, th { border: 1px solid #999; padding: 3pt 5pt; font-size: 10pt; }
"""


def make_pdf(path: Path, pages: list[str], title: str = "") -> Path:
    doc = pymupdf.open()
    for html in pages:
        page = doc.new_page(width=595, height=842)  # A4
        rect = pymupdf.Rect(56, 56, 595 - 56, 842 - 56)
        page.insert_htmlbox(rect, html, css=CSS)
    doc.set_metadata({"title": title, "producer": "LeaseLens demo generator"})
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    doc.close()
    return path


def make_scanned_pdf(path: Path, source: Path) -> Path:
    """Rasterise a PDF into images only, to imitate a scan with no text layer."""
    src = pymupdf.open(source)
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=110)
        p = out.new_page(width=page.rect.width, height=page.rect.height)
        p.insert_image(p.rect, pixmap=pix)
    out.save(path)
    return path
