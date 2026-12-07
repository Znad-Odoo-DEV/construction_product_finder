# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import FinderCase


@tagged('post_install', '-at_install', 'construction_product_finder')
class TestEngine(FinderCase):

    def test_exact_english(self):
        response = self.ask("Copper cable 4 core 10mm")
        self.assertEqual(self.top(response)[0], self.p_cu4c10.id)
        self.assertIn(self.p_cu4c10b.id, self.top(response, 2))
        self.assertEqual(response['language'], 'en')
        best = response['groups'][0]
        self.assertEqual(best['key'], 'best')
        self.assertGreaterEqual(best['results'][0]['score'], 65)

    def test_exact_arabic(self):
        response = self.ask("بدي كبل نحاس 4 كور 10 ملم")
        self.assertEqual(response['language'], 'ar')
        self.assertEqual(self.top(response)[0], self.p_cu4c10.id)
        ids = self.ids(response)
        # The wrong size and the wrong material rank below the right cable.
        self.assertLess(ids.index(self.p_cu4c10.id), ids.index(self.p_cu4c16.id))
        self.assertLess(ids.index(self.p_cu4c10.id), ids.index(self.p_al4c10.id))

    def test_arabic_indic_numerals(self):
        response = self.ask("كبل نحاس ٤ كور ١٠ ملم")
        self.assertEqual(self.top(response)[0], self.p_cu4c10.id)

    def test_mixed_language(self):
        response = self.ask("كبل نحاس 4 core 10 ملم")
        self.assertEqual(self.top(response)[0], self.p_cu4c10.id)
        response = self.ask("PVC كوع 2 انش")
        self.assertEqual(self.top(response)[0], self.p_pvc_elbow.id)

    def test_colloquial(self):
        response = self.ask("بدي كوع بي في سي تنين إنش")
        self.assertEqual(self.top(response)[0], self.p_pvc_elbow.id)
        response = self.ask("عطيني كبل نحاس أربع كور عشرة ميلي")
        self.assertEqual(self.top(response)[0], self.p_cu4c10.id)

    def test_partial(self):
        response = self.ask("copper cable")
        ids = self.ids(response)
        self.assertIn(self.p_cu4c10.id, ids)
        self.assertIn(self.p_cu_wire.id, ids)      # "wire" is a synonym of cable
        self.assertNotIn(self.p_pvc_elbow.id, ids)

    def test_synonyms_and_similar(self):
        response = self.ask("copper electrical wire 2.5 sqmm")
        self.assertEqual(self.top(response)[0], self.p_cu_wire.id)
        response = self.ask("خشب كونتر 18 ملم")
        self.assertEqual(self.top(response)[0], self.p_ply18.id)
        ids = self.ids(response)
        self.assertLess(ids.index(self.p_ply18.id), ids.index(self.p_ply12.id))

    def test_specifications(self):
        self.assertEqual(self.top(self.ask("M16 anchor bolt"))[0], self.p_anchor.id)
        self.assertEqual(self.top(self.ask("GI sheet 1.2mm"))[0], self.p_gi_sheet.id)
        self.assertEqual(self.top(self.ask("LED panel light 60x60"))[0], self.p_led.id)
        self.assertEqual(self.top(self.ask("HVAC flexible duct 12 inch"))[0], self.p_duct.id)
        self.assertEqual(self.top(self.ask("تراي كابل مجلفن ٣٠٠ ملم"))[0], self.p_tray.id)
        self.assertEqual(self.top(self.ask("Cement board 12mm"))[0], self.p_cement_board.id)
        self.assertEqual(self.top(self.ask("لوح جبس مقاوم للرطوبة"))[0], self.p_gypsum_mr.id)

    def test_fire_door(self):
        response = self.ask("بدي باب خشب مقاوم للحريق 90 دقيقة")
        self.assertEqual(self.top(response)[0], self.p_fire_door.id)
        response = self.ask("fire rated wooden door 90 minutes")
        self.assertEqual(self.top(response)[0], self.p_fire_door.id)

    def test_internal_reference(self):
        response = self.ask("PL-PPR-ELB-2")
        self.assertEqual(self.top(response)[0], self.p_ppr_elbow.id)
        self.assertGreaterEqual(response['groups'][0]['results'][0]['score'], 80)
        self.assertEqual(response['understanding']['intent'], 'reference')

    def test_category_request(self):
        response = self.ask("شو عندكم مواد للتكييف؟")
        self.assertEqual(response['understanding']['intent'], 'category')
        ids = self.ids(response)
        self.assertTrue(ids)
        self.assertTrue(set(ids) <= {self.p_duct.id, self.p_duct10.id, self.p_diffuser.id})
        response = self.ask("electrical materials")
        self.assertIn(self.p_cu4c10.id, self.ids(response))

    def test_no_results(self):
        response = self.ask("بدي مادة XYZ 123")
        self.assertEqual(response['groups'], [])
        self.assertIn("ما لقيت", response['reply'])
        response = self.ask("qwertyuiop zzz")
        self.assertEqual(response['groups'], [])

    def test_ambiguous_asks_for_material(self):
        response = self.ask("بدي كوع")
        self.assertTrue(response['clarification'])
        for word in ('PVC', 'PPR', 'مجلفن'):
            self.assertIn(word, response['clarification'])
        # The elbows are still listed: a question is not a refusal.
        self.assertTrue(set(self.ids(response)) >= {self.p_pvc_elbow.id, self.p_ppr_elbow.id, self.p_gi_elbow.id})

    def test_followup_refines(self):
        first = self.ask("بدي كبل نحاس")
        self.assertIn(self.p_cu2c10.id, self.ids(first))
        second = self.ask("4 كور", {'understanding': first['understanding']})
        self.assertTrue(second['understanding']['followup'])
        ids = self.ids(second)
        self.assertIn(self.p_cu4c10.id, ids)
        self.assertLess(ids.index(self.p_cu4c10.id), ids.index(self.p_cu2c10.id))
        third = self.ask("10 ملم", {'understanding': second['understanding']})
        self.assertEqual(self.top(third)[0], self.p_cu4c10.id)
        ids = self.ids(third)
        self.assertLess(ids.index(self.p_cu4c10.id), ids.index(self.p_cu4c16.id))

    def test_followup_size_replaces_size(self):
        first = self.ask("copper cable 4 core 16mm")
        second = self.ask("10mm", {'understanding': first['understanding']})
        specs = [tuple(s) for s in second['understanding']['specs']]
        self.assertIn(('10', 'mm', '10mm'), specs)
        self.assertNotIn(('16', 'mm', '16mm'), specs)
        self.assertEqual(self.top(second)[0], self.p_cu4c10.id)

    def test_hostile_previous_context_is_ignored(self):
        """The previous turn comes from the browser; garbage in it must not
        reach the engine."""
        first = self.ask("copper cable 4 core 10mm")
        bogus = {
            'concepts': {'product_type': ['product_type:nothing:0', 42], 'material': 'x', 'evil': ['y']},
            'specs': [['4', 'core'], 'z', ['a' * 100, 'mm', 'x'], None],
            'unknown': [None, 'x' * 1000, 'ok'],
            'codes': 5,
        }
        response = self.ask("16mm", {'understanding': bogus})
        self.assertIsInstance(response['groups'], list)
        response = self.ask("16mm", {'understanding': {**first['understanding'], **bogus}})
        self.assertIsInstance(response['groups'], list)
        response = self.ask("16mm", {'understanding': 'not a dict'})
        self.assertIsInstance(response['groups'], list)

    def test_new_product_is_not_a_followup(self):
        first = self.ask("copper cable 4 core 10mm")
        second = self.ask("PVC elbow 2 inch", {'understanding': first['understanding']})
        self.assertFalse(second['understanding']['followup'])
        self.assertEqual(self.top(second)[0], self.p_pvc_elbow.id)

    def test_similar_group(self):
        response = self.ask("عطيني مواد تشبه PVC Elbow 2 inch")
        self.assertEqual(self.top(response)[0], self.p_pvc_elbow.id)
        ids = self.ids(response)
        self.assertIn(self.p_pvc_tee.id, ids)
        self.assertIn(self.p_ppr_elbow.id, ids)

    def test_typo_tolerance_with_trigram(self):
        if not self.registry.has_trigram:
            self.skipTest("pg_trgm is not installed on this database")
        response = self.ask("marine plywod 18mm")
        self.assertIn(self.p_ply18.id, self.ids(response))
        response = self.ask("flexibel duct")
        self.assertIn(self.p_duct.id, self.ids(response))

    def test_archived_excluded(self):
        response = self.ask("copper cable 4 core 10mm")
        self.assertNotIn(self.p_archived.id, self.ids(response))

    def test_cards_carry_evidence(self):
        response = self.ask("copper cable 4 core 10mm")
        card = response['groups'][0]['results'][0]
        self.assertEqual(card['default_code'], 'CAB-CU-4C-10')
        self.assertIn('Cables', card['category'])
        self.assertTrue(card['uom'])
        self.assertTrue(card['reasons'])
        self.assertTrue(any('4core' in r for r in card['reasons']))
        self.assertTrue(response['meta']['estimated'])
        self.assertFalse(response['meta']['ai_used'])

    def test_empty_message(self):
        response = self.ask("   ")
        self.assertEqual(response['groups'], [])
        self.assertTrue(response['reply'])

    def test_log_written(self):
        Log = self.env['construction.finder.log']
        before = Log.sudo().search_count([])
        self.ask("copper cable 4 core 10mm")
        line = Log.sudo().search([], order='id desc', limit=1)
        self.assertEqual(Log.sudo().search_count([]), before + 1)
        self.assertEqual(line.user_id, self.user)
        self.assertEqual(line.query, "copper cable 4 core 10mm")
        self.assertEqual(line.status, 'ok')
        self.assertGreater(line.result_count, 0)
        self.assertFalse(line.ai_used)

    def test_terminology_is_live(self):
        self.env['construction.finder.term'].create({
            'name': 'diffuser', 'kind': 'product_type', 'domain_key': 'mechanical',
            'synonyms': 'diffuser\nناشر\nمخرج هوا',
        })
        response = self.ask("مخرج هوا 600x600")
        self.assertEqual(self.top(response)[0], self.p_diffuser.id)



