# -*- coding: utf-8 -*-
"""A quotation as a file: what it is, whether it is safe to read, and the
lines it holds when no model is there to read it.

The file comes from the user's browser as base64. Nothing here trusts the
declared name: the type is sniffed from the first bytes, the size and the
page count are bounded, an image is shrunk before it travels, and a PDF with
a text layer can be read without any model at all.
"""
import base64
import binascii
import io
import logging
import re

_logger = logging.getLogger(__name__)

MAX_BYTES = 12 * 1024 * 1024
MAX_PAGES = 20
MAX_IMAGE_SIDE = 1800
MAX_ITEMS = 60

IMAGE_TYPES = {'image/png', 'image/jpeg', 'image/gif', 'image/webp'}
PDF_TYPE = 'application/pdf'

# Lines a quotation carries that are not items: headings, totals, terms.
NOISE_RE = re.compile(
    r'^(?:(?:sub\s*)?total|grand\s*total|vat|tax|discount|page\s*\d|date|quotation|quote|invoice|'
    r'ref(?:erence)?|to:|attn|attention|tel|fax|email|p\.?o\.?\s*box|terms|payment|validity|delivery|'
    r'thank|regards|signature|stamp|s\.?\s*no\.?|sr\.?\s*no\.?|sl\.?\s*no\.?|item|description|qty|quantity|'
    r'unit|rate|amount|price|remarks|المجموع|الاجمالي|الإجمالي|الضريبة|ضريبة|خصم|التاريخ|تاريخ|عرض سعر|'
    r'فاتورة|البند|الوصف|الكمية|الوحدة|السعر|المبلغ)(?![A-Za-z؀-ۿ])',
    re.IGNORECASE,
)
# Words that make a whole line a heading or a footer wherever they sit.
ANYWHERE_NOISE_RE = re.compile(
    r'(?<![A-Za-z])(?:quotation|quote|invoice|proforma|total|vat|tax|discount|terms|validity|thank you|regards|'
    r'page\s*\d+|عرض سعر|عرض السعر|فاتورة|المجموع|الاجمالي|الإجمالي|الضريبة|ضريبة القيمة|خصم|الشروط)(?![A-Za-z])',
    re.IGNORECASE,
)
LEADING_NUMBER_RE = re.compile(r'^\s*(\d{1,3})[).:\-\s]+')
LETTER_RE = re.compile(r'[A-Za-z؀-ۿ]')
QUANTITY_RE = re.compile(
    r'(?<![\w.])(\d+(?:[.,]\d+)?)\s*(pcs?|pieces?|nos?|units?|m|mtrs?|meters?|metres?|lm|rm|sqm|m2|m²|kg|kgs|'
    r'ltrs?|l|rolls?|bags?|boxes?|box|sets?|pairs?|drums?|cartons?|sheets?|lengths?|bundles?|coils?|'
    r'قطعه|قطعة|حبه|حبة|متر|كغ|لتر|كيس|صندوق|طقم|لفة|لفه)\b(?![\w.])',
    re.IGNORECASE,
)


# Prices and amounts at the end of a line: "12.50 6,250.00".
TRAILING_NUMBERS_RE = re.compile(r'(?:\s+[\d.,]+\s*%?)+\s*$')


class DocumentError(Exception):
    """Something about the file itself: empty, too big, unknown, unreadable."""

    def __init__(self, kind, message=''):
        super().__init__(message or kind)
        self.kind = kind          # empty | too_large | unsupported | too_many_pages | corrupt


def sniff(data):
    """The media type the bytes say they are, or None."""
    if data.startswith(b'%PDF'):
        return PDF_TYPE
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith((b'GIF87a', b'GIF89a')):
        return 'image/gif'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'image/webp'
    return None


