# -*- coding: utf-8 -*-
import time

from odoo.tests import tagged

from ..services.engine import ProductFinderEngine
from .common import FinderCase


@tagged('post_install', '-at_install', 'construction_product_finder', 'construction_product_finder_perf')
class TestPerformance(FinderCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        materials = ['Copper', 'Aluminium', 'PVC', 'GI', 'PPR', 'Steel', 'MDF', 'Plywood']
        types = ['Cable', 'Pipe', 'Elbow', 'Tray', 'Board', 'Door', 'Bolt', 'Sheet', 'Duct', 'Valve']
        sizes = ['6', '10', '16', '25', '35', '50', '2', '3', '4', '12', '18', '25']
        values = []
        n = 0
        for material in materials:
            for kind in types:
                for size in sizes:
                    for core in ('2C', '4C', '3C', '1C'):
                        n += 1
                        values.append({
                            'name': f'{material} {kind} {core} x {size}mm² Lot {n}',
                            'default_code': f'PERF-{n:05d}',
                            'categ_id': cls.cat_cables.id if kind == 'Cable' else cls.cat_civil.id,
                            'type': 'consu',
                        })
        cls.bulk = cls.env['product.template'].create(values)
        cls.env['ir.config_parameter'].sudo().set_param('construction_product_finder.max_candidates', '300')

    def test_candidate_cap_holds(self):
        self.assertGreater(len(self.bulk), 3000)
        engine = ProductFinderEngine(self.env(user=self.user), self.env['construction.finder.term']._get_index(), 300)
        understanding = engine.understand("copper cable")
        candidates = engine._collect(understanding)
        self.assertLessEqual(len(candidates), 300)
        understanding = engine.understand("cable")   # thousands match; still capped
        self.assertLessEqual(len(engine._collect(understanding)), 300)

    def test_large_catalogue_is_fast(self):
        self.env.invalidate_all()
        started = time.monotonic()
        response = self.ask("copper cable 4 core 10mm")
        elapsed = time.monotonic() - started
        self.assertTrue(self.ids(response))
        self.assertEqual(self.top(response)[0], self.p_cu4c10.id)
        # Generous on purpose: a shared CI box is slower than production, and
        # the point is the order of magnitude, not the exact number.
        self.assertLess(elapsed, 8.0, f"search took {elapsed:.2f}s on {len(self.bulk)} products")

    def test_query_count_is_bounded(self):
        """The search is a handful of statements, not one per product."""
        engine = ProductFinderEngine(self.env(user=self.user), self.env['construction.finder.term']._get_index(), 300)
        understanding = engine.understand("aluminium tray 4 core 16mm")
        self.env.invalidate_all()
        with self.assertQueryCount(__system__=60):
            engine.find(understanding)

    def test_broad_query_stays_bounded(self):
        started = time.monotonic()
        response = self.ask("cable")
        elapsed = time.monotonic() - started
        self.assertTrue(response['groups'])
        total = sum(len(g['results']) for g in response['groups'])
        self.assertLessEqual(total, 26)
        self.assertLess(elapsed, 8.0)
