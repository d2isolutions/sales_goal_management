# -*- coding: utf-8 -*-
"""
Modelo: sales.goal.dashboard
Propósito: Vista SQL de solo lectura que consolida metas activas.
           _auto = False → Odoo no crea tabla; init() crea la VIEW.

Flujo de seguridad:
  1. ir.rule (sales_goal_dashboard_rules.xml) filtra a nivel BD
     igual que sales.goal: empresa, vendedor, equipo, zona.
  2. action_open_dashboard() añade domain + context óptimos según rol
     para una experiencia de usuario coherente.
"""
from odoo import _, api, fields, models, tools


class SalesGoalDashboard(models.Model):
    """Vista consolidada de metas activas para el dashboard."""

    _name = 'sales.goal.dashboard'
    _description = 'Dashboard de Metas Comerciales'
    _auto = False          # Odoo no crea tabla; init() crea la VIEW
    _rec_name = 'id'
    _order = 'achievement_pct asc, goal_type, id'

    # ─────────────────────────────────────────────────────────────────
    # Campos — deben coincidir con las columnas del SELECT
    # ─────────────────────────────────────────────────────────────────

    # Relaciones
    period_id = fields.Many2one(
        'sales.goal.period', string='Período', readonly=True)
    company_id = fields.Many2one(
        'res.company', string='Compañía', readonly=True)
    currency_id = fields.Many2one(
        'res.currency', string='Moneda', readonly=True)
    user_id = fields.Many2one(
        'res.users', string='Vendedor', readonly=True)
    team_id = fields.Many2one(
        'crm.team', string='Equipo / Filial', readonly=True)
    zone_id = fields.Many2one(
        'sales.goal.zone', string='Zona', readonly=True)

    # Clasificadores
    goal_type = fields.Selection(
        selection=[
            ('seller',  'Vendedor'),
            ('branch',  'Filial'),
            ('zone',    'Zona'),
            ('company', 'Empresa'),
        ],
        string='Tipo de Meta', readonly=True,
    )
    period_type = fields.Selection(
        selection=[
            ('monthly',   'Mensual'),
            ('quarterly', 'Trimestral'),
            ('annual',    'Anual'),
        ],
        string='Tipo de Período', readonly=True,
    )
    alert_level = fields.Selection(
        selection=[
            ('on_track', 'En Meta'),
            ('warning',  'Alerta'),
            ('critical', 'Crítico'),
        ],
        string='Nivel de Alerta', readonly=True,
    )

    # Fechas del período
    date_from = fields.Date(string='Inicio del Período', readonly=True)
    date_to   = fields.Date(string='Fin del Período',   readonly=True)

    # Importes
    target_amount    = fields.Monetary(
        string='Meta',           currency_field='currency_id', readonly=True)
    achieved_amount  = fields.Monetary(
        string='Logrado',        currency_field='currency_id', readonly=True)
    gap_amount       = fields.Monetary(
        string='Brecha',         currency_field='currency_id', readonly=True)
    projected_amount = fields.Monetary(
        string='Proyección',     currency_field='currency_id', readonly=True)
    pipeline_amount  = fields.Monetary(
        string='Pipeline',       currency_field='currency_id', readonly=True)

    # Porcentaje
    achievement_pct = fields.Float(
        string='Cumplimiento (%)', digits=(5, 2), readonly=True)

    # ─────────────────────────────────────────────────────────────────
    # Creación de la VIEW SQL
    # ─────────────────────────────────────────────────────────────────

    def init(self):
        """Crea (o reemplaza) la vista SQL al instalar/actualizar."""
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE VIEW %(table)s AS (
                SELECT
                    sg.id,
                    sg.period_id,
                    sg.goal_type,
                    sg.user_id,
                    sg.team_id,
                    sg.zone_id,
                    sg.company_id,
                    sg.currency_id,
                    sg.target_amount,
                    sg.achieved_amount,
                    sg.achievement_pct,
                    sg.gap_amount,
                    sg.projected_amount,
                    sg.pipeline_amount,
                    sg.alert_level,
                    sgp.date_from,
                    sgp.date_to,
                    sgp.period_type
                FROM sales_goal sg
                JOIN sales_goal_period sgp
                  ON sg.period_id = sgp.id
                WHERE sgp.state = 'active'
            )
        """ % {'table': self._table})

    # ─────────────────────────────────────────────────────────────────
    # Acción con filtrado por rol
    # ─────────────────────────────────────────────────────────────────

    @api.model
    def action_open_dashboard(self):
        """
        Retorna un ir.actions.act_window adaptado al rol del usuario:

          Gerente Comercial  → sin domain, agrupa por tipo de meta
          Gerente de Zona    → filtra por zonas propias, agrupa por zona
          Líder de Equipo    → filtra por equipos propios, agrupa por equipo
          Vendedor           → filtra por user_id, sin agrupación extra

        Las ir.rule aplican además a nivel de BD como segunda capa.
        """
        user = self.env.user
        has = user.has_group  # alias

        domain = []
        ctx = {}

        if has('sales_goal_management.sgm_group_manager'):
            # Gerente: ve todo en su compañía — agrupa por tipo
            ctx['search_default_group_by_goal_type'] = 1

        elif has('sales_goal_management.sgm_group_zone_manager'):
            # Gerente de zona: metas de sus zonas
            zone_ids = self.env['sales.goal.zone'].search([
                ('manager_id', '=', user.id),
                ('company_id', 'in', self.env.companies.ids),
            ]).ids
            domain = [('zone_id', 'in', zone_ids)]
            ctx['search_default_group_by_zone'] = 1

        elif has('sales_goal_management.sgm_group_team_leader'):
            # Líder de equipo: metas de sus equipos
            team_ids = self.env['crm.team'].search([
                '|',
                ('user_id', '=', user.id),
                ('member_ids', 'in', [user.id]),
            ]).ids
            domain = [('team_id', 'in', team_ids)]
            ctx['search_default_group_by_team'] = 1

        else:
            # Vendedor: solo sus propias metas
            domain = [('user_id', '=', user.id)]

        return {
            'type': 'ir.actions.act_window',
            'name': _('Dashboard de Metas'),
            'res_model': 'sales.goal.dashboard',
            'view_mode': 'pivot,graph',
            'domain': domain,
            'context': ctx,
        }
