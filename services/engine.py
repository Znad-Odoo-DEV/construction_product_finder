# -*- coding: utf-8 -*-
"""The search itself: from a line of text to a scored list of existing products.

The engine never invents a product. It reads the question into concepts and
specifications, asks PostgreSQL for a bounded set of candidates in a few
passes from strict to loose, and scores each candidate on evidence that can be
shown to the user. Every query goes through the ORM as the asking user, so
record rules, company visibility and archived products are the ORM's problem,
not this file's.

The engine is plain Python around an ``env``: build it, call ``understand``
and ``find``. The model in ``models/construction_product_finder.py`` wraps it in the
access check, the log line and the optional language model.
"""
import difflib
import logging
import re

from odoo.tools import SQL

from .extractor import extract_specs, spec_search_string, specs_conflict, specs_match
from .normalizer import detect_language, is_arabic_token, normalize, tokenize

_logger = logging.getLogger(__name__)

# Words that carry no product: the question's grammar, in both languages.
STOPWORDS = frozenset("""
بدي بدنا عطيني عطينا جيبلي جيبلنا لاقيلي دورلي دور شوفلي شوف في فيه عندكم عندك عنا عنكم شو ايش وين
اقرب لهاد هاد هالاسم هالماده هاي هالشي اللي يشبه تشبه بتشبه بيشبه مثل زي متل كمان بس لو ممكن رجاء
ماده مادة الماده مواد المواد منتج منتجات صنف اصناف شي شغله غرض اغراض بحاجه محتاج محتاجين لازم لازمني
ال و او او مع عن على الى من ل ب ك هل هو هي هم انا احنا نحن انت انتو
the a an i we you need want give me find show please for of with and or to is are it this that any some
like similar to closest nearest product products material materials item items thing things looking search
""".split())

# A token the catalogue might store as an internal reference: letters and
# digits together, or long enough digits, and not a spec the normalizer built.
CODE_LIKE_RE = re.compile(r'^(?=.*\d)[a-z0-9][a-z0-9\-./]{2,}$')

CONCEPT_WEIGHTS = {'product_type': 28.0, 'material': 16.0, 'attribute': 8.0, 'domain': 4.0}
SPEC_WEIGHT = 12.0
SPEC_CAP = 36.0
SPEC_CONFLICT = 8.0
TOKEN_WEIGHT = 12.0
NAME_SIMILARITY_WEIGHT = 10.0
CATEGORY_WEIGHT = 8.0
CODE_EXACT = 70.0
CODE_PARTIAL = 30.0
STRICT_TIER_BONUS = 5.0
# The wrong kind of thing: halved when nothing else fits, softened when the
# material or the size still matches (a PVC tee next to a PVC elbow).
MISSING_TYPE_FACTOR = 0.5
MISSING_TYPE_RELATED_FACTOR = 0.7

TIER_LIMITS = {'strict': 80, 'relaxed': 80, 'core': 120, 'any': 120, 'trigram': 40, 'category': 60}


