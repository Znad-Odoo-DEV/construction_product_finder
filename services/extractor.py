# -*- coding: utf-8 -*-
"""Pull the specifications out of a normalized line.

A specification is what makes one cable a different product from the next:
"10mm", "4core", "m16", "60x60". They are matched by value, not by text, so
"10mm" in a query meets "10sqmm" in a cable name, and "2in" meets '2"'.
"""
import re
from collections import namedtuple

Spec = namedtuple('Spec', 'value unit raw')

_NUMBER = r'\d+(?:\.\d+)?(?:/\d+)?'

_UNITS = (
    'sqmm|mm|cm|m|in|core|kva|kw|kv|w|v|ma|a|hp|kg|ton|l|gal|min|hr|deg|awg|swg|gauge|bar|psi|btu|cfm|ah|kn|mpa|pcs'
)

SPEC_RE = re.compile(r'^(' + _NUMBER + r')(' + _UNITS + r')$')
THREAD_RE = re.compile(r'^m(\d{1,3})(?:x(\d+(?:\.\d+)?))?$')
DIMENSION_RE = re.compile(r'^(' + _NUMBER + r')x(' + _NUMBER + r')(?:x(' + _NUMBER + r'))?$')
NUMBER_RE = re.compile(r'^' + _NUMBER + r'$')

# Units that name the same measurement on the two sides of the search: a
# cable's "10mm" is its 10 sqmm cross-section, an inch pipe is written both ways.
UNIT_FAMILIES = {
    'sqmm': 'mm', 'mm': 'mm',
    'in': 'in',
    'core': 'core',
    'kw': 'w', 'w': 'w',
    'kv': 'v', 'v': 'v',
    'a': 'a', 'ma': 'a',
    'gauge': 'gauge', 'awg': 'gauge', 'swg': 'gauge',
}


def _number(value):
    """A comparable number for "10", "1.5", "1/2"."""
    if '/' in value:
        numerator, denominator = value.split('/', 1)
        try:
            return float(numerator) / float(denominator)
        except (ValueError, ZeroDivisionError):
            return None
    try:
        return float(value)
    except ValueError:
        return None


def _family(unit):
    return UNIT_FAMILIES.get(unit, unit)


def extract_specs(tokens):
    """Every spec token in a normalized token list, in order.

    Bare numbers are kept with unit '' - a "4" next to "core" was already
    joined by the normalizer, so what is left is a size without a unit.
    """
    specs = []
    for token in tokens:
        match = SPEC_RE.match(token)
        if match:
            specs.append(Spec(match.group(1), match.group(2), token))
            continue
        match = THREAD_RE.match(token)
        if match:
            specs.append(Spec(match.group(1), 'thread', token))
            if match.group(2):
                specs.append(Spec(match.group(2), '', token))
            continue
        match = DIMENSION_RE.match(token)
        if match:
            specs.append(Spec('x'.join(p for p in match.groups() if p), 'dim', token))
            continue
        if NUMBER_RE.match(token):
            specs.append(Spec(token, '', token))
    return specs


def specs_match(query_spec, product_spec):
    """True when the two specs say the same thing.

    A unit-less number in the query matches any spec with that value; a spec
    with a unit matches the same value in the same family only.
    """
    if 'dim' in (query_spec.unit, product_spec.unit) or 'thread' in (query_spec.unit, product_spec.unit):
        return query_spec.unit == product_spec.unit and query_spec.value == product_spec.value
    query_value = _number(query_spec.value)
    product_value = _number(product_spec.value)
    if query_value is None or product_value is None or abs(query_value - product_value) > 1e-9:
        return False
    if not query_spec.unit or not product_spec.unit:
        return True
    return _family(query_spec.unit) == _family(product_spec.unit)


def specs_conflict(query_spec, product_spec):
    """Same unit family, different value: the product is a different size."""
    if not query_spec.unit or not product_spec.unit:
        return False
    if 'dim' in (query_spec.unit, product_spec.unit) or 'thread' in (query_spec.unit, product_spec.unit):
        return query_spec.unit == product_spec.unit and query_spec.value != product_spec.value
    return _family(query_spec.unit) == _family(product_spec.unit) and not specs_match(query_spec, product_spec)


def spec_search_string(spec):
    """What to look for in the database for one spec.

    The number is what the catalogue is sure to contain; the unit is spelled
    too many ways to be trusted in an ilike.
    """
    if spec.unit == 'thread':
        return 'm' + spec.value
    return spec.value
