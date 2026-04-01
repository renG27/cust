from odoo import models, fields

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # Ubah field ini agar terhubung langsung ke field di company
    # Hapus config_parameter dan gunakan related
    shortfall_activation_level = fields.Selection(
        related='company_id.shortfall_activation_level',
        readonly=False
    )