# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models


class ConstructionFinderLog(models.Model):
    """One line per question: who asked what, how many answers, and whether
    the language model took part. No product data and no answer text is kept,
    so the log says how the assistant is used without copying the catalogue."""
    _name = 'construction.finder.log'
    _description = 'Product Finder Search Log'
    _order = 'create_date desc'
    _rec_name = 'query'

    user_id = fields.Many2one('res.users', required=True, default=lambda self: self.env.user,
                              index=True, readonly=True, ondelete='cascade')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company,
                                 readonly=True)
    query = fields.Char(required=True, readonly=True, size=500)
    normalized_query = fields.Char(readonly=True)
    language = fields.Selection([('ar', 'Arabic'), ('en', 'English')], readonly=True)
    intent = fields.Char(readonly=True)
    result_count = fields.Integer(readonly=True)
    ai_used = fields.Boolean(string="AI Used", readonly=True)
    provider = fields.Char(readonly=True)
    model = fields.Char(readonly=True)
    status = fields.Selection([
        ('ok', 'OK'),
        ('empty', 'No Results'),
        ('ai_error', 'AI Error'),
        ('error', 'Error'),
    ], readonly=True, default='ok')
    error_code = fields.Char(readonly=True)
    error_message = fields.Char(readonly=True, size=300,
                                help="What the provider answered, for the administrator. No user data.")
    duration_ms = fields.Integer(string="Duration (ms)", readonly=True)
    input_tokens = fields.Integer(readonly=True)
    output_tokens = fields.Integer(readonly=True)

    @api.model
    def _gc_logs(self):
        """Drop lines older than the retention period. Called by the cron."""
        days = int(self.env['ir.config_parameter'].sudo().get_param(
            'construction_product_finder.log_retention_days', 90) or 0)
        if days <= 0:
            return
        cutoff = fields.Datetime.now() - timedelta(days=days)
        self.sudo().search([('create_date', '<', cutoff)]).unlink()
