# custom_make_for_shortfall/models/job_order_cost_line.py
from odoo import models, fields

class JobOrderCostLine(models.Model):
    _name = 'job.order.cost.line'
    _description = 'Job Order Cost Line'
    _order = 'sequence, id'

    job_order_id = fields.Many2one('job.order', string='Job Order', required=True, ondelete='cascade')
    sequence = fields.Integer(string='Sequence', default=10)
    
    product_id = fields.Many2one('product.product', string='Product')
    product_qty = fields.Float(string='Required Quantity', digits='Product Unit of Measure')
    product_uom_id = fields.Many2one('uom.uom', string='Unit of Measure', related='product_id.uom_id')
    
    # --- NEW AND RENAMED FIELDS ---
    raw_product_cost = fields.Float(string='Raw Product Cost', digits='Product Price')
    bom_cost = fields.Float(string='BoM Cost', digits='Product Price')
    # --- END ---

    product_cost = fields.Float(string='Product Cost', digits='Product Price')
    level = fields.Integer(string='BoM Level')