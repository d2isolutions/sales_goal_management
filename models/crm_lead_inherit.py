# -*- coding: utf-8 -*-
"""
Herencia de crm.lead
Vincula las oportunidades CRM con las metas comerciales activas.

Campos añadidos:
  - goal_ids          : Many2many computed — metas activas a las que aporta
  - goal_count        : entero para el smart button
  - goal_contribution : ingreso esperado ponderado (expected_revenue × prob / 100)

Comportamiento:
  - write() detecta cambios en probability / expected_revenue / user_id /
    team_id / date_deadline y fuerza un recompute del pipeline en los goals
    relacionados (antes y después del cambio).
"""
from odoo import _, api, fields, models


class CrmLead(models.Model):
    """Extensión de crm.lead para integración con Metas Comerciales."""

    _inherit = 'crm.lead'

    # ─────────────────────────────────────────────────────────────────
    # Campos nuevos
    # ─────────────────────────────────────────────────────────────────

    goal_ids = fields.Many2many(
        comodel_name='sales.goal',
        string='Metas Relacionadas',
        compute='_compute_goal_ids',
        help='Metas activas (período activo) a las que esta oportunidad '
             'contribuye en el pipeline ponderado.',
    )
    goal_count = fields.Integer(
        string='Nº Metas',
        compute='_compute_goal_ids',
        help='Cantidad de metas activas vinculadas a esta oportunidad.',
    )
    goal_contribution = fields.Monetary(
        string='Aporte Ponderado',
        compute='_compute_goal_contribution',
        currency_field='company_currency',
        help='Ingresos esperados × probabilidad / 100. '
             'Refleja el aporte real al pipeline ponderado de la meta.',
    )

    # ─────────────────────────────────────────────────────────────────
    # Métodos computados
    # ─────────────────────────────────────────────────────────────────

    @api.depends(
        'user_id', 'team_id', 'company_id',
        'date_deadline', 'active', 'stage_id.is_won',
    )
    def _compute_goal_ids(self):
        """
        Determina qué metas activas incluyen esta oportunidad en su dominio.

        Criterios de inclusión (todos deben cumplirse):
          1. El período de la meta está activo.
          2. La compañía coincide.
          3. date_deadline cae dentro del período (o la oportunidad
             no tiene fecha de cierre → se incluye sin filtrar por fecha).
          4. El usuario / equipo / zona coincide con el tipo de meta.

        No se filtra por stage_id.is_won ni active aquí porque la oportunidad
        puede estar en cualquier estado al consultar el formulario. El pipeline
        computado en sales.goal sí excluye ganadas/archivadas.
        """
        # Carga todos los goals activos una sola vez (evita N búsquedas)
        active_goals = self.env['sales.goal'].search([
            ('period_id.state', '=', 'active'),
        ])

        for rec in self:
            matching_ids = []

            for goal in active_goals:
                # ── Filtro 1: compañía ──────────────────────────────
                if goal.company_id != rec.company_id:
                    continue

                # ── Filtro 2: fecha de cierre dentro del período ────
                if rec.date_deadline:
                    if (rec.date_deadline < goal.period_id.date_from
                            or rec.date_deadline > goal.period_id.date_to):
                        continue

                # ── Filtro 3: entidad ───────────────────────────────
                match = False
                if goal.goal_type == 'seller':
                    match = bool(goal.user_id and goal.user_id == rec.user_id)
                elif goal.goal_type == 'branch':
                    match = bool(goal.team_id and goal.team_id == rec.team_id)
                elif goal.goal_type == 'zone':
                    match = bool(
                        goal.zone_id
                        and rec.team_id
                        and rec.team_id in goal.zone_id.team_ids
                    )
                elif goal.goal_type == 'company':
                    match = True  # Solo filtro de compañía (ya pasó filtro 1)

                if match:
                    matching_ids.append(goal.id)

            rec.goal_ids = [(6, 0, matching_ids)]
            rec.goal_count = len(matching_ids)

    @api.depends('expected_revenue', 'probability')
    def _compute_goal_contribution(self):
        for rec in self:
            rec.goal_contribution = (
                (rec.expected_revenue or 0.0) * (rec.probability or 0.0) / 100.0
            )

    # ─────────────────────────────────────────────────────────────────
    # Override de write — recompute goals afectados
    # ─────────────────────────────────────────────────────────────────

    # Campos que, al cambiar, alteran el pipeline de una meta
    _GOAL_TRIGGER_FIELDS = frozenset({
        'probability', 'expected_revenue',
        'user_id', 'team_id', 'date_deadline',
        'active', 'stage_id',
    })

    def write(self, vals):
        """
        Cuando cambian campos que afectan el pipeline, recomputa los goals
        relacionados (antes Y después del cambio para capturar desvinculaciones).
        """
        needs_recompute = bool(self._GOAL_TRIGGER_FIELDS & set(vals.keys()))

        # Captura goals ANTES del cambio (pueden desvincularse)
        old_goals = (
            self.sudo().mapped('goal_ids')
            if needs_recompute
            else self.env['sales.goal']
        )

        result = super().write(vals)

        if needs_recompute:
            # Goals DESPUÉS del cambio (nuevas vinculaciones)
            new_goals = self.sudo().mapped('goal_ids')
            all_goals = old_goals | new_goals
            if all_goals:
                all_goals._compute_pipeline_amount()
                all_goals._compute_alert_level()

        return result

    # ─────────────────────────────────────────────────────────────────
    # Acción del smart button
    # ─────────────────────────────────────────────────────────────────

    def action_view_related_goals(self):
        """Abre la lista de metas relacionadas con esta oportunidad."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Metas — %s') % self.name,
            'res_model': 'sales.goal',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.goal_ids.ids)],
            'context': {},
        }
