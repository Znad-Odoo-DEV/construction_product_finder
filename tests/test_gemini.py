# -*- coding: utf-8 -*-
import json
from unittest.mock import MagicMock, patch

import requests

from odoo.tests import tagged

from ..services.ai_provider import ANALYSIS_SCHEMA, EXTRACTION_SCHEMA, GeminiProvider, ProviderError, gemini_schema
from .common import FinderCase


def fake_response(status=200, payload=None, text=''):
    response = MagicMock()
    response.status_code = status
    response.text = text or json.dumps(payload or {})
    response.json.return_value = payload if payload is not None else json.loads(text or '{}')
    return response


def gemini_reply(obj, prompt_tokens=800, output_tokens=120):
    return fake_response(200, {
        'candidates': [{'content': {'parts': [{'text': json.dumps(obj)}]}, 'finishReason': 'STOP'}],
        'usageMetadata': {'promptTokenCount': prompt_tokens, 'candidatesTokenCount': output_tokens},
    })


@tagged('post_install', '-at_install', 'construction_product_finder')
class TestGeminiProvider(FinderCase):

    def provider(self, **overrides):
        config = {'provider': 'gemini', 'api_key': 'g-key', 'model': '', 'timeout': 5, 'effort': 'medium'}
        config.update(overrides)
        return GeminiProvider(config)

    def test_schema_dialect(self):
        schema = gemini_schema(EXTRACTION_SCHEMA)
        self.assertEqual(schema['type'], 'OBJECT')
        self.assertNotIn('additionalProperties', schema)
        items = schema['properties']['items']
        self.assertEqual(items['type'], 'ARRAY')
        quantity = items['items']['properties']['quantity']
        self.assertEqual(quantity, {'type': 'NUMBER', 'nullable': True})
        self.assertEqual(schema['properties']['language']['enum'], ['ar', 'en'])
        clarification = gemini_schema(ANALYSIS_SCHEMA)['properties']['clarification']
        self.assertEqual(clarification, {'type': 'STRING', 'nullable': True})

    def test_default_model_and_missing_key(self):
        self.assertEqual(self.provider().model, 'gemini-3.6-flash')
        self.assertEqual(self.provider(model='gemini-2.5-pro').model, 'gemini-2.5-pro')
        with self.assertRaises(ProviderError) as caught:
            self.provider(api_key='').analyze({})
        self.assertEqual(caught.exception.kind, 'config')

    def test_analyze_request_and_response(self):
        expected = {'language': 'ar', 'intent': 'product_search', 'normalized_query': 'copper cable',
                    'filters': {'product_type': 'cable', 'material': 'copper', 'specs': []},
                    'ranking': [{'id': 1, 'score': 90, 'reason': 'ok'}], 'clarification': None, 'reply': 'تمام'}
        with patch('requests.post', return_value=gemini_reply(expected)) as post:
            provider = self.provider(effort='low')
            result = provider.analyze({'question': 'كبل نحاس', 'candidates': [{'id': 1}]})
        self.assertEqual(result, expected)
        self.assertEqual(provider.usage['input_tokens'], 800)
        args, kwargs = post.call_args
        self.assertIn('/models/gemini-3.6-flash:generateContent', args[0])
        self.assertEqual(kwargs['headers']['x-goog-api-key'], 'g-key')
        body = kwargs['json']
        self.assertEqual(body['generationConfig']['responseMimeType'], 'application/json')
        self.assertEqual(body['generationConfig']['responseSchema']['type'], 'OBJECT')
        self.assertNotIn('thinkingConfig', body['generationConfig'])
        self.assertIn('كبل نحاس', body['contents'][0]['parts'][0]['text'])
        self.assertTrue(body['systemInstruction']['parts'][0]['text'])

    def test_extract_items_sends_inline_data(self):
        reply = {'language': 'en', 'document_type': 'quotation', 'supplier': 'ABC', 'reference': 'Q1',
                 'items': [{'line_no': 1, 'description': 'PVC Elbow 2"', 'quantity': 40, 'unit': 'pcs', 'normalized_query': 'pvc elbow 2 inch'}]}
        with patch('requests.post', return_value=gemini_reply(reply)) as post:
            result = self.provider().extract_items({'kind': 'pdf', 'mimetype': 'application/pdf', 'data': b'%PDF-1.4 x', 'name': 'q.pdf'})
        self.assertEqual(result['items'][0]['description'], 'PVC Elbow 2"')
        parts = post.call_args.kwargs['json']['contents'][0]['parts']
        self.assertEqual(parts[0]['inlineData']['mimeType'], 'application/pdf')
        self.assertIn('q.pdf', parts[1]['text'])
        self.assertGreaterEqual(post.call_args.kwargs['timeout'], 90)

    def test_error_mapping(self):
        cases = [
            (fake_response(401, {'error': {'message': 'API key not valid'}}), 'auth'),
            (fake_response(403, {'error': {'message': 'forbidden'}}), 'auth'),
            (fake_response(429, {'error': {'message': 'quota'}}), 'rate_limit'),
            (fake_response(500, {'error': {'message': 'boom'}}), 'server'),
            (fake_response(400, {'error': {'message': 'bad schema'}}), 'invalid'),
            (fake_response(200, {'promptFeedback': {'blockReason': 'SAFETY'}}), 'invalid'),
            (fake_response(200, {'candidates': []}), 'invalid'),
            (fake_response(200, {'candidates': [{'content': {'parts': [{'text': 'not json'}]}}]}), 'invalid'),
        ]
        for response, kind in cases:
            with patch('requests.post', return_value=response):
                with self.assertRaises(ProviderError) as caught:
                    self.provider().analyze({})
            self.assertEqual(caught.exception.kind, kind, response.text)
        for exc, kind in ((requests.Timeout('slow'), 'timeout'), (requests.ConnectionError('down'), 'network')):
            with patch('requests.post', side_effect=exc):
                with self.assertRaises(ProviderError) as caught:
                    self.provider().analyze({})
            self.assertEqual(caught.exception.kind, kind)

    def test_check(self):
        empty = {'language': 'en', 'document_type': 'other', 'supplier': '', 'reference': '', 'items': []}
        with patch('requests.get', return_value=fake_response(200, {'displayName': 'Gemini 2.5 Flash'})) as get, \
                patch('requests.post', return_value=gemini_reply(empty)) as post:
            info = self.provider().check()
        self.assertEqual(info, {'model': 'gemini-3.6-flash', 'display_name': 'Gemini 2.5 Flash'})
        self.assertIn('/models/gemini-3.6-flash', get.call_args.args[0])
        # The check also proves the extraction schema is accepted.
        self.assertEqual(post.call_args.kwargs['json']['generationConfig']['responseSchema']['type'], 'OBJECT')
        bad_key = fake_response(400, {'error': {'code': 400, 'message': 'API key not valid. Please pass a valid API key.',
                                                'status': 'INVALID_ARGUMENT',
                                                'details': [{'reason': 'API_KEY_INVALID'}]}})
        with patch('requests.get', return_value=bad_key):
            with self.assertRaises(ProviderError) as caught:
                self.provider().check()
        self.assertEqual(caught.exception.kind, 'auth')
        with patch('requests.get', return_value=fake_response(404, {'error': {'message': 'not found'}})):
            with self.assertRaises(ProviderError) as caught:
                self.provider(model='gemini-9').check()
        self.assertEqual(caught.exception.kind, 'invalid')
        with patch('requests.get', return_value=fake_response(403, {'error': {'message': 'bad key'}})):
            with self.assertRaises(ProviderError) as caught:
                self.provider().check()
        self.assertEqual(caught.exception.kind, 'auth')

    def test_end_to_end_through_ask(self):
        params = self.env['ir.config_parameter'].sudo()
        params.set_param('construction_product_finder.provider', 'gemini')
        params.set_param('construction_product_finder.api_key', 'g-key')
        params.set_param('construction_product_finder.ai_mode', 'always')
        reply = {'language': 'ar', 'intent': 'product_search', 'normalized_query': 'copper cable 4 core 10 sqmm',
                 'filters': {'product_type': 'cable', 'material': 'copper', 'specs': ['4 core', '10 sqmm']},
                 'ranking': [{'id': self.p_cu4c10.id, 'score': 95, 'reason': 'exact'}], 'clarification': None,
                 'reply': 'هذا هو الكبل المطلوب.'}
        with patch('requests.post', return_value=gemini_reply(reply)):
            response = self.ask("بدي كبل نحاس 4 كور 10 ملم")
        self.assertTrue(response['meta']['ai_used'])
        self.assertEqual(response['meta']['provider'], 'gemini')
        self.assertEqual(response['meta']['model'], 'gemini-3.6-flash')
        self.assertEqual(response['reply'], 'هذا هو الكبل المطلوب.')
        self.assertEqual(self.top(response)[0], self.p_cu4c10.id)
        line = self.env['construction.finder.log'].sudo().search([], order='id desc', limit=1)
        self.assertEqual((line.provider, line.model, line.input_tokens), ('gemini', 'gemini-3.6-flash', 800))
