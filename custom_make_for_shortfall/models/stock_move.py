from odoo import models, api
from collections import namedtuple
import logging

_logger = logging.getLogger(__name__)

# --- FIX: Define Procurement locally to avoid Circular Import errors ---
Procurement = namedtuple('Procurement', ['product_id', 'product_qty', 'product_uom', 'location_id', 'name', 'origin', 'company_id', 'values'])

class StockMove(models.Model):
    _inherit = 'stock.move'

    def _create_extra_procurements(self, move_delta_pairs):
        """
        Helper to create procurements for extra quantity.
        move_delta_pairs: list of tuples (move, delta_qty)
        """
        procurements = []
        for move, delta in move_delta_pairs:
            mo = move.raw_material_production_id
            _logger.info("--- CREATING PROCUREMENT for %s: %s units ---", move.product_id.display_name, delta)
            
            # Define values for the procurement
            values = {
                'warehouse_id': move.warehouse_id or mo.picking_type_id.warehouse_id,
                'group_id': move.group_id or mo.procurement_group_id,
                'date_planned': move.date,
                'route_ids': move.route_ids,
            }
            
            # Use our local Procurement definition
            procurement = Procurement(
                move.product_id,
                delta,
                move.product_uom,
                move.location_id,  # The location needing stock (e.g., Pre-Production)
                f"{mo.name}: Extra",
                mo.name,
                mo.company_id,
                values
            )
            procurements.append(procurement)

        if procurements:
            _logger.info("--- RUNNING %s PROCUREMENTS ---", len(procurements))
            self.env['procurement.group'].run(procurements)

    @api.model_create_multi
    def create(self, vals_list):
        # 1. Standard Create
        moves = super(StockMove, self).create(vals_list)
        
        move_delta_pairs = []
        for move in moves:
            if move.raw_material_production_id:
                mo = move.raw_material_production_id
                if mo.state in ['confirmed', 'progress']:
                    # A. Trigger Custom PR Logic (Supply)
                    mo._check_and_replenish_components()
                    
                    # B. Prepare Procurement for the FULL quantity (Demand)
                    # Since this is a new line, the entire qty is "extra"
                    move_delta_pairs.append((move, move.product_uom_qty))
        
        # 2. Run Procurements for New Lines
        if move_delta_pairs:
            self._create_extra_procurements(move_delta_pairs)
            
        return moves

    def write(self, vals):
        # 1. Capture OLD quantities
        old_qtys = {move.id: move.product_uom_qty for move in self}

        # 2. Standard Write
        res = super(StockMove, self).write(vals)

        # 3. Check Updates
        if 'product_uom_qty' in vals:
            move_delta_pairs = []
            
            for move in self:
                if move.raw_material_production_id:
                    mo = move.raw_material_production_id
                    if mo.state in ['confirmed', 'progress']:
                        # A. Trigger Custom PR Logic (Supply)
                        mo._check_and_replenish_components()
                        
                        # B. Calculate Delta (Demand)
                        new_qty = move.product_uom_qty
                        old_qty = old_qtys.get(move.id, new_qty)
                        delta = new_qty - old_qty
                        
                        if delta > 0:
                            move_delta_pairs.append((move, delta))

            # 4. Run Procurements for Updates
            if move_delta_pairs:
                self._create_extra_procurements(move_delta_pairs)
                
                # Optional: Try to assign immediately if stock is available
                for move, _ in move_delta_pairs:
                     move.raw_material_production_id.action_assign()

        return res