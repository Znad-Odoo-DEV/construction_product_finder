# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase


class FinderCase(TransactionCase):
    """A small catalogue that looks like the real one: English names with
    supplier-style specs, a few categories, two companies, and users with
    and without the group."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, lang='en_US', tracking_disable=True))
        Category = cls.env['product.category']
        cls.cat_all = cls.env.ref('product.product_category_goods')
        cls.cat_elec = Category.create({'name': 'Electrical', 'parent_id': cls.cat_all.id})
        cls.cat_cables = Category.create({'name': 'Cables', 'parent_id': cls.cat_elec.id})
        cls.cat_hvac = Category.create({'name': 'HVAC & Air Conditioning', 'parent_id': cls.cat_all.id})
        cls.cat_plumb = Category.create({'name': 'Plumbing', 'parent_id': cls.cat_all.id})
        cls.cat_wood = Category.create({'name': 'Wood Materials', 'parent_id': cls.cat_all.id})
        cls.cat_civil = Category.create({'name': 'Civil / Fasteners', 'parent_id': cls.cat_all.id})

        cls.company_b = cls.env['res.company'].create({'name': 'Company B'})

        def product(name, code, categ, **extra):
            values = {'name': name, 'default_code': code, 'categ_id': categ.id, 'type': 'consu'}
            values.update(extra)
            return cls.env['product.template'].create(values)

        cls.p_cu4c10 = product('Copper Cable 4C x 10mm²', 'CAB-CU-4C-10', cls.cat_cables)
        cls.p_cu4c10b = product('Cu Cable 4 Core 10 SQMM XLPE/SWA/PVC', 'CAB-CU-4C-10-SWA', cls.cat_cables)
        cls.p_cu4c16 = product('Copper Cable 4C x 16mm²', 'CAB-CU-4C-16', cls.cat_cables)
        cls.p_cu2c10 = product('Copper Cable 2C x 10mm²', 'CAB-CU-2C-10', cls.cat_cables)
        cls.p_al4c10 = product('Aluminium Cable 4C x 10mm²', 'CAB-AL-4C-10', cls.cat_cables)
        cls.p_cu_wire = product('Copper Wire 2.5mm² Single Core', 'WIR-CU-2.5', cls.cat_cables)
        cls.p_tray = product('GI Cable Tray 300mm x 50mm Perforated', 'TRAY-GI-300', cls.cat_elec)
        cls.p_led = product('LED Panel Light 60x60 40W', 'LT-LED-6060', cls.cat_elec)
        cls.p_duct = product('Flexible Duct 12" Insulated', 'HV-FLEX-12', cls.cat_hvac)
        cls.p_duct10 = product('Flexible Duct 10" Insulated', 'HV-FLEX-10', cls.cat_hvac)
        cls.p_diffuser = product('Square Ceiling Diffuser 600x600', 'HV-DIFF-600', cls.cat_hvac)
        cls.p_pvc_elbow = product('PVC Elbow 2" 90°', 'PL-PVC-ELB-2', cls.cat_plumb)
        cls.p_ppr_elbow = product('PPR Elbow 2" PN20', 'PL-PPR-ELB-2', cls.cat_plumb)
        cls.p_gi_elbow = product('GI Elbow 2" Threaded', 'PL-GI-ELB-2', cls.cat_plumb)
        cls.p_pvc_tee = product('PVC Tee 2"', 'PL-PVC-TEE-2', cls.cat_plumb)
        cls.p_pvc_pipe = product('UPVC Pipe 2" Class D', 'PL-PVC-PIPE-2', cls.cat_plumb)
        cls.p_ply18 = product('Marine Plywood 18mm 1220x2440', 'WD-PLY-18', cls.cat_wood)
        cls.p_ply12 = product('Plywood 12mm Commercial', 'WD-PLY-12', cls.cat_wood)
        cls.p_mdf = product('MDF Board 18mm', 'WD-MDF-18', cls.cat_wood)
        cls.p_fire_door = product('Fire Rated Wooden Door 90 Min Flush', 'WD-DOOR-FR90', cls.cat_wood)
        cls.p_door = product('Wooden Flush Door 900x2100', 'WD-DOOR-FL', cls.cat_wood)
        cls.p_anchor = product('Anchor Bolt M16x150 HDG', 'CV-ANC-M16', cls.cat_civil)
        cls.p_anchor12 = product('Anchor Bolt M12x100 HDG', 'CV-ANC-M12', cls.cat_civil)
        cls.p_gi_sheet = product('GI Sheet 1.2mm 1220x2440', 'CV-GI-SHEET-12', cls.cat_civil)
        cls.p_cement_board = product('Cement Board 12mm', 'CV-CB-12', cls.cat_civil)
        cls.p_gypsum_mr = product('Gypsum Board Moisture Resistant 12.5mm', 'CV-GB-MR', cls.cat_civil)
        cls.p_b_only = product('Copper Cable 4C x 10mm² (Company B)', 'CAB-B-ONLY', cls.cat_cables,
                               company_id=cls.company_b.id)
        cls.p_archived = product('Copper Cable 4C x 10mm² OLD', 'CAB-OLD', cls.cat_cables, active=False)

        group_user = cls.env.ref('construction_product_finder.group_finder_user')
        cls.user = cls.env['res.users'].create({
            'name': 'Finder User', 'login': 'finder_user',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id, group_user.id])],
            'company_id': cls.env.company.id, 'company_ids': [(6, 0, [cls.env.company.id])],
        })
        cls.outsider = cls.env['res.users'].create({
            'name': 'No Finder', 'login': 'finder_none',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id])],
        })
        cls.user_b = cls.env['res.users'].create({
            'name': 'Finder User B', 'login': 'finder_user_b',
            'group_ids': [(6, 0, [cls.env.ref('base.group_user').id, group_user.id])],
            'company_id': cls.company_b.id, 'company_ids': [(6, 0, [cls.company_b.id])],
        })
        cls.env['ir.config_parameter'].sudo().set_param('construction_product_finder.provider', 'none')

    def ask(self, text, context=None, user=None):
        finder = self.env['construction.product.finder'].with_user(user or self.user)
        finder = finder.with_context(allowed_company_ids=(user or self.user).company_ids.ids)
        return finder.ask(text, context)

    @staticmethod
    def ids(response):
        return [card['id'] for group in response['groups'] for card in group['results']]

    @staticmethod
    def top(response, n=1):
        return FinderCase.ids(response)[:n]