class ProductFinderEngine:
    """Understands a question and finds the products it describes."""

    BASE_TEXT_FIELDS = ('name', 'default_code', 'barcode', 'description_sale', 'description_purchase')
    RELATED_TEXT_FIELDS = (
        'product_variant_ids.default_code',
        'seller_ids.product_code',
        'seller_ids.product_name',
        'product_tag_ids.name',
        'attribute_line_ids.value_ids.name',
    )
    CATEGORY_FIELD = 'categ_id.complete_name'

    def __init__(self, env, index, max_candidates=300):
        self.env = env
        self.index = index
        self.max_candidates = max_candidates
        self.Product = env['product.template']
        self.custom_fields = self._discover_custom_fields()

    # ------------------------------------------------------------------
    # Field discovery
    # ------------------------------------------------------------------
    def _discover_custom_fields(self):
        """Stored Char/Text fields a customisation or another module put on the product."""
        found = []
        for name, field in self.Product._fields.items():
            if name.startswith('x_') and field.type in ('char', 'text') and field.store:
                found.append(name)
        return sorted(found)

    @property
    def text_fields(self):
        base = [f for f in self.BASE_TEXT_FIELDS if f in self.Product._fields]
        return base + self.custom_fields

    @property
    def search_fields(self):
        return self.text_fields + list(self.RELATED_TEXT_FIELDS)

    # ------------------------------------------------------------------
    # Understanding
    # ------------------------------------------------------------------
    def understand(self, text, previous=None):
        """Read a question into concepts, specs and leftovers.

        ``previous`` is the understanding of the last turn; a message that
        names no product of its own ("4 كور") refines it instead of starting
        over.
        """
        tokens = tokenize(text)
        language = detect_language(text)
        concepts, consumed = self._match_concepts(tokens)
        leftovers = [t for i, t in enumerate(tokens) if i not in consumed]
        specs = extract_specs(leftovers)
        spec_tokens = {s.raw for s in specs}
        unknown = []
        for token in leftovers:
            if token in spec_tokens or token in STOPWORDS or len(token) < 2:
                continue
            if token not in unknown:
                unknown.append(token)
        codes = [t for t in unknown if CODE_LIKE_RE.match(t)]

        understanding = {
            'query': text,
            'normalized': ' '.join(tokens),
            'language': language,
            'concepts': concepts,          # {kind: [concept keys]}
            'specs': [list(s) for s in specs],
            'unknown': unknown,
            'codes': codes,
            'followup': False,
        }
        previous = self._sanitize_previous(previous)
        if previous and self._is_followup(understanding, previous):
            understanding = self._merge(understanding, previous)
        understanding['intent'] = self._intent(understanding)
        return understanding

    def _sanitize_previous(self, previous):
        """The previous turn comes back from the browser: keep only concept
        keys the index knows, well-formed specs, and short plain strings."""
        if not isinstance(previous, dict):
            return None
        def as_list(value):
            return list(value) if isinstance(value, (list, tuple)) else []

        def short_strings(value, limit):
            return [t for t in as_list(value) if isinstance(t, str) and 0 < len(t) <= 40][:limit]

        known = self.index['concepts']
        concepts = previous.get('concepts') if isinstance(previous.get('concepts'), dict) else {}
        clean_concepts = {
            kind: [k for k in short_strings(concepts.get(kind), 10) if k in known and known[k]['kind'] == kind]
            for kind in ('product_type', 'material', 'attribute', 'domain')
        }
        clean_specs = []
        for spec in as_list(previous.get('specs')):
            if (isinstance(spec, (list, tuple)) and len(spec) == 3
                    and all(isinstance(part, str) and len(part) <= 40 for part in spec)):
                clean_specs.append(list(spec))
        return {
            'concepts': clean_concepts,
            'specs': clean_specs[:10],
            'unknown': short_strings(previous.get('unknown'), 20),
            'codes': short_strings(previous.get('codes'), 10),
        }

    def _match_concepts(self, tokens):
        lookup = self.index['lookup']
        max_words = self.index['max_words']
        concepts = {'product_type': [], 'material': [], 'attribute': [], 'domain': []}
        consumed = set()
        i = 0
        while i < len(tokens):
            hit = None
            for width in range(min(max_words, len(tokens) - i), 0, -1):
                phrase = ' '.join(tokens[i:i + width])
                keys = lookup.get(phrase)
                if keys:
                    hit = (width, keys)
                    break
            if hit:
                width, keys = hit
                # A phrase such as "marine plywood" is a material, and the
                # word inside it is still the product type being asked for.
                if width > 1:
                    for token in tokens[i:i + width]:
                        keys = keys + [k for k in lookup.get(token, [])
                                       if self.index['concepts'][k]['kind'] == 'product_type']
                for key in keys:
                    concept = self.index['concepts'][key]
                    if concept['company_id'] and concept['company_id'] not in self.env.companies.ids:
                        continue
                    bucket = concepts[concept['kind']]
                    if key not in bucket:
                        bucket.append(key)
                consumed.update(range(i, i + width))
                i += width
            else:
                i += 1
        return concepts, consumed

    @staticmethod
    def _is_followup(current, previous):
        names_a_product = current['concepts']['product_type'] or current['codes']
        has_history = previous and (previous.get('concepts') or previous.get('specs'))
        return bool(has_history and not names_a_product)

    @staticmethod
    def _merge(current, previous):
        merged = dict(current)
        merged['concepts'] = {
            kind: list(dict.fromkeys(previous.get('concepts', {}).get(kind, []) + current['concepts'].get(kind, [])))
            for kind in current['concepts']
        }
        new_specs = [tuple(s) for s in current['specs']]
        new_families = {_family(s[1]) for s in new_specs if s[1]}
        kept = [tuple(s) for s in previous.get('specs', []) if not s[1] or _family(s[1]) not in new_families]
        merged['specs'] = [list(s) for s in kept + new_specs]
        merged['unknown'] = list(dict.fromkeys(previous.get('unknown', []) + current['unknown']))
        merged['codes'] = list(dict.fromkeys(previous.get('codes', []) + current['codes']))
        merged['followup'] = True
        return merged

    @staticmethod
    def _intent(understanding):
        concepts = understanding['concepts']
        if understanding['codes']:
            return 'reference'
        if concepts['domain'] and not (concepts['product_type'] or concepts['material'] or understanding['specs']):
            return 'category'
        if concepts['product_type'] or concepts['material'] or understanding['specs'] or understanding['unknown']:
            return 'product'
        return 'unclear'

    # ------------------------------------------------------------------
    # Candidate retrieval
    # ------------------------------------------------------------------
    def find(self, understanding):
        """Scored candidates for an understanding, best first."""
        candidates = self._collect(understanding)
        if not candidates:
            return []
        scored = self._score(understanding, candidates)
        scored.sort(key=lambda c: (-c['score'], c['name']))
        return scored

    def _concept_strings(self, key):
        return self.index['concepts'][key]['synonyms'][:12]

    RELATED_SYNONYM_LIMIT = 4

    def _group(self, strings, fields=None):
        """An OR-domain: any of the strings in any of the fields.

        The product's own columns take every spelling; the related fields
        (variant codes, vendor codes, tags, attribute values) each cost a
        subquery, so they take only the first few - the canonical name and
        the most common spellings come first in the index.
        """
        if fields is not None:
            leaves = [(field, 'ilike', s) for s in strings for field in fields]
        else:
            leaves = [(field, 'ilike', s) for s in strings for field in self.text_fields]
            leaves += [(field, 'ilike', s) for s in strings[:self.RELATED_SYNONYM_LIMIT]
                       for field in self.RELATED_TEXT_FIELDS]
        if not leaves:
            return []
        return ['|'] * (len(leaves) - 1) + leaves

    @staticmethod
    def _and(groups):
        groups = [g for g in groups if g]
        if not groups:
            return []
        domain = []
        domain.extend(['&'] * (len(groups) - 1))
        for group in groups:
            domain.extend(group)
        return domain

    def _collect(self, understanding):
        concepts = understanding['concepts']
        specs = [_spec(s) for s in understanding['specs']]
        concept_groups = [self._group(self._concept_strings(k))
                          for kind in ('product_type', 'material', 'attribute')
                          for k in concepts[kind]]
        core_groups = [self._group(self._concept_strings(k))
                       for kind in ('product_type', 'material')
                       for k in concepts[kind]]
        spec_groups = [self._group([spec_search_string(s)], self.text_fields) for s in specs if s.unit != '']
        unknown_groups = [self._group([t]) for t in understanding['unknown']]

        found = {}

        def run(tier, domain, limit):
            if not domain or len(found) >= self.max_candidates:
                return
            limit = min(limit, self.max_candidates - len(found))
            for product_id in self.Product._search(domain, limit=limit):
                found.setdefault(product_id, tier)

        run('strict', self._and(concept_groups + spec_groups + unknown_groups), TIER_LIMITS['strict'])
        if unknown_groups:
            run('relaxed', self._and(concept_groups + spec_groups), TIER_LIMITS['relaxed'])
        if spec_groups or len(concept_groups) > len(core_groups):
            run('core', self._and(core_groups), TIER_LIMITS['core'])
        if len(found) < 20:
            any_groups = concept_groups + unknown_groups
            leaves = [leaf for group in any_groups for leaf in group if isinstance(leaf, tuple)]
            if leaves:
                run('any', ['|'] * (len(leaves) - 1) + leaves, TIER_LIMITS['any'])
        if len(found) < 20:
            for product_id in self._trigram_ids(understanding, TIER_LIMITS['trigram']):
                found.setdefault(product_id, 'trigram')
        category_keywords = self._category_keywords(concepts['domain'])
        if category_keywords:
            run('category', self._group(category_keywords, [self.CATEGORY_FIELD]), TIER_LIMITS['category'])
        return found

    def _category_keywords(self, domain_keys):
        keywords = []
        for key in domain_keys:
            for word in self.index['concepts'][key]['category_keywords']:
                if word not in keywords:
                    keywords.append(word)
        return keywords[:20]

    def _trigram_ids(self, understanding, limit):
        """Names that look like the question, by trigram similarity.

        Runs only when pg_trgm is installed, and only inside the set of
        products the ORM would let this user read.
        """
        if not self.env.registry.has_trigram:
            return []
        probe = ' '.join(t for t in understanding['normalized'].split(' ')
                         if not is_arabic_token(t) and t not in STOPWORDS)
        if len(probe) < 4:
            return []
        query = self.Product._search([])
        lang = self.env.lang or 'en_US'
        try:
            self.env.cr.execute(SQL(
                """SELECT id FROM product_template
                    WHERE id IN (%s)
                      AND word_similarity(%s, COALESCE(name->>%s, name->>'en_US', '')) > 0.45
                    ORDER BY word_similarity(%s, COALESCE(name->>%s, name->>'en_US', '')) DESC
                    LIMIT %s""",
                query.subselect('id'), probe, lang, probe, lang, limit,
            ))
            return [row[0] for row in self.env.cr.fetchall()]
        except Exception:  # noqa: BLE001 - a missing operator must not kill the search
            _logger.exception("trigram pass failed; continuing without it")
            return []

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------
    def _product_text(self, product):
        parts = [product.name or '', product.default_code or '', product.barcode or '',
                 product.categ_id.complete_name or '',
                 product.description_sale or '', product.description_purchase or '']
        for field in self.custom_fields:
            parts.append(product[field] or '')
        parts.extend(product.product_tag_ids.mapped('name'))
        parts.extend(product.attribute_line_ids.value_ids.mapped('name'))
        parts.extend(code for code in product.product_variant_ids.mapped('default_code') if code)
        return normalize(' '.join(str(p) for p in parts if p))

    def _score(self, understanding, candidates):
        products = self.Product.browse(list(candidates))
        products.fetch(['name', 'default_code', 'barcode', 'categ_id', 'uom_id', 'type',
                        'description_sale', 'description_purchase', 'company_id', 'product_tag_ids',
                        'attribute_line_ids', 'product_variant_ids'] + self.custom_fields)
        concepts = understanding['concepts']
        specs = [_spec(s) for s in understanding['specs']]
        unknown = understanding['unknown']
        codes = understanding['codes']
        query_name = ' '.join(t for t in understanding['normalized'].split(' ') if t not in STOPWORDS)
        category_keywords = self._category_keywords(concepts['domain'])

        results = []
        for product in products:
            text = self._product_text(product)
            padded = f' {text} '
            tokens = set(text.split(' '))
            product_specs = extract_specs(list(tokens))
            score = 0.0
            reasons = []
            matched_concepts = {}

            code = normalize(product.default_code or '')
            variant_codes = {normalize(c) for c in product.product_variant_ids.mapped('default_code') if c}
            if codes and any(c == code or c in variant_codes for c in codes):
                score += CODE_EXACT
                reasons.append(('reference_exact', product.default_code))
            elif codes and code and any(c in code for c in codes):
                score += CODE_PARTIAL
                reasons.append(('reference_partial', product.default_code))

            type_missing = False
            for kind, weight in CONCEPT_WEIGHTS.items():
                for key in concepts[kind]:
                    concept = self.index['concepts'][key]
                    hit = next((s for s in concept['synonyms'] if f' {s} ' in padded), None)
                    if hit:
                        score += weight * concept['weight']
                        matched_concepts.setdefault(kind, []).append(concept)
                        reasons.append(('concept', concept['name']))
                if kind == 'product_type' and concepts[kind] and not matched_concepts.get(kind):
                    type_missing = True

            matched_specs, conflicts = [], []
            for spec in specs:
                if any(specs_match(spec, p) for p in product_specs):
                    matched_specs.append(spec)
                elif any(specs_conflict(spec, p) for p in product_specs):
                    conflicts.append(spec)
            score += min(SPEC_WEIGHT * len(matched_specs), SPEC_CAP)
            score -= SPEC_CONFLICT * len(conflicts)
            reasons.extend(('spec', s.raw) for s in matched_specs)
            reasons.extend(('spec_conflict', s.raw) for s in conflicts)

            if unknown:
                overlap = sum(1 for t in unknown if t in tokens or (len(t) >= 4 and t in text))
                score += TOKEN_WEIGHT * overlap / len(unknown)
                reasons.extend(('word', t) for t in unknown if t in tokens)

            if query_name:
                similarity = difflib.SequenceMatcher(None, query_name, normalize(product.name)).ratio()
                score += NAME_SIMILARITY_WEIGHT * similarity

            category_text = normalize(product.categ_id.complete_name or '')
            if category_keywords and any(k in category_text for k in category_keywords):
                score += CATEGORY_WEIGHT
                reasons.append(('category', product.categ_id.complete_name))

            if type_missing:
                related = matched_concepts.get('material') or matched_specs
                score *= MISSING_TYPE_RELATED_FACTOR if related else MISSING_TYPE_FACTOR
            if candidates[product.id] == 'strict':
                score += STRICT_TIER_BONUS

            results.append({
                'id': product.id,
                'name': product.name,
                'default_code': product.default_code or '',
                'category': product.categ_id.complete_name or '',
                'category_id': product.categ_id.id,
                'type': product.type,
                'uom': product.uom_id.name or '',
                'company_id': product.company_id.id or False,
                'score': max(0, min(100, int(round(score)))),
                'engine_score': max(0, min(100, int(round(score)))),
                'tier': candidates[product.id],
                'reasons': reasons[:8],
                'materials': [c['key'] for c in matched_concepts.get('material', [])],
                'specs': {f: product[f] for f in self.custom_fields if product[f]},
            })
        return results

    # ------------------------------------------------------------------
    # Ambiguity
    # ------------------------------------------------------------------
    def clarification_options(self, understanding, results):
        """Materials the catalogue actually offers for an under-specified type.

        "بدي كوع" is answered with the elbows that exist, and asked "PVC, PPR
        or GI?" only because the results contain all three - the options come
        from the products, not from a list in the code.
        """
        concepts = understanding['concepts']
        if not concepts['product_type'] or concepts['material'] or understanding['specs']:
            return []
        seen = []
        for result in results[:20]:
            for material in self._materials_in(result):
                if material not in seen:
                    seen.append(material)
        if len(seen) < 2:
            return []
        return [self.index['concepts'][k] for k in seen[:5]]

    def _materials_in(self, result):
        padded = f" {normalize(result['name'])} "
        keys = []
        for key, concept in self.index['concepts'].items():
            if concept['kind'] != 'material':
                continue
            if any(f' {s} ' in padded for s in concept['synonyms']):
                keys.append(key)
        return keys


def _spec(values):
    from .extractor import Spec
    return Spec(*values)


def _family(unit):
    from .extractor import UNIT_FAMILIES
    return UNIT_FAMILIES.get(unit, unit)
