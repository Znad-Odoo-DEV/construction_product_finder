# -*- coding: utf-8 -*-
import logging

from odoo import _, fields, models

from ..services.ai_provider import EFFORT_LEVELS, PROVIDERS, ProviderError, get_provider

_logger = logging.getLogger(__name__)

CHECK_MESSAGES = {
    'config': "the anthropic package is not installed on this server, or the API key is empty",
    'auth': "the API key was rejected",
    'invalid': "the request was rejected (check the model name)",
    'rate_limit': "the account is rate-limited right now",
    'timeout': "the provider did not answer in time",
    'network': "the server cannot reach the provider",
    'server': "the provider returned a server error",
    'unexpected': "an unexpected error (see the server log)",
}


class ResConfigSettings(models.TransientModel):
    """The technical side only: which model answers, with which key, and how
    hard the assistant leans on it. Who may *use* the assistant is a group
    and a switch in the user's own menu, never a setting here."""
    _inherit = 'res.config.settings'

    construction_finder_provider = fields.Selection(
        selection=[(key, cls.label) for key, cls in PROVIDERS.items()],
        string="AI Provider", default='none',
        config_parameter='construction_product_finder.provider',
    )
    construction_finder_api_key = fields.Char(
        string="API Key",
        config_parameter='construction_product_finder.api_key',
        help="Kept in the system parameters and used server-side only. Never sent to the browser.",
    )
    construction_finder_model = fields.Char(
        string="Model",
        config_parameter='construction_product_finder.model',
        help="Leave empty for the provider's default: claude-opus-5 for Anthropic, gemini-3.6-flash for Google Gemini.",
    )
    construction_finder_timeout = fields.Float(
        string="AI Timeout (seconds)", default=20.0,
        config_parameter='construction_product_finder.timeout',
    )
    construction_finder_effort = fields.Selection(
        selection=[(level, level) for level in EFFORT_LEVELS],
        string="AI Effort", default='medium',
        config_parameter='construction_product_finder.effort',
        help="How deeply the model reasons on each question. Higher is smarter and slower.",
    )
    construction_finder_ai_mode = fields.Selection([
        ('auto', 'Only when the database search is unsure'),
        ('always', 'On every question'),
        ('off', 'Never'),
    ], string="When to ask the AI", default='auto',
        config_parameter='construction_product_finder.ai_mode')
    construction_finder_ai_threshold = fields.Integer(
        string="Confidence Threshold", default=75,
        config_parameter='construction_product_finder.ai_threshold',
        help="Below this best-match score the assistant asks the AI to re-rank (0-100).",
    )
    construction_finder_max_candidates = fields.Integer(
        string="Database Candidates", default=300,
        config_parameter='construction_product_finder.max_candidates',
        help="How many products the database passes may collect for scoring.",
    )
    construction_finder_ai_candidates = fields.Integer(
        string="Candidates Sent to AI", default=25,
        config_parameter='construction_product_finder.ai_candidates',
        help="Only the name, reference and category of this many top candidates leave the server.",
    )
    construction_finder_log_retention_days = fields.Integer(
        string="Log Retention (days)", default=90,
        config_parameter='construction_product_finder.log_retention_days',
        help="Search log lines older than this are deleted nightly. 0 keeps them forever.",
    )
    construction_finder_show_stock = fields.Boolean(
        string="Show Quantity on Hand", default=True,
        config_parameter='construction_product_finder.show_stock',
    )

    def action_test_ai_connection(self):
        """Try the values on the form - saved or not - and say what answered.

        The check costs no tokens: it is one metadata lookup of the model.
        The message names the failure kind (package missing, key rejected,
        unknown model, network) so the fix is obvious.
        """
        self.ensure_one()
        provider = get_provider({
            'provider': self.construction_finder_provider,
            'api_key': self.construction_finder_api_key,
            'model': self.construction_finder_model,
            'timeout': self.construction_finder_timeout,
            'effort': self.construction_finder_effort,
        })
        try:
            info = provider.check()
        except ProviderError as exc:
            _logger.warning("product finder: connection test failed (%s): %s", exc.kind, exc)
            return self._notify(
                _("AI connection failed: %(kind)s", kind=CHECK_MESSAGES.get(exc.kind, exc.kind)),
                str(exc)[:300], 'danger')
        return self._notify(
            _("AI connection OK"),
            _("%(provider)s answered for model %(model)s (%(name)s).",
              provider=provider.label, model=info['model'], name=info['display_name']),
            'success')

    @staticmethod
    def _notify(title, message, kind):
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': title, 'message': message, 'type': kind, 'sticky': kind == 'danger'},
        }
