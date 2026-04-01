# custom_make_for_shortfall/models/mrp_production.py
from odoo import models, fields, api
from odoo.tools import float_is_zero, float_compare
import logging

_logger = logging.getLogger(__name__)

class MrpProduction(models.Model):
    _inherit = 'mrp.production'

    sale_order_id = fields.Many2one('sale.order', string='Source SO', readonly=True, copy=False, index=True)
    parent_mo_id = fields.Many2one('mrp.production', string='Parent MO', readonly=True, copy=False, index=True)
    child_mo_ids = fields.One2many('mrp.production', 'parent_mo_id', string='Child MOs')
    child_mo_count = fields.Integer(string="Child MO Count", compute='_compute_child_mo_count')
    job_order = fields.Char(string="Job Order")
    job_order_id = fields.Many2one('job.order', string="Job Order", copy=True, index=True)

    @api.depends('child_mo_ids')
    def _compute_child_mo_count(self):
        for mo in self:
            mo.child_mo_count = len(mo.child_mo_ids)

    def action_view_source_so(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'sale.order', 'res_id': self.sale_order_id.id, 'view_mode': 'form', 'target': 'current'}

    def action_view_parent_mo(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'mrp.production', 'res_id': self.parent_mo_id.id, 'view_mode': 'form', 'target': 'current'}

    def action_view_child_mos(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': 'Child MOs', 'res_model': 'mrp.production', 'view_mode': 'tree,form', 'domain': [('id', 'in', self.child_mo_ids.ids)], 'context': {'default_parent_mo_id': self.id}}

    # -------------------------------------------------------------------------
    # SMART REPLENISH LOGIC (WRITE TRIGGER)
    # -------------------------------------------------------------------------
    def write(self, vals):
        # 1. Simpan dulu perubahan user (Standard Odoo)
        res = super(MrpProduction, self).write(vals)

        # 2. TRIGGER REPLENISH: Jika status Confirmed/Progress dan ada perubahan komponen
        for mo in self:
            # Cek apakah move_raw_ids (komponen) disentuh user?
            if mo.state in ['confirmed', 'progress'] and 'move_raw_ids' in vals:
                _logger.info("BATCH REPLENISH: Triggered by write on MO %s", mo.name)
                # Panggil method dengan nama standar (agar kompatibel dengan stock_move.py)
                mo._check_and_replenish_components()
        
        return res

    def action_confirm(self):
        for mo in self:
            # A. Logic Job Order
            if mo.job_order and not mo.job_order_id:
                job_order_rec = self.env['job.order'].search([('name', '=', mo.job_order)], limit=1)
                if not job_order_rec:
                    job_order_rec = self.env['job.order'].create({
                        'name': mo.job_order,
                        'source_document': 'mrp.production,%s' % mo.id 
                    })
                mo.job_order_id = job_order_rec.id
            
            # B. Sync UoM
            if hasattr(mo, 'action_sync_uom_bom'):
                mo.action_sync_uom_bom()
        
        # C. Standard Logic
        res = super(MrpProduction, self).action_confirm()
        
        # D. Logic Replenish (Full Batch saat Confirm)
        for mo in self:
            mo._check_and_replenish_components()
            # mo._create_internal_transfer_for_components()
        return res

    # -------------------------------------------------------------------------
    # MANUAL BUTTON
    # -------------------------------------------------------------------------
    def action_manual_replenish(self):
        """
        Tombol Manual P3K.
        """
        for mo in self:
            _logger.info(">>> MANUAL REPLENISH TRIGGERED BY USER for MO: %s <<<", mo.name)
            mo._check_and_replenish_components()
            mo.message_post(body="Logika Replenish (Batch Mode) dijalankan secara Manual oleh User.")
        return True

    # -------------------------------------------------------------------------
    # AUTO-CREATE INTERNAL TRANSFER (PICKING)
    # -------------------------------------------------------------------------
    # def _create_internal_transfer_for_components(self):
    #     """
    #     Fungsi ini mengecek apakah komponen cukup di meja perakitan (WH/Pre-Production).
    #     Jika kurang, otomatis buat Picking dari Gudang Utama (WH/Stock).
    #     """
    #     for mo in self:
    #         # Cari Gudang dan Lokasi Utama
    #         warehouse = mo.picking_type_id.warehouse_id
    #         main_stock_loc = warehouse.lot_stock_id # WH/Stock
    #         pre_prod_loc = mo.location_src_id       # WH/Pre-Production
            
    #         # Kalau lokasinya sama, nggak perlu transfer
    #         if main_stock_loc == pre_prod_loc:
    #             continue 
                
    #         moves_to_transfer = []
            
    #         for move in mo.move_raw_ids:
    #             if move.product_id.type != 'product':
    #                 continue
                
    #             # Cek ketersediaan fisik spesifik di Pre-Production
    #             quants = self.env['stock.quant'].search([
    #                 ('product_id', '=', move.product_id.id),
    #                 ('location_id', 'child_of', pre_prod_loc.id)
    #             ])
                
    #             # Hitung berapa yang bener-bener FREE di Pre-Production
    #             free_in_pre_prod = sum((q.quantity - q.reserved_quantity) for q in quants)
    #             needed_qty = move.product_uom_qty
                
    #             # Jika kurang dari kebutuhan, minta ditransfer!
    #             if free_in_pre_prod < needed_qty:
    #                 transfer_qty = needed_qty - free_in_pre_prod
                    
    #                 moves_to_transfer.append((0, 0, {
    #                     'name': move.product_id.name,
    #                     'product_id': move.product_id.id,
    #                     'product_uom_qty': transfer_qty,
    #                     'product_uom': move.product_uom.id,
    #                     'location_id': main_stock_loc.id,
    #                     'location_dest_id': pre_prod_loc.id,
    #                 }))
            
    #         # Buat Dokumen Picking jika ada komponen yang butuh ditransfer
    #         if moves_to_transfer:
    #             picking_type = self.env['stock.picking.type'].search([
    #                 ('code', '=', 'internal'),
    #                 ('warehouse_id', '=', warehouse.id)
    #             ], limit=1)
                
    #             if picking_type:
    #                 picking = self.env['stock.picking'].create({
    #                     'picking_type_id': picking_type.id,
    #                     'location_id': main_stock_loc.id,
    #                     'location_dest_id': pre_prod_loc.id,
    #                     'origin': mo.name,
    #                     'job_order_id': mo.job_order_id.id if hasattr(mo, 'job_order_id') else False,
    #                     'move_ids_without_package': moves_to_transfer,
    #                 })
    #                 # Langsung Confirm agar muncul di antrian orang Gudang
    #                 picking.action_confirm()
    #                 _logger.info(">>> BERHASIL Create Auto Internal Transfer %s untuk MO %s <<<", picking.name, mo.name)

    # -------------------------------------------------------------------------
    # CORE REPLENISH FUNCTION (BATCH MODE - NEW ARCHITECTURE)
    # -------------------------------------------------------------------------
    def _check_and_replenish_components(self, specific_moves=None):
        """
        Versi "Borongan" (Batch Processing).
        NOTE: Nama function dikembalikan ke standar '_check_and_replenish_components'
        agar tidak error saat dipanggil oleh stock_move.py.
        Parameter 'specific_moves' dibiarkan ada (optional) untuk kompatibilitas,
        walaupun logic di bawah ini akan melakukan Batch Scan demi kecepatan.
        """
        self.ensure_one()
        _logger.info(">>> BATCH REPLENISH STARTED for MO: %s <<<", self.name)

        # 1. SIAPKAN DATA (Fetch All at Once)
        # Ambil semua komponen tipe product (bukan service/consu)
        moves = self.move_raw_ids.filtered(lambda m: m.product_id.type == 'product')
        if not moves:
            return True

        product_ids = moves.mapped('product_id.id')
        job_order_id = self.job_order_id.id

        # A. Ambil Existing Child MOs (Group by Product)
        domain_mo = [
            ('job_order_id', '=', job_order_id),
            ('product_id', 'in', product_ids),
            ('id', '!=', self.id),
            ('state', '!=', 'cancel')
        ]
        child_mos = self.env['mrp.production'].search(domain_mo)
        # Mapping: {product_id: total_qty}
        map_child_mo_qty = {}
        for mo in child_mos:
            map_child_mo_qty[mo.product_id.id] = map_child_mo_qty.get(mo.product_id.id, 0.0) + mo.product_qty

        # B. Ambil Existing PR Lines (Group by Product)
        domain_pr = [
            ('job_order_id', '=', job_order_id),
            ('product_id', 'in', product_ids),
            ('request_id.state', 'not in', ['rejected', 'done']) # Hanya PR aktif
        ]
        pr_lines = self.env['purchase.request.line'].search(domain_pr)
        
        # Mapping: {product_id: sum_qty} DAN {product_id: [line_record, ...]}
        map_pr_qty = {}
        map_pr_lines_obj = {}
        
        for line in pr_lines:
            pid = line.product_id.id
            map_pr_qty[pid] = map_pr_qty.get(pid, 0.0) + line.product_qty
            
            if pid not in map_pr_lines_obj:
                map_pr_lines_obj[pid] = self.env['purchase.request.line']
            map_pr_lines_obj[pid] |= line

        # C. Cari PR Header Aktif (Jika ada)
        existing_pr = self.env['purchase.request'].sudo().search([
            ('origin', '=', self.name),
            ('state', 'not in', ['rejected', 'done'])
        ], limit=1)

        # 2. PROSES HITUNG (In-Memory Calculation)
        buy_route = self.env.ref('purchase_stock.route_warehouse0_buy', raise_if_not_found=False)
        
        lines_to_create = [] # List untuk Create Baru
        lines_to_update = {} # Dict untuk Update {line_id: new_qty}
        lines_to_delete = [] # List ID untuk Hapus

        for move in moves:
            pid = move.product_id.id
            
            # --- LOGIKA MATEMATIKA ---
            required_qty = move.product_uom_qty
            available_qty = move.product_id.free_qty
            planned_mo = map_child_mo_qty.get(pid, 0.0)
            
            # Shortfall = Butuh - Stok - MO_Lain
            # Kita TIDAK kurangi PR Existing, karena PR itulah yang mau kita adjust angkanya.
            net_shortfall_needed = required_qty - available_qty - planned_mo
            
            # Safety round untuk membuang e-16
            if float_compare(net_shortfall_needed, 0.0, precision_rounding=move.product_uom.rounding) <= 0:
                net_shortfall_needed = 0.0

            # --- KEPUTUSAN (Decision Making) ---
            
            # Cek apakah sudah ada PR Line untuk produk ini?
            existing_lines = map_pr_lines_obj.get(pid)
            
            if existing_lines:
                # KASUS: SUDAH ADA PR LINE
                # Ambil line pertama (asumsi 1 MO = 1 Line per produk)
                target_line = existing_lines[0]
                current_pr_qty = target_line.product_qty
                
                if net_shortfall_needed > 0:
                    # Update jika angka beda & PR masih Draft
                    if target_line.request_id.state == 'draft' and \
                       float_compare(current_pr_qty, net_shortfall_needed, precision_rounding=move.product_uom.rounding) != 0:
                        
                        lines_to_update[target_line.id] = net_shortfall_needed
                        _logger.info("  -> Plan Update PR Line %s: %s -> %s", target_line.name, current_pr_qty, net_shortfall_needed)
                
                else:
                    # Hapus jika shortfall jadi 0
                    if target_line.request_id.state == 'draft':
                        lines_to_delete.append(target_line.id)
                        _logger.info("  -> Plan Delete PR Line %s (Shortfall 0)", target_line.name)

            else:
                # KASUS: BELUM ADA PR LINE
                if net_shortfall_needed > 0:
                    # Cek BOM dulu (Siapa tahu Child MO)
                    bom = self.env['mrp.bom']._bom_find(move.product_id, company_id=self.company_id.id, bom_type='normal')[move.product_id]
                    
                    if bom:
                        # Create Child MO Direct
                        self._create_child_mo_direct(move, net_shortfall_needed, bom)
                    elif buy_route and buy_route in move.product_id.route_ids:
                        # Masukkan ke antrian Create PR Line
                        lines_to_create.append((0, 0, {
                            'product_id': pid,
                            'product_qty': net_shortfall_needed,
                            'product_uom_id': move.product_uom.id,
                            'name': move.product_id.display_name,
                        }))

        # 3. EKSEKUSI BORONGAN (Batch Write)
        
        # A. Update Existing Lines
        if lines_to_update:
            for lid, qty in lines_to_update.items():
                self.env['purchase.request.line'].browse(lid).sudo().write({'product_qty': qty})
        
        # B. Delete Lines
        if lines_to_delete:
            self.env['purchase.request.line'].browse(lines_to_delete).sudo().unlink()

        # C. Create New Lines (Attach to PR Header)
        if lines_to_create:
            if existing_pr:
                existing_pr.sudo().write({'line_ids': lines_to_create})
                _logger.info("Batch Add to Existing PR %s", existing_pr.name)
            else:
                self.env['purchase.request'].sudo().create({
                    'requested_by': self.env.user.id,
                    'origin': self.name,
                    'job_order_id': self.job_order_id.id,
                    'description': f"Additional requirement for MO {self.name}",
                    'line_ids': lines_to_create,
                })
                _logger.info("Batch Create New PR")

        return True

    def _create_child_mo_direct(self, move, qty, bom):
        """Helper untuk create Child MO"""
        try:
            child_mo = self.env['mrp.production'].create({
                'product_id': move.product_id.id, 
                'product_uom_id': move.product_uom.id, 
                'product_qty': qty,
                'bom_id': bom.id, 
                'picking_type_id': bom.picking_type_id.id, 
                'origin': self.name,
                'company_id': self.company_id.id, 
                'parent_mo_id': self.id,
                'sale_order_id': self.sale_order_id.id,
                'job_order_id': self.job_order_id.id,
            })
            child_mo.action_confirm()
            _logger.info("Created Child MO %s for product %s", child_mo.name, move.product_id.name)
        except Exception as e:
            _logger.error("Failed create Child MO: %s", str(e))

    # -------------------------------------------------------------------------
    # UTILS (Reset Logic)
    # -------------------------------------------------------------------------
    def action_force_reset_to_progress(self):
        for mo in self:
            if mo.state != 'to_close': continue
            mo.qty_producing = 0.0
            for move in mo.move_raw_ids:
                move.quantity_done = 0.0
                for line in move.move_line_ids: line.qty_done = 0.0
            try: mo.do_unreserve()
            except: pass
            mo.write({'state': 'confirmed'})
            mo.action_assign()
        return True

    def action_reset_to_draft(self):
        for production in self:
            if production.state != 'cancel': production.action_cancel()
            production.write({'state': 'draft', 'qty_producing': 0.0})
            all_moves = production.move_raw_ids | production.move_finished_ids
            for move in all_moves:
                if move.state == 'cancel':
                    try: move.sudo().unlink()
                    except: move.sudo().write({'raw_material_production_id': False, 'production_id': False})
        return True