@tagged('post_install', '-at_install', 'construction_product_finder')
class TestCustomFields(FinderCase):
    """A custom x_ field on the product is discovered and searched.

    The field is created once for the class: a manual field changes the
    registry, and a per-test savepoint would leave the field without its
    column for the tests that follow. Odoo's TransactionCase sets the
    registry back once the class cursor is closed; resetting it earlier, on a
    second cursor while the class transaction still holds the new column,
    can wait forever on another module's view of the product table."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.model.fields'].create({
            'name': 'x_finder_brand', 'ttype': 'char', 'field_description': 'Brand',
            'model_id': cls.env['ir.model']._get_id('product.template'), 'state': 'manual',
        })
        cls.p_tray.write({'x_finder_brand': 'Legrand Swifts'})

    def test_custom_field_is_discovered(self):
        from ..services.engine import ProductFinderEngine
        engine = ProductFinderEngine(self.env, self.env['construction.finder.term']._get_index())
        self.assertIn('x_finder_brand', engine.custom_fields)
        self.assertIn('x_finder_brand', engine.search_fields)

    def test_custom_field_is_searched(self):
        response = self.ask("swifts tray")
        self.assertEqual(self.top(response)[0], self.p_tray.id)
        card = response['groups'][0]['results'][0]
        self.assertEqual(card['specs'].get('x_finder_brand'), 'Legrand Swifts')
