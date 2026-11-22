# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import AccessError


class ResUsers(models.Model):
    _inherit = 'res.users'

    construction_finder_enabled = fields.Boolean(
        string="AI Product Finder", default=False,
        help="Shows the assistant's icon in the top bar. Only a user in the "
             "AI Product Finder group can switch it on.")

    @property
    def SELF_READABLE_FIELDS(self):
        return super().SELF_READABLE_FIELDS + ['construction_finder_enabled']

    @property
    def SELF_WRITEABLE_FIELDS(self):
        return super().SELF_WRITEABLE_FIELDS + ['construction_finder_enabled']

    def action_toggle_product_finder(self):
        """Switch the assistant on or off for the calling user; returns the new state."""
        self.ensure_one()
        if self != self.env.user:
            raise AccessError(_("You can only switch the AI Product Finder for yourself."))
        if not self.env.user.has_group('construction_product_finder.group_finder_user'):
            raise AccessError(_("You are not allowed to use the AI Product Finder."))
        self.construction_finder_enabled = not self.construction_finder_enabled
        return self.construction_finder_enabled
