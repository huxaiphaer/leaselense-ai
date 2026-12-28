"""PDF text extraction with page numbers, scanned-page detection and language guess."""

import re
import unicodedata
from dataclasses import dataclass, field

import pymupdf

MIN_TEXT_CHARS = 40  # a page with images and less text than this is treated as scanned


@dataclass
class PageText:
    page_number: int  # 1-based, as printed to the user
    text: str
    image_count: int

    @property
    def needs_ocr(self) -> bool:
        return len(self.text.strip()) < MIN_TEXT_CHARS and self.image_count > 0


@dataclass
class ExtractedPdf:
    pages: list[PageText]
    language: str
    ocr_required: bool
    ocr_pages: list[int] = field(default_factory=list)
    empty: bool = False


class PdfError(ValueError):
    pass


_DE = {
    "der",
    "die",
    "das",
    "und",
    "mieter",
    "vermieter",
    "miete",
    "monatlich",
    "vertrag",
    "für",
    "nicht",
    "eine",
    "mit",
    "zum",
    "wird",
    "nebenkosten",
    "rechnung",
    "gemäß",
}
_EN = {
    "the",
    "and",
    "tenant",
    "landlord",
    "rent",
    "monthly",
    "agreement",
    "shall",
    "for",
    "not",
    "with",
    "this",
    "lease",
    "invoice",
    "service",
    "charges",
    "premises",
}


def detect_language(text: str) -> str:
    words = re.findall(r"[a-zäöüß]+", text.lower())
    de = sum(w in _DE for w in words)
    en = sum(w in _EN for w in words)
    if de == en == 0:
        return "unknown"
    return "de" if de >= en else "en"


def extract_pdf(data: bytes) -> ExtractedPdf:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # pymupdf raises several exception types
        raise PdfError("The file is not a readable PDF.") from exc
    if doc.is_encrypted:
        raise PdfError("The PDF is password-protected. Please upload an unlocked copy.")
    pages: list[PageText] = []
    with doc:
        for i, page in enumerate(doc):
            text = page.get_text("text", sort=True)
            # NFKC folds ligatures (ﬀ, ﬂ) that PDF fonts emit, so "Coﬀee" reads "Coffee"
            text = unicodedata.normalize("NFKC", text)
            text = re.sub(r"[ \t]+\n", "\n", text).strip()
            pages.append(PageText(page_number=i + 1, text=text, image_count=len(page.get_images())))
    if not pages:
        raise PdfError("The PDF has no pages.")
    ocr_pages = [p.page_number for p in pages if p.needs_ocr]
    all_text = "\n".join(p.text for p in pages)
    return ExtractedPdf(
        pages=pages,
        language=detect_language(all_text),
        ocr_required=bool(ocr_pages),
        ocr_pages=ocr_pages,
        empty=not all_text.strip(),
    )
