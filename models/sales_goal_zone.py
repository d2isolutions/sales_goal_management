# -*- coding: utf-8 -*-
"""
Modelo: sales.goal.zone
Propósito: Agrupa equipos de venta (filiales) en zonas geográficas.
           Una zona tiene un responsable y puede tener metas asignadas.
"""
from odoo import _, api, fields, models


class SalesGoalZone(models.Model):
    """Zona geográfica de ventas que agrupa filiales/equipos."""

    _name = 'sales.goal.zone'
    _description = 'Zona de Ventas'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name'
    _rec_name = 'name'

    # ─────────────────────────────────────────────────────────────────
    # Campos de identificación
    # ─────────────────────────────────────────────────────────────────

    name = fields.Char(
        string='Nombre de la Zona',
        required=True,
        translate=True,
        tracking=True,
    )
    code = fields.Char(
        string='Código',
        size=16,
        tracking=True,
        help='Código corto único por compañía (ej: ZN, ZC, ZS).',
    )
    active = fields.Boolean(
        string='Activo',
        default=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )

    # ─────────────────────────────────────────────────────────────────
    # Responsable y equipos
    # ─────────────────────────────────────────────────────────────────

    manager_id = fields.Many2one(
        'res.users',
        string='Responsable de Zona',
        ondelete='set null',
        domain=[('share', '=', False)],
        tracking=True,
        help='Usuario responsable del cumplimiento de metas de esta zona.',
    )
    team_ids = fields.Many2many(
        'crm.team',
        relation='sales_goal_zone_team_rel',
        column1='zone_id',
        column2='team_id',
        string='Equipos / Filiales',
        help='Equipos de venta que pertenecen a esta zona.',
    )
    team_count = fields.Integer(
        string='Nº Filiales',
        compute='_compute_team_count',
    )

    # ─────────────────────────────────────────────────────────────────
    # Metas asociadas
    # ─────────────────────────────────────────────────────────────────

    goal_ids = fields.One2many(
        'sales.goal',
        'zone_id',
        string='Metas de Zona',
        domain=[('goal_type', '=', 'zone')],
    )
    goal_count = fields.Integer(
        string='Nº Metas',
        compute='_compute_goal_count',
    )

    # ─────────────────────────────────────────────────────────────────
    # Restricciones SQL
    # ─────────────────────────────────────────────────────────────────

    _sql_constraints = [
        (
            'unique_code_company',
            'UNIQUE(code, company_id)',
            'Ya existe una zona con ese código en esta compañía.',
        ),
    ]

    # ─────────────────────────────────────────────────────────────────
    # Métodos computados
    # ─────────────────────────────────────────────────────────────────

    @api.depends('team_ids')
    def _compute_team_count(self):
        for rec in self:
            rec.team_count = len(rec.team_ids)

    @api.depends('goal_ids')
    def _compute_goal_count(self):
        for rec in self:
            rec.goal_count = len(rec.goal_ids)

    # ─────────────────────────────────────────────────────────────────
    # Smart buttons / acciones
    # ─────────────────────────────────────────────────────────────────

    def action_view_goals(self):
        """Abre la lista de metas asociadas a esta zona."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Metas de %s') % self.name,
            'res_model': 'sales.goal',
            'view_mode': 'list,form',
            'domain': [('zone_id', '=', self.id), ('goal_type', '=', 'zone')],
            'context': {
                'default_zone_id': self.id,
                'default_goal_type': 'zone',
            },
        }

    def action_view_teams(self):
        """Abre los equipos de venta de esta zona."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Equipos de %s') % self.name,
            'res_model': 'crm.team',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.team_ids.ids)],
        }
