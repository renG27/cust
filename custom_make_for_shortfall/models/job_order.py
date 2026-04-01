# custom_make_for_shortfall/models/job_order.py
from odoo import models, fields, api

class JobOrder(models.Model):
    _name = 'job.order'
    _description = 'Job Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    # All your existing fields for the job.order model
    name = fields.Char(
        string='Job Order Name',
        required=True,
        copy=False,
        readonly=True,
        index=True,
        default=lambda self: self.env['ir.sequence'].next_by_code('job.order') or 'New'
    )
    source_document = fields.Reference(
    selection=[
        ('sale.order', 'Sales Order'),
        ('mrp.production', 'Manufacturing Order')
    ],
    string="Source Document",
    readonly=True,
    )
    description = fields.Text(string='Job Detailed Description')
    sale_order_ids = fields.One2many('sale.order', 'job_order_id', string='Sales Orders')
    production_ids = fields.One2many('mrp.production', 'job_order_id', string='Manufacturing Orders')
    purchase_request_ids = fields.One2many('purchase.request', 'job_order_id', string='Purchase Requests')
    picking_ids = fields.One2many('stock.picking', 'job_order_id', string='Transfers')
    cost_production_line_ids = fields.One2many(
        'job.order.cost.line', 
        'job_order_id', 
        string='Cost Production Lines'
    )

    def _build_display_lines(self, mo, all_mos, manufactured_costs, level=0):
        """
        Definitive version: Builds the hierarchical list with the correct order
        AND separates costs into the correct columns.
        """
        lines = []
        # 1. Add the line for the manufactured product (FG or SFG)
        lines.append({
            'product_id': mo.product_id.id,
            'product_qty': mo.product_qty,
            'raw_product_cost': 0.0,  # Cost for manufactured items goes in the BoM Cost column
            'bom_cost': manufactured_costs.get(mo.product_id.id, 0.0),
            'level': level,
        })

        # 2. Add all raw material components FIRST for correct ordering.
        manufactured_product_ids = manufactured_costs.keys()
        raw_materials = mo.move_raw_ids.filtered(lambda m: m.product_id.id not in manufactured_product_ids)
        for move in raw_materials:
            lines.append({
                'product_id': move.product_id.id,
                'product_qty': move.product_uom_qty,
                'raw_product_cost': move.product_id.standard_price, # Cost for raw materials goes here
                'bom_cost': 0.0,
                'level': level + 1,
            })
        
        # 3. THEN, recursively call for its sub-assembly components.
        child_mos = all_mos.filtered(lambda m: m.parent_mo_id == mo)
        for child_mo in child_mos:
            lines.extend(self._build_display_lines(child_mo, all_mos, manufactured_costs, level + 1))
        
        return lines

    def action_calculate_production_cost(self):
        """
        Definitive Version: Calculates correct roll-up cost and separates costs
        into Raw Product Cost and BoM Cost columns.
        """
        self.ensure_one()
        self.cost_production_line_ids.unlink()

        all_mos = self.sudo().production_ids
        if not all_mos:
            return True

        # PASS 1: Calculate all costs from bottom-up
        manufactured_costs = {}
        sorted_mos_for_costing = all_mos.sorted(key=lambda mo: len(mo.parent_mo_id.ids), reverse=True)

        for mo in sorted_mos_for_costing:
            total_mo_component_cost = 0.0
            for move in mo.sudo().move_raw_ids:
                component = move.product_id
                component_unit_cost = manufactured_costs.get(component.id, component.sudo().standard_price)
                total_mo_component_cost += component_unit_cost * move.product_uom_qty

            unit_cost = total_mo_component_cost / (mo.product_qty or 1)
            manufactured_costs[mo.product_id.id] = unit_cost

        # PASS 2: Build the display list from top-down
        lines_to_display = []
        top_level_mos = all_mos.filtered(lambda mo: not mo.parent_mo_id)
        
        for mo in top_level_mos:
            lines_to_display.extend(self._build_display_lines(mo, all_mos, manufactured_costs))

        # PASS 3: Create the records for the view
        vals_list = []
        for seq, line in enumerate(lines_to_display):
            vals = line.copy()
            vals['job_order_id'] = self.id
            vals['sequence'] = seq
            
            if vals.get('level') == 0:
                # Use BoM cost for the final calculation
                vals['product_cost'] = vals.get('bom_cost', 0) * vals.get('product_qty', 0)
            else:
                vals['product_cost'] = 0.0
            vals_list.append((0, 0, vals))
            
        if vals_list:
            self.write({'cost_production_line_ids': vals_list})
        
        return True