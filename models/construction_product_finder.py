# -*- coding: utf-8 -*-
"""The one entry point the chat calls: ``ask``.

Everything the assistant does happens here in a fixed order - access check,
understanding, database search, optional language model, response, log line -
and each step is a small method so the order can be read at a glance.
"""
import logging
import time

from odoo import _, api, models
from odoo.exceptions import AccessError

from ..services.ai_provider import ProviderError, get_provider, validate_analysis, validate_extraction
from ..services.documents import DocumentError, guess_items_from_text, load_document, pdf_text_lines
from ..services.engine import ProductFinderEngine
from ..services.normalizer import detect_language, is_arabic_token

_logger = logging.getLogger(__name__)

MAX_QUERY_CHARS = 500
BEST_THRESHOLD = 65
SIMILAR_THRESHOLD = 20      # below this a product is shown only as 'same category'
CLOSEST_THRESHOLD = 20
GROUP_SIZES = {'best': 10, 'similar': 10, 'category': 6, 'closest': 10}
MIN_RESULTS_FOR_GROUPS = 6
TOP_WITH_STOCK = 20
DOCUMENT_MATCHES_PER_LINE = 3

PARAM_PREFIX = 'construction_product_finder.'
PARAM_DEFAULTS = {
    'provider': 'none',
    'api_key': '',
    'model': '',
    'timeout': '20',
    'effort': 'medium',
    'ai_mode': 'auto',
    'ai_threshold': '75',
    'max_candidates': '300',
    'ai_candidates': '25',
    'log_retention_days': '90',
    'show_stock': 'True',
}

TEXTS = {
    'found': {
        'en': "I found {count} matching products. The strongest matches are first.",
        'ar': "لقيت {count} منتج مطابق. الأقوى تطابقاً في الأول.",
    },
    'closest': {
        'en': "No exact product was found in the current Odoo product database. These are the closest existing products.",
        'ar': "ما في منتج مطابق تماماً في قاعدة بيانات المنتجات الحالية. هذه أقرب المنتجات الموجودة.",
    },
    'empty': {
        'en': "No matching product was found in the current Odoo product database.",
        'ar': "ما لقيت أي منتج مطابق في قاعدة بيانات المنتجات الحالية.",
    },
    'category': {
        'en': "These are the products in the matching categories.",
        'ar': "هذه المنتجات الموجودة ضمن التصنيفات المطابقة.",
    },
    'unclear': {
        'en': "Tell me what material you are looking for, for example: copper cable 4 core 10 mm, PVC elbow 2 inch, marine plywood 18 mm.",
        'ar': "قلّي شو المادة اللي بتدور عليها، مثلاً: كبل نحاس 4 كور 10 ملم، كوع PVC 2 إنش، خشب كونتر 18 ملم.",
    },
    'clarify': {
        'en': "Which one do you mean: {options}?",
        'ar': "تقصد {options}؟",
    },
    'empty_query': {
        'en': "Type a description of the material you are looking for.",
        'ar': "اكتب وصف المادة اللي بتدور عليها.",
    },
}

DOCUMENT_TEXTS = {
    'read': {
        'en': "I read {count} lines from the document; {matched} of them have a match in the product database.",
        'ar': "قرأت {count} بند من الملف؛ {matched} منها لها مطابقة في قاعدة بيانات المنتجات.",
    },
    'no_items': {
        'en': "I could not find any line items in this document.",
        'ar': "ما لقيت أي بنود في هذا الملف.",
    },
    'needs_ai': {
        'en': "Reading a photo or scan needs the AI provider, which is not configured. A PDF with selectable text works without it.",
        'ar': "قراءة صورة أو مسح ضوئي تحتاج مزوّد AI وهو غير مضبوط. ملف PDF بنص قابل للتحديد يعمل بدونه.",
    },
    'no_text': {
        'en': "This PDF has no readable text layer, and no AI provider is configured to read it as an image.",
        'ar': "هذا الـ PDF بلا طبقة نص مقروءة، ولا يوجد مزوّد AI مضبوط لقراءته كصورة.",
    },
    'empty': {'en': "The file is empty.", 'ar': "الملف فارغ."},
    'too_large': {'en': "The file is larger than 12 MB.", 'ar': "حجم الملف أكبر من 12 ميغابايت."},
    'unsupported': {'en': "Only images (PNG, JPEG, GIF, WEBP) and PDF files are supported.", 'ar': "المدعوم فقط: صور (PNG, JPEG, GIF, WEBP) وملفات PDF."},
    'too_many_pages': {'en': "The PDF has more than 20 pages.", 'ar': "الـ PDF فيه أكثر من 20 صفحة."},
    'corrupt': {'en': "The file could not be opened.", 'ar': "تعذّر فتح الملف."},
}

