# -*- coding: utf-8 -*-
{
    'name': "AI Product Finder",
    'summary': "Describe a material in Arabic or English and find the product that already exists",
    'description': """
AI Product Finder
=================

A procurement assistant that turns "بدي كبل نحاس 4 كور 10 ملم" into the ranked
list of products that already exist in this database - and never invents one.

The database is searched first, by a deterministic engine that understands the
site's vocabulary (Arabic, English, and the mix the site actually types), the
numbers and units that make one cable different from another, and the product
categories. Only the handful of candidates that survive are shown to a language
model, and only when one is configured: the assistant works without it, and
the model can only re-rank what the database returned.

Who sees the assistant is a security group, not a setting: a user in the group
switches it on from their own user menu and the icon appears in the top bar.
""",
    'author': "Znad-Odoo-DEV",
    'website': "https://github.com/Znad-Odoo-DEV/construction_product_finder",
    'category': 'Inventory',
    'version': '19.0.1.0.0',
    'license': 'LGPL-3',
    'depends': ['web', 'product', 'stock'],
    'data': [
        'security/construction_product_finder_groups.xml',
        'security/ir.model.access.csv',
        'security/construction_product_finder_rules.xml',
        'data/construction_finder_term_data.xml',
        'data/ir_cron_data.xml',
        'views/construction_finder_term_views.xml',
        'views/construction_finder_log_views.xml',
        'views/res_config_settings_views.xml',
        'views/construction_product_finder_menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'construction_product_finder/static/src/scss/finder.scss',
            'construction_product_finder/static/src/js/finder_service.js',
            'construction_product_finder/static/src/js/finder_chat.js',
            'construction_product_finder/static/src/js/finder_systray.js',
            'construction_product_finder/static/src/js/finder_action.js',
            'construction_product_finder/static/src/js/finder_user_menu.js',
            'construction_product_finder/static/src/xml/finder_chat.xml',
            'construction_product_finder/static/src/xml/finder_systray.xml',
        ],
        'web.assets_tests': [
            'construction_product_finder/static/tests/tours/**/*',
        ],
    },
    'installable': True,
    'application': False,
}
