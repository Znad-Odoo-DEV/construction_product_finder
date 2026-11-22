# -*- coding: utf-8 -*-
from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = 'ir.http'

    def session_info(self):
        """Tell the web client, once per page load, whether this user may see
        the assistant and whether they switched it on - so the top bar needs
        no extra request to decide what to draw."""
        info = super().session_info()
        user = self.env.user
        available = user.has_group('construction_product_finder.group_finder_user')
        info['construction_product_finder'] = {
            'available': available,
            'enabled': available and bool(user.construction_finder_enabled),
            'manager': available and user.has_group('construction_product_finder.group_finder_manager'),
        }
        return info
