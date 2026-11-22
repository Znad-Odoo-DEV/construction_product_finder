# -*- coding: utf-8 -*-
from odoo.tests import HttpCase, tagged


@tagged('post_install', '-at_install', 'construction_product_finder', 'construction_product_finder_ui')
class TestUI(HttpCase):
    """The browser path: icon, panel, an Arabic question, a follow-up, Open Product."""

    def setUp(self):
        super().setUp()
        category = self.env['product.category'].create({'name': 'Cables'})
        for name, code in (
            ('Copper Cable 4C x 10mm²', 'CAB-CU-4C-10'),
            ('Copper Cable 4C x 16mm²', 'CAB-CU-4C-16'),
            ('Aluminium Cable 4C x 10mm²', 'CAB-AL-4C-10'),
        ):
            self.env['product.template'].create({
                'name': name, 'default_code': code, 'categ_id': category.id, 'type': 'consu'})
        admin = self.env.ref('base.user_admin')
        admin.write({
            'group_ids': [(4, self.env.ref('construction_product_finder.group_finder_user').id)],
            'construction_finder_enabled': True,
        })
        self.env['ir.config_parameter'].sudo().set_param('construction_product_finder.provider', 'none')

    def test_finder_tour(self):
        self.start_tour('/odoo', 'construction_product_finder_tour', login='admin')