def load_document(filename, data_b64):
    """Decode, sniff and bound a file sent from the browser.

    Returns ``{'name', 'kind' ('image' | 'pdf'), 'mimetype', 'data', 'pages'}``
    with an image already shrunk to what a model needs.
    """
    try:
        data = base64.b64decode(data_b64 or '', validate=True)
    except (binascii.Error, ValueError) as exc:
        raise DocumentError('corrupt', 'the file could not be decoded') from exc
    if not data:
        raise DocumentError('empty')
    if len(data) > MAX_BYTES:
        raise DocumentError('too_large')
    mimetype = sniff(data)
    if mimetype is None:
        raise DocumentError('unsupported')
    name = (filename or 'document')[:120]
    if mimetype == PDF_TYPE:
        pages = pdf_page_count(data)
        if pages > MAX_PAGES:
            raise DocumentError('too_many_pages')
        return {'name': name, 'kind': 'pdf', 'mimetype': mimetype, 'data': data, 'pages': pages}
    data, mimetype = downscale_image(data, mimetype)
    return {'name': name, 'kind': 'image', 'mimetype': mimetype, 'data': data, 'pages': 1}


def downscale_image(data, mimetype):
    """A phone photo is 4000px and 5 MB; the model reads 1800px just as well
    for a fraction of the tokens. Anything that fails to open is rejected."""
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(data))
        image.load()
    except Exception as exc:  # noqa: BLE001 - any decoder failure means "not an image we can read"
        raise DocumentError('corrupt', 'the image could not be opened') from exc
    width, height = image.size
    longest = max(width, height)
    if longest <= MAX_IMAGE_SIDE and len(data) <= 3 * 1024 * 1024:
        return data, mimetype
    scale = min(1.0, MAX_IMAGE_SIDE / float(longest))
    if scale < 1.0:
        image = image.resize((max(1, int(width * scale)), max(1, int(height * scale))))
    if image.mode not in ('RGB', 'L'):
        image = image.convert('RGB')
    buffer = io.BytesIO()
    image.save(buffer, format='JPEG', quality=85, optimize=True)
    return buffer.getvalue(), 'image/jpeg'


def _pdf_reader(data):
    from odoo.tools.pdf import PdfReader
    try:
        return PdfReader(io.BytesIO(data), strict=False)
    except Exception as exc:  # noqa: BLE001 - a broken PDF is a user error, not a crash
        raise DocumentError('corrupt', 'the PDF could not be opened') from exc


def pdf_page_count(data):
    reader = _pdf_reader(data)
    try:
        return len(reader.pages)
    except Exception as exc:  # noqa: BLE001
        raise DocumentError('corrupt', 'the PDF could not be read') from exc


def pdf_text_lines(data):
    """The text layer of a PDF, one cleaned line at a time. Empty for a scan."""
    reader = _pdf_reader(data)
    lines = []
    for page in list(reader.pages)[:MAX_PAGES]:
        try:
            text = page.extract_text() or ''
        except Exception:  # noqa: BLE001 - one bad page must not lose the others
            _logger.exception("product finder: could not extract text from a PDF page")
            continue
        for raw in text.splitlines():
            line = ' '.join(raw.split())
            if line:
                lines.append(line)
    return lines


def guess_items_from_text(lines):
    """Quotation lines that look like items, without a model.

    A line is an item when it has letters, is not a heading or a total, and
    is long enough to describe something. A leading serial number is stripped,
    a trailing quantity with a unit is read when it is there.
    """
    items = []
    for line in lines:
        if len(items) >= MAX_ITEMS:
            break
        stripped = LEADING_NUMBER_RE.sub('', line, count=1).strip()
        if len(stripped) < 4 or not LETTER_RE.search(stripped) or NOISE_RE.match(stripped):
            continue
        if ANYWHERE_NOISE_RE.search(stripped):
            continue
        letters = len(LETTER_RE.findall(stripped))
        if letters < 3:
            continue
        quantity, unit = None, ''
        description = stripped
        match = QUANTITY_RE.search(stripped)
        if match:
            try:
                quantity = float(match.group(1).replace(',', '.'))
            except ValueError:
                quantity = None
            unit = match.group(2)
            # What precedes the quantity is the item; what follows is rate
            # and amount, and neither describes a material.
            if len(LETTER_RE.findall(stripped[:match.start()])) >= 3:
                description = stripped[:match.start()]
        description = TRAILING_NUMBERS_RE.sub('', description).strip(' -:|')
        items.append({
            'line_no': len(items) + 1,
            'description': description[:200],
            'quantity': quantity,
            'unit': unit[:20],
            'normalized_query': '',
        })
    return items
