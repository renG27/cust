from odoo import models, fields

class ResCompany(models.Model):
    _inherit = 'res.company'

    # Sederhanakan field ini, defaultnya akan dihandle oleh Odoo
    shortfall_activation_level = fields.Selection(
        [
            ('disabled', 'Disabled'),
            ('category', 'By Product Category'),
            ('product', 'By Product'),
            ('both', 'By Category and Product'),
        ],
        string="Shortfall Activation Level", 
        default='disabled'
    )