GROUP_LABELS = {
    'best': {'en': "Best matches", 'ar': "أفضل المطابقات"},
    'similar': {'en': "Similar products", 'ar': "منتجات مشابهة"},
    'category': {'en': "Same category", 'ar': "نفس التصنيف"},
    'closest': {'en': "Closest products", 'ar': "أقرب المنتجات"},
    'results': {'en': "Results", 'ar': "النتائج"},
}

REASON_LABELS = {
    'reference_exact': {'en': "internal reference {0}", 'ar': "المرجع الداخلي {0}"},
    'reference_partial': {'en': "reference contains {0}", 'ar': "المرجع يحوي {0}"},
    'concept': {'en': "{0}", 'ar': "{0}"},
    'spec': {'en': "size {0}", 'ar': "القياس {0}"},
    'spec_conflict': {'en': "different size than {0}", 'ar': "قياس مختلف عن {0}"},
    'word': {'en': "\"{0}\"", 'ar': "\"{0}\""},
    'category': {'en': "category {0}", 'ar': "التصنيف {0}"},
    'ai': {'en': "{0}", 'ar': "{0}"},
}


class ConstructionProductFinder(models.AbstractModel):
    _name = 'construction.product.finder'
    _description = 'AI Product Finder'

    # ------------------------------------------------------------------
    # Configuration
    # ------------------------------------------------------------------
    @api.model
    def _config(self):
        params = self.env['ir.config_parameter'].sudo()
        config = {}
        for key, default in PARAM_DEFAULTS.items():
            config[key] = params.get_param(PARAM_PREFIX + key, default)
        config['timeout'] = _to_float(config['timeout'], 20.0)
        config['ai_threshold'] = _to_int(config['ai_threshold'], 75)
        config['max_candidates'] = max(50, min(_to_int(config['max_candidates'], 300), 1000))
        config['ai_candidates'] = max(5, min(_to_int(config['ai_candidates'], 25), 40))
        config['show_stock'] = str(config['show_stock']).lower() in ('true', '1', 'yes')
        return config

    @api.model
    def _check_finder_rights(self):
        if not self.env.user.has_group('construction_product_finder.group_finder_user'):
            raise AccessError(_("You are not allowed to use the AI Product Finder."))

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    @api.model
    def ask(self, message, context=None):
        """Answer one chat message.

        :param message: what the user typed
        :param context: ``{'understanding': <the previous turn's understanding>}``
        :return: reply, clarification, groups of product cards, the new
                 understanding (for the next turn) and a little metadata
        """
        self._check_finder_rights()
        started = time.monotonic()
        message = (message or '').strip()[:MAX_QUERY_CHARS]
        previous = (context or {}).get('understanding') if isinstance(context, dict) else None
        previous = previous if isinstance(previous, dict) else None
        config = self._config()

        if not message:
            language = (previous or {}).get('language') or _user_language(self.env)
            return self._response(language, TEXTS['empty_query'][language], None, [], previous or {}, {})

        engine = ProductFinderEngine(self.env, self.env['construction.finder.term']._get_index(), config['max_candidates'])
        understanding = engine.understand(message, previous)
        language = understanding['language']
        results = engine.find(understanding) if understanding['intent'] != 'unclear' else []

        meta = {'ai_used': False, 'provider': config['provider'], 'model': '', 'estimated': True}
        if self._wants_ai(config, understanding, results):
            results, understanding, meta = self._with_ai(config, engine, understanding, results, meta)

        for result in results:
            result['reasons'] = self._reason_labels(result['reasons'], language)
        self._add_stock(results, config)

        clarification = meta.pop('clarification', None) or self._clarification(engine, understanding, results, language)
        reply = meta.pop('reply', '') or self._reply(understanding, results, language)
        groups = self._group(results, language)
        meta['duration_ms'] = int((time.monotonic() - started) * 1000)
        self._log(message, understanding, results, meta)
        return self._response(language, reply, clarification, groups, understanding, meta)

    @api.model
    def ask_document(self, filename, data, message=None, context=None):
        """Read a quotation, invoice or BOQ (image or PDF) and match every
        line to the catalogue.

        One model call reads the lines; the deterministic engine then finds
        the products for each line, so a sixty-line quotation costs one call.
        A PDF with a text layer is read without any model when none is
        configured; a photo needs one.

        :param filename: the file's name, for the log and the reply
        :param data: base64 content
        :param message: optional text typed with the file (its language wins)
        :return: reply, the document's header, one entry per line with its
                 top matches, and the usual metadata
        """
        self._check_finder_rights()
        started = time.monotonic()
        config = self._config()
        language = detect_language(message or '') if (message or '').strip() else _user_language(self.env)
        meta = {'ai_used': False, 'provider': config['provider'], 'model': '', 'estimated': True}

        try:
            document = load_document(filename, data)
        except DocumentError as exc:
            meta['error'] = exc.kind
            return self._document_response(language, DOCUMENT_TEXTS[exc.kind][language], None, [], meta)

        extraction, meta = self._extract_items(config, document, meta)
        if extraction is None:
            reply = DOCUMENT_TEXTS['needs_ai' if document['kind'] == 'image' else 'no_text'][language]
            meta['duration_ms'] = int((time.monotonic() - started) * 1000)
            self._log_document(document, [], meta, language)
            return self._document_response(language, reply, _document_header(document, None), [], meta)
        if extraction.get('language'):
            language = extraction['language']

        engine = ProductFinderEngine(self.env, self.env['construction.finder.term']._get_index(), config['max_candidates'])
        items = []
        all_results = []
        for item in extraction['items']:
            query = item['normalized_query'] or item['description']
            understanding = engine.understand(query, None)
            results = engine.find(understanding)[:DOCUMENT_MATCHES_PER_LINE] if understanding['intent'] != 'unclear' else []
            if not results and item['normalized_query'] and item['description'] != query:
                understanding = engine.understand(item['description'], None)
                results = engine.find(understanding)[:DOCUMENT_MATCHES_PER_LINE]
            for result in results:
                result['reasons'] = self._reason_labels(result['reasons'], language)
            all_results.extend(results)
            items.append({**item, 'query': query, 'results': results})
        self._add_stock(all_results, config, limit=len(all_results))
        for item in items:
            item['matches'] = [self._card(r) for r in item.pop('results')]
            item['best_score'] = item['matches'][0]['score'] if item['matches'] else 0

        matched = sum(1 for item in items if item['best_score'] >= SIMILAR_THRESHOLD)
        if not items:
            reply = DOCUMENT_TEXTS['no_items'][language]
        else:
            reply = DOCUMENT_TEXTS['read'][language].format(count=len(items), matched=matched)
        meta['duration_ms'] = int((time.monotonic() - started) * 1000)
        self._log_document(document, items, meta, language)
        return self._document_response(language, reply, _document_header(document, extraction), items, meta)

    @api.model
    def _extract_items(self, config, document, meta):
        """The model when there is one, the PDF's text layer otherwise.
        Returns ``(extraction or None, meta)``."""
        if config['provider'] != 'none' and config['ai_mode'] != 'off':
            provider = get_provider(config)
            meta.update({'provider': provider.key, 'model': provider.model})
            try:
                extraction = validate_extraction(provider.extract_items(document))
                if extraction is None:
                    raise ProviderError('invalid', 'the extraction was not an object')
                meta.update({'ai_used': True, 'usage': provider.usage})
                return extraction, meta
            except ProviderError as exc:
                _logger.warning("product finder: %s provider failed reading %s (%s): %s",
                                provider.key, document['name'], exc.kind, exc)
                meta['ai_error'] = exc.kind
                meta['ai_error_message'] = str(exc)[:300]
            except Exception:  # noqa: BLE001 - fall through to the text layer
                _logger.exception("product finder: %s provider raised reading %s", provider.key, document['name'])
                meta['ai_error'] = 'unexpected'
                meta['ai_error_message'] = 'unexpected error, see the server log'
        if document['kind'] == 'pdf':
            items = guess_items_from_text(pdf_text_lines(document['data']))
            if items:
                return {'language': None, 'document_type': 'other', 'supplier': '', 'reference': '', 'items': items}, meta
        return None, meta

    @api.model
    def _document_response(self, language, reply, header, items, meta):
        return {
            'language': language,
            'reply': reply,
            'document': header,
            'items': items,
            'meta': meta,
        }

    @api.model
    def _log_document(self, document, items, meta, language):
        usage = meta.get('usage') or {}
        if meta.get('ai_error') and not items:
            status = 'ai_error'
        elif items:
            status = 'ok'
        else:
            status = 'empty'
        try:
            self.env['construction.finder.log'].create({
                'query': f"[{document['kind']}] {document['name']}"[:500],
                'normalized_query': f"{len(items)} line(s)",
                'language': language,
                'intent': 'document',
                'result_count': sum(len(item['matches']) for item in items),
                'ai_used': meta.get('ai_used', False),
                'provider': meta.get('provider') if meta.get('ai_used') or meta.get('ai_error') else '',
                'model': meta.get('model', ''),
                'status': status,
                'error_code': meta.get('ai_error', ''),
                'error_message': meta.get('ai_error_message', ''),
                'duration_ms': meta.get('duration_ms', 0),
                'input_tokens': usage.get('input_tokens', 0),
                'output_tokens': usage.get('output_tokens', 0),
            })
        except Exception:  # noqa: BLE001
            _logger.exception("product finder: could not write the document log")

    # ------------------------------------------------------------------
    # Language model
    # ------------------------------------------------------------------
    @api.model
    def _wants_ai(self, config, understanding, results):
        if config['provider'] == 'none' or config['ai_mode'] == 'off':
            return False
        if config['ai_mode'] == 'always':
            return True
        top = results[0]['score'] if results else 0
        if top < config['ai_threshold']:
            return True
        # Words the terminology does not know are the model's job - unless they
        # are internal references, which the database already answered.
        unknown = [t for t in understanding['unknown'] if t not in understanding['codes']]
        return any(is_arabic_token(t) for t in unknown) or len(unknown) >= 2 or understanding['intent'] == 'unclear'

    @api.model
    def _with_ai(self, config, engine, understanding, results, meta):
        provider = get_provider(config)
        meta.update({'provider': provider.key, 'model': provider.model})
        candidates = results[:config['ai_candidates']]
        payload = {
            'question': understanding['query'],
            'language': understanding['language'],
            'engine': {
                'normalized': understanding['normalized'],
                'concepts': {kind: [engine.index['concepts'][k]['name'] for k in keys]
                             for kind, keys in understanding['concepts'].items() if keys},
                'specs': [s[2] for s in understanding['specs']],
                'unrecognised_words': understanding['unknown'],
                'is_followup': understanding['followup'],
            },
            'candidates': [{'id': c['id'], 'name': c['name'], 'code': c['default_code'], 'category': c['category']}
                           for c in candidates],
        }
        try:
            raw = provider.analyze(payload)
            analysis = validate_analysis(raw, [c['id'] for c in candidates])
            if analysis is None:
                raise ProviderError('invalid', 'the analysis was not an object')
        except ProviderError as exc:
            _logger.warning("product finder: %s provider failed (%s): %s", provider.key, exc.kind, exc)
            meta['ai_error'] = exc.kind
            meta['ai_error_message'] = str(exc)[:300]
            return results, understanding, meta
        except Exception:  # noqa: BLE001 - the assistant must answer even when the provider does not
            _logger.exception("product finder: %s provider raised", provider.key)
            meta['ai_error'] = 'unexpected'
            meta['ai_error_message'] = 'unexpected error, see the server log'
            return results, understanding, meta

        meta.update({'ai_used': True, 'usage': provider.usage})
        if analysis['language']:
            understanding['language'] = analysis['language']
        if analysis['clarification']:
            meta['clarification'] = analysis['clarification']
        if analysis['reply']:
            meta['reply'] = analysis['reply']

        # A second database pass on the model's English reading, when the first
        # pass was weak. Never a second model call.
        top = results[0]['score'] if results else 0
        refined = analysis['normalized_query']
        if refined and top < config['ai_threshold'] and refined != understanding['normalized']:
            refined_understanding = engine.understand(refined, None)
            known = {r['id']: r for r in results}
            for result in engine.find(refined_understanding):
                existing = known.get(result['id'])
                if existing is None:
                    result['score'] = result['engine_score'] = int(result['engine_score'] * 0.9)
                    results.append(result)
                elif result['engine_score'] > existing['engine_score']:
                    existing['engine_score'] = existing['score'] = result['engine_score']
                    existing['reasons'] = result['reasons']
            for kind, keys in refined_understanding['concepts'].items():
                for key in keys:
                    if key not in understanding['concepts'][kind]:
                        understanding['concepts'][kind].append(key)

        rated = {item['id']: item for item in analysis['ranking']}
        sent = {c['id'] for c in candidates}
        for result in results:
            item = rated.get(result['id'])
            if item:
                result['score'] = int(round(0.6 * item['score'] + 0.4 * result['engine_score']))
                if item['reason']:
                    result['reasons'] = [('ai', item['reason'])] + result['reasons'][:4]
            elif result['id'] in sent and rated:
                # Shown to the model and left out of its ranking: a mild demotion,
                # never a disappearance - the database still found it.
                result['score'] = int(result['engine_score'] * 0.85)
        results.sort(key=lambda r: (-r['score'], r['name']))
        return results, understanding, meta

    # ------------------------------------------------------------------
    # Response building
    # ------------------------------------------------------------------
    @api.model
    def _add_stock(self, results, config, limit=TOP_WITH_STOCK):
        if not config['show_stock'] or not results:
            return
        top = results[:limit]
        products = self.env['product.template'].browse([r['id'] for r in top]).with_company(self.env.company)
        try:
            quantities = {p.id: p.qty_available for p in products if p.is_storable}
        except Exception:  # noqa: BLE001 - stock is a courtesy, not the answer
            _logger.exception("product finder: stock lookup failed")
            return
        for result in top:
            if result['id'] in quantities:
                result['qty_available'] = quantities[result['id']]

    @api.model
    def _reason_labels(self, reasons, language):
        labels = []
        for kind, value in reasons:
            template = REASON_LABELS.get(kind)
            if template:
                labels.append(template[language].format(value))
        return labels

    @api.model
    def _clarification(self, engine, understanding, results, language):
        options = engine.clarification_options(understanding, results)
        if not options:
            return None
        names = [(o['name_ar'] if language == 'ar' and o['name_ar'] else o['name']) for o in options]
        joiner = " أو " if language == 'ar' else " or "
        return TEXTS['clarify'][language].format(options=joiner.join(names))

    @api.model
    def _reply(self, understanding, results, language):
        if understanding['intent'] == 'unclear':
            return TEXTS['unclear'][language]
        if not results:
            return TEXTS['empty'][language]
        if understanding['intent'] == 'category' and results[0]['tier'] == 'category':
            return TEXTS['category'][language]
        if results[0]['score'] >= BEST_THRESHOLD:
            count = sum(1 for r in results if r['score'] >= SIMILAR_THRESHOLD)
            return TEXTS['found'][language].format(count=count)
        return TEXTS['closest'][language]

    @api.model
    def _group(self, results, language):
        """Best / similar / same category when there is enough to group,
        one flat list otherwise."""
        visible = [r for r in results if r['score'] >= CLOSEST_THRESHOLD or r['tier'] == 'category']
        if not visible:
            return []
        if len(visible) < MIN_RESULTS_FOR_GROUPS or visible[0]['score'] < BEST_THRESHOLD:
            key = 'results' if visible[0]['score'] >= BEST_THRESHOLD else 'closest'
            return [self._group_dict(key, visible[:GROUP_SIZES['closest']], language)]
        best = [r for r in visible if r['score'] >= BEST_THRESHOLD][:GROUP_SIZES['best']]
        similar = [r for r in visible if SIMILAR_THRESHOLD <= r['score'] < BEST_THRESHOLD][:GROUP_SIZES['similar']]
        category = [r for r in visible if r['score'] < SIMILAR_THRESHOLD and r['tier'] == 'category'][:GROUP_SIZES['category']]
        groups = [self._group_dict('best', best, language)]
        if similar:
            groups.append(self._group_dict('similar', similar, language))
        if category:
            groups.append(self._group_dict('category', category, language))
        return groups

    @api.model
    def _group_dict(self, key, results, language):
        return {'key': key, 'label': GROUP_LABELS[key][language], 'results': [self._card(r) for r in results]}

    @api.model
    def _card(self, result):
        company = self.env['res.company'].browse(result['company_id']).name if result['company_id'] else ''
        return {
            'id': result['id'],
            'name': result['name'],
            'default_code': result['default_code'],
            'category': result['category'],
            'type': result['type'],
            'uom': result['uom'],
            'company': company,
            'score': result['score'],
            'reasons': result['reasons'][:5],
            'specs': {k: str(v)[:80] for k, v in list(result.get('specs', {}).items())[:4]},
            'qty_available': result.get('qty_available'),
        }

    @api.model
    def _response(self, language, reply, clarification, groups, understanding, meta):
        return {
            'language': language,
            'reply': reply,
            'clarification': clarification,
            'groups': groups,
            'understanding': understanding,
            'meta': meta,
        }

    # ------------------------------------------------------------------
    # Log
    # ------------------------------------------------------------------
    @api.model
    def _log(self, message, understanding, results, meta):
        usage = meta.get('usage') or {}
        if meta.get('ai_error'):
            status = 'ai_error'
        elif results:
            status = 'ok'
        else:
            status = 'empty'
        try:
            self.env['construction.finder.log'].create({
                'query': message,
                'normalized_query': understanding['normalized'][:500],
                'language': understanding['language'],
                'intent': understanding['intent'],
                'result_count': len(results),
                'ai_used': meta.get('ai_used', False),
                'provider': meta.get('provider') if meta.get('ai_used') or meta.get('ai_error') else '',
                'model': meta.get('model', ''),
                'status': status,
                'error_code': meta.get('ai_error', ''),
                'error_message': meta.get('ai_error_message', ''),
                'duration_ms': meta.get('duration_ms', 0),
                'input_tokens': usage.get('input_tokens', 0),
                'output_tokens': usage.get('output_tokens', 0),
            })
        except Exception:  # noqa: BLE001 - a log line must never cost the user the answer
            _logger.exception("product finder: could not write the search log")


def _document_header(document, extraction):
    header = {'name': document['name'], 'kind': document['kind'], 'pages': document['pages']}
    if extraction:
        header.update({
            'document_type': extraction['document_type'],
            'supplier': extraction['supplier'],
            'reference': extraction['reference'],
            'item_count': len(extraction['items']),
        })
    return header


def _user_language(env):
    return 'ar' if (env.user.lang or '').startswith('ar') else 'en'


def _to_int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_float(value, default):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default
