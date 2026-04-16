# -*- coding: utf-8 -*-
"""
Herencia de sale.order
Vincula los pedidos de venta con las metas comerciales activas.

Campos añadidos:
  - goal_ids   : Many2many computed — metas activas a las que aporta
  - goal_count : entero para el smart button

Comportamiento:
  - action_confirm() recomputa los goals afectados tras confirmar la orden,
    actualizando achieved_amount, pct, brecha, alerta y líneas de detalle.
"""
from odoo import _, api, fields, models


class SaleOrder(models.Model):
    """Extensión de sale.order para integración con Metas Comerciales."""

    _inherit = 'sale.order'

    # ─────────────────────────────────────────────────────────────────
    # Campos nuevos
    # ─────────────────────────────────────────────────────────────────

    goal_ids = fields.Many2many(
        comodel_name='sales.goal',
        string='Metas Relacionadas',
        compute='_compute_goal_ids',
        help='Metas activas (período activo) a las que aporta este pedido '
             'de venta según vendedor / equipo / zona y fechas del período.',
    )
    goal_count = fields.Integer(
        string='Nº Metas',
        compute='_compute_goal_ids',
        help='Cantidad de metas activas vinculadas a este pedido.',
    )

    # ─────────────────────────────────────────────────────────────────
    # Helper interno
    # ─────────────────────────────────────────────────────────────────

    def _goal_matches(self, goal):
        """
        Retorna True si este pedido de venta contribuye al goal dado.
        Evalúa compañía, rango de fecha y tipo de entidad en Python
        (sin accesos adicionales a la BD).
        """
        self.ensure_one()
        if goal.company_id != self.company_id:
            return False
        order_date = (
            self.date_order.date()
            if self.date_order and hasattr(self.date_order, 'date')
            else self.date_order
        )
        if order_date:
            if (order_date < goal.period_id.date_from
                    or order_date > goal.period_id.date_to):
                return False
        if goal.goal_type == 'seller':
            return bool(goal.user_id and goal.user_id == self.user_id)
        elif goal.goal_type == 'branch':
            return bool(goal.team_id and goal.team_id == self.team_id)
        elif goal.goal_type == 'zone':
            return bool(
                goal.zone_id
                and self.team_id
                and self.team_id in goal.zone_id.team_ids
            )
        elif goal.goal_type == 'company':
            return True  # ya pasó el filtro de compañía
        return False

    def _get_matching_goal_ids(self):
        """
        Retorna el recordset de sales.goal activos para este pedido.
        Llamado de forma puntual (p.ej. action_confirm) — no en loops
        masivos; para eso usar _compute_goal_ids con la carga única.
        """
        self.ensure_one()
        active_goals = self.env['sales.goal'].search([
            ('period_id.state', '=', 'active'),
            ('company_id', '=', self.company_id.id),
        ])
        return active_goals.filtered(lambda g: self._goal_matches(g))

    # ─────────────────────────────────────────────────────────────────
    # Métodos computados
    # ─────────────────────────────────────────────────────────────────

    @api.depends(
        'user_id', 'team_id', 'company_id', 'date_order',
    )
    def _compute_goal_ids(self):
        """
        Carga los goals activos UNA SOLA VEZ para todo el recordset
        y luego filtra en Python — evita la query N+1 del patrón anterior.
        """
        active_goals = self.env['sales.goal'].search([
            ('period_id.state', '=', 'active'),
        ])
        for rec in self:
            matching = active_goals.filtered(lambda g: rec._goal_matches(g))
            rec.goal_ids = [(6, 0, matching.ids)]
            rec.goal_count = len(matching)

    # ─────────────────────────────────────────────────────────────────
    # Override de action_confirm — recompute goals tras confirmación
    # ─────────────────────────────────────────────────────────────────

    def action_confirm(self):
        """
        Tras confirmar la orden, recomputa todos los goals afectados:
          1. achieved_amount    — suma de ventas confirmadas
          2. achievement_pct    — % de cumplimiento
          3. gap_amount         — meta − logrado
          4. projected_amount   — proyección lineal al cierre
          5. alert_level        — semáforo
          6. líneas de detalle  — reconstruye sales.goal.line

        Recopila goals ANTES de super() (por si la fecha cambia en la
        confirmación) y DESPUÉS para asegurarse de capturar ambos estados.
        """
        # Goals vinculados ANTES de confirmar (date_order puede ser None aún)
        pre_goals = self.sudo().mapped('goal_ids')

        result = super().action_confirm()

        # Goals vinculados DESPUÉS de confirmar (date_order ya fue asignado)
        post_goals = self.sudo().mapped('goal_ids')
        all_goals = pre_goals | post_goals

        if all_goals:
            all_goals._compute_achieved_amount()
            all_goals._compute_achievement_pct()
            all_goals._compute_gap_amount()
            all_goals._compute_projected_amount()
            all_goals._compute_alert_level()
            all_goals._compute_goal_lines()

        return result

    # ─────────────────────────────────────────────────────────────────
    # Acción del smart button
    # ─────────────────────────────────────────────────────────────────

    def action_view_related_goals(self):
        """Abre la lista de metas relacionadas con este pedido de venta."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Metas — %s') % self.name,
            'res_model': 'sales.goal',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.goal_ids.ids)],
            'context': {},
        }
