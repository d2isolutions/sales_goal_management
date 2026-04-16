# -*- coding: utf-8 -*-
"""
Modelo: sales.goal.period
Propósito: Define los períodos de medición de metas comerciales
           (mensual, trimestral, anual) por compañía.
"""
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


# Meses: claves para extracción por Babel; la traducción aplica
# en el momento del compute (dentro del método, con _() activo).
_MONTH_KEYS = {
    1: 'Enero',    2: 'Febrero',   3: 'Marzo',
    4: 'Abril',    5: 'Mayo',      6: 'Junio',
    7: 'Julio',    8: 'Agosto',    9: 'Septiembre',
    10: 'Octubre', 11: 'Noviembre', 12: 'Diciembre',
}


class SalesGoalPeriod(models.Model):
    """Período de medición para metas comerciales."""

    _name = 'sales.goal.period'
    _description = 'Período de Meta Comercial'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_from desc, company_id'
    _rec_name = 'name'

    # ─────────────────────────────────────────────────────────────────
    # Campos principales
    # ─────────────────────────────────────────────────────────────────

    name = fields.Char(
        string='Nombre',
        compute='_compute_name',
        store=True,
        readonly=False,   # permite sobreescritura manual si es necesario
        help='Se genera automáticamente: "Enero 2025", "Q1 2025", "2025".',
    )
    period_type = fields.Selection(
        selection=[
            ('monthly',   'Mensual'),
            ('quarterly', 'Trimestral'),
            ('annual',    'Anual'),
        ],
        string='Tipo de Período',
        required=True,
        default='monthly',
        tracking=True,
    )
    date_from = fields.Date(
        string='Fecha Inicio',
        required=True,
        tracking=True,
    )
    date_to = fields.Date(
        string='Fecha Fin',
        required=True,
        tracking=True,
    )
    state = fields.Selection(
        selection=[
            ('draft',  'Borrador'),
            ('active', 'Activo'),
            ('closed', 'Cerrado'),
        ],
        string='Estado',
        default='draft',
        required=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    goal_ids = fields.One2many(
        'sales.goal',
        'period_id',
        string='Metas',
    )

    # ─────────────────────────────────────────────────────────────────
    # Campos calculados de resumen
    # ─────────────────────────────────────────────────────────────────

    goal_count = fields.Integer(
        string='Nº Metas',
        compute='_compute_goal_count',
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Moneda',
        related='company_id.currency_id',
        readonly=True,
    )
    total_target = fields.Monetary(
        string='Meta Total',
        compute='_compute_totals',
        currency_field='currency_id',
        store=True,
    )
    total_achieved = fields.Monetary(
        string='Logrado Total',
        compute='_compute_totals',
        currency_field='currency_id',
        store=True,
    )
    global_pct = fields.Float(
        string='Cumplimiento Global (%)',
        compute='_compute_totals',
        store=True,
        digits=(5, 2),
    )

    # ─────────────────────────────────────────────────────────────────
    # Restricciones SQL
    # ─────────────────────────────────────────────────────────────────

    _sql_constraints = [
        (
            'unique_period_dates_company_type',
            'UNIQUE(date_from, date_to, company_id, period_type)',
            'Ya existe un período con las mismas fechas, compañía y tipo de período.',
        ),
    ]

    # ─────────────────────────────────────────────────────────────────
    # Restricciones Python
    # ─────────────────────────────────────────────────────────────────

    @api.constrains('date_from', 'date_to')
    def _check_date_order(self):
        """date_to debe ser estrictamente mayor que date_from."""
        for rec in self:
            if rec.date_from and rec.date_to and rec.date_to <= rec.date_from:
                raise ValidationError(
                    _('La fecha de fin (%s) debe ser posterior a la fecha de inicio (%s).')
                    % (rec.date_to, rec.date_from)
                )

    @api.constrains('date_from', 'date_to', 'company_id', 'period_type')
    def _check_date_overlap(self):
        """Las fechas no pueden solaparse para la misma compañía y tipo de período."""
        for rec in self:
            overlapping = self.search([
                ('id', '!=', rec.id),
                ('company_id', '=', rec.company_id.id),
                ('period_type', '=', rec.period_type),
                ('date_from', '<=', rec.date_to),
                ('date_to', '>=', rec.date_from),
            ], limit=1)
            if overlapping:
                raise ValidationError(
                    _('El período "%s" se solapa con el período existente "%s" '
                      'para la misma compañía y tipo.')
                    % (rec.display_name or rec.name, overlapping.name)
                )

    # ─────────────────────────────────────────────────────────────────
    # Métodos computados
    # ─────────────────────────────────────────────────────────────────

    @api.depends('period_type', 'date_from')
    def _compute_name(self):
        """Genera el nombre del período según su tipo y fecha de inicio."""
        # _() en tiempo de compute → respeta el idioma activo del usuario
        month_names = {k: _(v) for k, v in _MONTH_KEYS.items()}
        for rec in self:
            if not rec.date_from:
                rec.name = _('Sin nombre')
                continue
            year = rec.date_from.year
            month = rec.date_from.month
            if rec.period_type == 'monthly':
                rec.name = f"{month_names[month]} {year}"
            elif rec.period_type == 'quarterly':
                quarter = (month - 1) // 3 + 1
                rec.name = f"Q{quarter} {year}"
            else:  # annual
                rec.name = str(year)

    @api.depends('goal_ids')
    def _compute_goal_count(self):
        for rec in self:
            rec.goal_count = len(rec.goal_ids)

    @api.depends('goal_ids.target_amount', 'goal_ids.achieved_amount')
    def _compute_totals(self):
        for rec in self:
            rec.total_target = sum(rec.goal_ids.mapped('target_amount'))
            rec.total_achieved = sum(rec.goal_ids.mapped('achieved_amount'))
            rec.global_pct = (
                (rec.total_achieved / rec.total_target * 100.0)
                if rec.total_target
                else 0.0
            )

    # ─────────────────────────────────────────────────────────────────
    # Acciones de estado
    # ─────────────────────────────────────────────────────────────────

    def action_activate(self):
        """Activa el período; solo desde Borrador."""
        self.filtered(lambda r: r.state == 'draft').write({'state': 'active'})

    def action_close(self):
        """Cierra el período; solo desde Activo."""
        self.filtered(lambda r: r.state == 'active').write({'state': 'closed'})

    def action_reset_draft(self):
        """Regresa a Borrador; solo desde Activo (no Cerrado)."""
        self.filtered(lambda r: r.state == 'active').write({'state': 'draft'})

    # ─────────────────────────────────────────────────────────────────
    # Smart button
    # ─────────────────────────────────────────────────────────────────

    def action_view_goals(self):
        """Abre la lista de metas asociadas a este período."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Metas de %s') % self.name,
            'res_model': 'sales.goal',
            'view_mode': 'list,form',
            'domain': [('period_id', '=', self.id)],
            'context': {'default_period_id': self.id},
        }

    def action_open_generate_wizard(self):
        """Abre el wizard de generación masiva de metas para este período."""
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Generar Metas — %s') % self.name,
            'res_model': 'sales.goal.generate.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_period_id': self.id,
            },
        }
