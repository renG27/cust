from odoo import models, fields, api

class StockPicking(models.Model):
    _inherit = 'stock.picking'

    job_order_id = fields.Many2one(
        'job.order',
        string="Job Order",
    )

    # =========================================
    # AUTO FILL SAAT USER GANTI ORIGIN
    # =========================================
    @api.onchange('origin')
    def _onchange_origin_set_job(self):
        if not self.origin:
            return

        # Cari dari Manufacturing Order
        mo = self.env['mrp.production'].search(
            [('name', '=', self.origin)], limit=1
        )
        if mo and mo.job_order_id:
            self.job_order_id = mo.job_order_id
            return

        # Cari dari Sale Order
        so = self.env['sale.order'].search(
            [('name', '=', self.origin)], limit=1
        )
        if so and so.job_order_id:
            self.job_order_id = so.job_order_id


    # =========================================
    # AUTO FILL SAAT RECORD DIBUAT
    # =========================================
    @api.model
    def create(self, vals):
        if not vals.get('job_order_id') and vals.get('origin'):

            mo = self.env['mrp.production'].search(
                [('name', '=', vals['origin'])], limit=1
            )
            if mo and mo.job_order_id:
                vals['job_order_id'] = mo.job_order_id.id
            else:
                so = self.env['sale.order'].search(
                    [('name', '=', vals['origin'])], limit=1
                )
                if so and so.job_order_id:
                    vals['job_order_id'] = so.job_order_id.id

        return super().create(vals)
