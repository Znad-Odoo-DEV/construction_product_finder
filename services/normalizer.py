# -*- coding: utf-8 -*-
"""Turn what the site types into what the catalogue stores.

The catalogue is in English with numbers and units run together the way a
supplier prints them ("4C x 10mm²"); the site types Arabic, colloquial Arabic,
English, or all three in one line, with Arabic-Indic digits and the number
written as a word ("تنين إنش"). Both sides go through the same function here,
so a token on one side equals the same token on the other.

Nothing in this module touches the database: it is plain text in, plain text
out, and the tests run it without Odoo.
"""
import re
import unicodedata

ARABIC_INDIC_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')

# Letters the site spells several ways: the search should not care which.
ARABIC_LETTER_FOLDS = str.maketrans({
    'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا',
    'ة': 'ه', 'ى': 'ي', 'ؤ': 'و', 'ئ': 'ي',
    'ک': 'ك', 'ی': 'ي', 'گ': 'ك',
})

TASHKEEL_RE = re.compile(r'[ؐ-ًؚ-ٰٟۖ-ۭـ]')

FRACTIONS = {'½': '1/2', '¼': '1/4', '¾': '3/4', '⅛': '1/8', '⅜': '3/8', '⅝': '5/8', '⅞': '7/8'}

# A number word is only a number when a unit or a count follows it, so "four"
# in "four seasons paint" stays a word. The colloquial forms are the spoken ones.
NUMBER_WORDS = {
    'واحد': '1', 'وحده': '1', 'one': '1',
    'تنين': '2', 'اتنين': '2', 'اثنين': '2', 'two': '2',
    'تلاته': '3', 'ثلاثه': '3', 'ثلاث': '3', 'تلات': '3', 'three': '3',
    'اربعه': '4', 'اربع': '4', 'four': '4',
    'خمسه': '5', 'خمس': '5', 'five': '5',
    'سته': '6', 'ست': '6', 'six': '6',
    'سبعه': '7', 'سبع': '7', 'seven': '7',
    'تمانيه': '8', 'ثمانيه': '8', 'تمان': '8', 'ثمان': '8', 'eight': '8',
    'تسعه': '9', 'تسع': '9', 'nine': '9',
    'عشره': '10', 'عشر': '10', 'ten': '10',
    'عشرين': '20', 'twenty': '20', 'تلاتين': '30', 'ثلاثين': '30', 'thirty': '30',
    'نص': '0.5', 'نصف': '0.5', 'half': '0.5', 'ربع': '0.25', 'quarter': '0.25',
}

# Unit spellings, folded to one canonical token each. Spellings are matched
# after the Arabic folding above, so they are written in folded form (ه, ا).
UNIT_SYNONYMS = {
    'sqmm': ['sqmm', 'sq.mm', 'sq mm', 'mm2', 'mm^2', 'ملم مربع', 'مم مربع', 'ملم2'],
    'mm': ['mm', 'millimeter', 'millimeters', 'millimetre', 'millimetres', 'ملم', 'مم', 'ميلي', 'ميلليمتر', 'ميليمتر', 'مليمتر', 'ملي'],
    'cm': ['cm', 'centimeter', 'centimeters', 'centimetre', 'سم', 'سنتي', 'سنتيمتر', 'سانتي'],
    'm': ['m', 'mtr', 'meter', 'meters', 'metre', 'metres', 'متر', 'امتار'],
    'in': ['in', 'inch', 'inches', '"', 'انش', 'انج', 'بوصه', 'انشات'],
    'core': ['core', 'cores', 'c', 'كور', 'كورات', 'قلب', 'اقلاب', 'قلوب'],
    'kva': ['kva'],
    'kw': ['kw', 'kilowatt', 'كيلو واط', 'كيلوواط', 'كيلو وات'],
    'w': ['w', 'watt', 'watts', 'واط', 'وات'],
    'kv': ['kv', 'كيلو فولت'],
    'v': ['v', 'volt', 'volts', 'فولت', 'فلت'],
    'ma': ['ma', 'milliamp'],
    'a': ['a', 'amp', 'amps', 'ampere', 'امبير', 'انبير'],
    'hp': ['hp', 'horsepower', 'حصان'],
    'kg': ['kg', 'kgs', 'kilo', 'kilogram', 'kilograms', 'كغ', 'كيلو', 'كيلوغرام', 'كجم'],
    'ton': ['ton', 'tons', 'tonne', 'طن'],
    'l': ['l', 'ltr', 'liter', 'liters', 'litre', 'litres', 'لتر', 'ليتر'],
    'gal': ['gal', 'gallon', 'gallons', 'غالون', 'جالون'],
    'min': ['min', 'mins', 'minute', 'minutes', 'دقيقه', 'دقايق', 'دقايق'],
    'hr': ['hr', 'hrs', 'hour', 'hours', 'ساعه', 'ساعات'],
    'deg': ['deg', '°', 'degree', 'degrees', 'درجه'],
    'awg': ['awg'], 'swg': ['swg'],
    'gauge': ['gauge', 'ga', 'g', 'غيج', 'جيج'],
    'bar': ['bar', 'بار'],
    'psi': ['psi'],
    'btu': ['btu', 'btuh'],
    'cfm': ['cfm'],
    'ah': ['ah'],
    'kn': ['kn'],
    'mpa': ['mpa'],
    'pcs': ['pcs', 'pc', 'piece', 'pieces', 'قطعه', 'حبه', 'حبات'],
}

_UNIT_LOOKUP = {}
for _canon, _spellings in UNIT_SYNONYMS.items():
    for _s in _spellings:
        _UNIT_LOOKUP[_s] = _canon

