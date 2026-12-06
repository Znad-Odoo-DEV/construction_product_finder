# -*- coding: utf-8 -*-
from odoo import api, fields, models

from ..services.normalizer import normalize


class ConstructionFinderTerm(models.Model):
    """One concept the site talks about, and every way it says it.

    "Cable" is one concept; "cable", "wire", "كبل", "كيبل" and "سلك" are the
    ways it is typed. The search reads the concept, never the spelling, so a
    manager adds a spelling here and the engine picks it up on the next
    question - no code changes, no restart.

    A *domain* concept ("electrical", "hvac") carries the words that identify
    its product categories, which is how "مواد تكييف" reaches the HVAC
    categories without anybody naming them.
    """
    _name = 'construction.finder.term'
    _description = 'Product Finder Terminology'
    _order = 'kind, sequence, name'

    name = fields.Char(string="Concept", required=True, translate=False,
                       help="The canonical English word, e.g. 'cable', 'copper', 'fire rated'.")
    name_ar = fields.Char(string="Arabic Name", help="How the assistant names the concept when it answers in Arabic.")
    kind = fields.Selection([
        ('product_type', 'Product Type'),
        ('material', 'Material'),
        ('attribute', 'Attribute / Feature'),
        ('domain', 'Domain / Category'),
    ], required=True, default='product_type')
    domain_key = fields.Selection([
        ('electrical', 'Electrical'),
        ('mechanical', 'Mechanical / HVAC'),
        ('plumbing', 'Plumbing'),
        ('civil', 'Civil Construction'),
        ('wood', 'Wooden Doors & Windows'),
        ('finishing', 'Finishing'),
        ('general', 'General'),
    ], string="Business Domain", default='general', required=True)
    synonyms = fields.Text(
        string="Synonyms", required=True,
        help="Every spelling of the concept, one per line or comma-separated: "
             "English, Arabic, colloquial, abbreviations.")
    category_keywords = fields.Text(
        string="Category Keywords",
        help="For a domain concept: words that identify its product categories, "
             "one per line. Matched against the category's full name.")
    weight = fields.Float(default=1.0, help="Scales the score this concept contributes. 1.0 is normal.")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', string="Company",
                                 help="Leave empty for a term every company shares.")

    _name_kind_company_unique = models.Constraint(
        'unique(name, kind, company_id)',
        "A concept of that kind already exists for this company.",
    )

    @staticmethod
    def _split_words(text):
        words = []
        for chunk in (text or '').replace(',', '\n').split('\n'):
            word = normalize(chunk)
            if word and word not in words:
                words.append(word)
        return words

    @api.model
    @api.ormcache()
    def _get_index(self):
        """The whole terminology, compiled once per registry.

        Returns a plain dict so it can be cached and handed to the engine:
          concepts: key -> {kind, domain, weight, synonyms, category_keywords, name, name_ar, company_id}
          lookup:   normalized synonym -> [concept keys]
          max_words: the longest synonym, in words
        """
        concepts = {}
        lookup = {}
        max_words = 1
        for term in self.sudo().with_context(active_test=True).search([]):
            key = f'{term.kind}:{normalize(term.name)}:{term.company_id.id or 0}'
            synonyms = self._split_words(term.synonyms)
            canonical = normalize(term.name)
            if canonical and canonical not in synonyms:
                synonyms.insert(0, canonical)
            concepts[key] = {
                'key': key,
                'name': term.name,
                'name_ar': term.name_ar or '',
                'kind': term.kind,
                'domain': term.domain_key,
                'weight': term.weight or 1.0,
                'synonyms': synonyms,
                'category_keywords': self._split_words(term.category_keywords),
                'company_id': term.company_id.id or False,
            }
            for synonym in synonyms:
                lookup.setdefault(synonym, []).append(key)
                max_words = max(max_words, len(synonym.split(' ')))
        return {'concepts': concepts, 'lookup': lookup, 'max_words': max_words}

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        self.env.transaction.invalidate_ormcache()
        return records

    def write(self, vals):
        result = super().write(vals)
        self.env.transaction.invalidate_ormcache()
        return result

    def unlink(self):
        result = super().unlink()
        self.env.transaction.invalidate_ormcache()
        return result