_UNIT_ALTERNATION = '|'.join(
    re.escape(s) for s in sorted(_UNIT_LOOKUP, key=len, reverse=True)
)

_NUMBER = r'\d+(?:[.,]\d+)?(?:/\d+)?'

# "10 mm", "10mm", "10ملم", '2"', "4 core", "4c" -> "<number><unit>"
NUMBER_UNIT_RE = re.compile(
    r'(?<![\w/])(' + _NUMBER + r')\s*(' + _UNIT_ALTERNATION + r')(?![a-z؀-ۿ])',
    re.IGNORECASE,
)

# "60 x 60", "60×60", "1200*2400*18" -> "60x60"
DIMENSION_RE = re.compile(
    r'(?<!\w)(' + _NUMBER + r')\s*[x×\*]\s*(' + _NUMBER + r')(?:\s*[x×\*]\s*(' + _NUMBER + r'))?(?!\w)',
    re.IGNORECASE,
)

# "M 16", "m16" -> "m16" (a metric thread, not a metre)
THREAD_RE = re.compile(r'(?<![a-z\d])m\s*(\d{1,3})(?![\d.])', re.IGNORECASE)

# Whatever is not a letter, a digit, or one of the few symbols a spec keeps.
SEPARATOR_RE = re.compile(r'[^\w؀-ۿ./"\-×\*]+|_+')
WS_RE = re.compile(r'\s+')
ARABIC_PUNCTUATION_RE = re.compile('[؟،؛٪]')

ARABIC_LETTER_RE = re.compile(r'[؀-ۿ]')
LATIN_LETTER_RE = re.compile(r'[a-zA-Z]')


def fold_digits(text):
    """Arabic-Indic and Persian digits become ASCII; ½ becomes 1/2."""
    text = text.translate(ARABIC_INDIC_DIGITS)
    for glyph, ascii_fraction in FRACTIONS.items():
        text = text.replace(glyph, ' ' + ascii_fraction)
    return text


def fold_arabic(text):
    """Strip diacritics and tatweel, fold the letters the site spells two ways."""
    text = TASHKEEL_RE.sub('', text)
    return text.translate(ARABIC_LETTER_FOLDS)


def _replace_number_words(text):
    tokens = text.split(' ')
    out = []
    for index, token in enumerate(tokens):
        number = NUMBER_WORDS.get(token)
        following = tokens[index + 1] if index + 1 < len(tokens) else ''
        if number and (following in _UNIT_LOOKUP or following.startswith('كور') or following in ('core', 'cores')):
            out.append(number)
        else:
            out.append(token)
    return ' '.join(out)


def _join_number_unit(match):
    number = match.group(1).replace(',', '.')
    unit = _UNIT_LOOKUP[match.group(2).lower()]
    return f'{number}{unit}'


def _join_dimension(match):
    parts = [p.replace(',', '.') for p in match.groups() if p]
    return 'x'.join(parts)


def _strip_arabic_prefixes(token):
    """"والكبل" and "بالكبل" are "كبل" with a clitic. Only long enough tokens
    are stripped, so "بي" (as in "بي في سي") keeps its letters."""
    if not ARABIC_LETTER_RE.search(token) or len(token) < 4:
        return token
    for prefix in ('وال', 'بال', 'كال', 'فال', 'لل', 'ال', 'و', 'ب', 'ل'):
        remainder = len(token) - len(prefix)
        # A one-letter clitic is only stripped from a long word: "لوحه" is a
        # board, not "وحه" with a preposition.
        if token.startswith(prefix) and remainder >= (4 if len(prefix) == 1 else 3):
            return token[len(prefix):]
    return token


def normalize(text):
    """One canonical spelling for a line of text, whichever side typed it.

    >>> normalize("كبل نحاس ٤ كور ١٠ ملم")
    'كبل نحاس 4core 10mm'
    >>> normalize('Copper Cable 4C x 10mm²')
    'copper cable 4core 10sqmm'
    """
    if not text:
        return ''
    text = unicodedata.normalize('NFKC', str(text))
    text = fold_digits(text)
    text = fold_arabic(text)
    text = text.casefold()
    text = text.replace('²', '2').replace('”', '"').replace('″', '"')
    text = ARABIC_PUNCTUATION_RE.sub(' ', text)
    text = SEPARATOR_RE.sub(' ', text)
    text = WS_RE.sub(' ', text).strip()
    text = _replace_number_words(text)
    text = DIMENSION_RE.sub(_join_dimension, text)
    text = re.sub(r'[×\*]', ' ', text)
    text = NUMBER_UNIT_RE.sub(_join_number_unit, text)
    text = THREAD_RE.sub(lambda m: f'm{m.group(1)}', text)
    # A number that kept a bare quote or a trailing dot is a number.
    text = re.sub(r'(?<=\d)["\.]+(?=\s|$)', '', text)
    text = text.replace('"', ' ')
    tokens = [_strip_arabic_prefixes(t.strip('.-/')) for t in text.split(' ')]
    # A lone "x" is the separator of "4C x 10mm" once the sides are tokens.
    return ' '.join(t for t in tokens if t and t != 'x')


def tokenize(text):
    """The normalized tokens of a text, in order, duplicates kept."""
    return [t for t in normalize(text).split(' ') if t]


def detect_language(text):
    """'ar' when Arabic letters outnumber Latin ones, else 'en'."""
    arabic = len(ARABIC_LETTER_RE.findall(text or ''))
    latin = len(LATIN_LETTER_RE.findall(text or ''))
    return 'ar' if arabic > latin else 'en'


def is_arabic_token(token):
    return bool(ARABIC_LETTER_RE.search(token))
