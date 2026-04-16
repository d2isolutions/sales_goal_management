# -*- coding: utf-8 -*-
"""
Wizard: sales.goal.generate.wizard
Propósito: Generar metas comerciales (sales.goal) de forma masiva
           para un período, tipo de meta y conjunto de asignados.
"""
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class SalesGoalGenerateWizard(models.TransientModel):
    """Wizard de generación masiva de metas comerciales."""

    _name = 'sales.goal.generate.wizard'
    _description = 'Generar Metas Masivamente'

    # ─────────────────────────────────────────────────────────────────
    # Período y compañía
    # ─────────────────────────────────────────────────────────────────

    period_id = fields.Many2one(
        'sales.goal.period',
        string='Período',
        required=True,
        domain=[('state', '=', 'draft')],
        help='Solo se permiten períodos en estado Borrador.',
    )
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        related='period_id.company_id',
        readonly=True,
        store=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Moneda',
        related='period_id.currency_id',
        readonly=True,
    )

    # ─────────────────────────────────────────────────────────────────
    # Tipo de meta y asignados
    # ─────────────────────────────────────────────────────────────────

    goal_type = fields.Selection(
        selection=[
            ('seller',  'Vendedor'),
            ('branch',  'Filial'),
            ('zone',    'Zona'),
            ('company', 'Empresa'),
        ],
        string='Tipo de Meta',
        required=True,
        default='seller',
    )
    user_ids = fields.Many2many(
        'res.users',
        string='Vendedores',
        domain=[('share', '=', False), ('active', '=', True)],
        help='Visible cuando el tipo de meta es "Vendedor".',
    )
    team_ids = fields.Many2many(
        'crm.team',
        string='Equipos / Filiales',
        help='Visible cuando el tipo de meta es "Filial".',
    )
    zone_ids = fields.Many2many(
        'sales.goal.zone',
        string='Zonas',
        help='Visible cuando el tipo de meta es "Zona".',
    )

    # ─────────────────────────────────────────────────────────────────
    # Montos
    # ─────────────────────────────────────────────────────────────────

    distribute_evenly = fields.Boolean(
        string='Distribuir meta total entre asignados',
        default=False,
        help='Si está activo, divide total_target entre la cantidad '
             'de asignados seleccionados. De lo contrario, se asigna '
             'target_amount a cada uno.',
    )
    total_target = fields.Monetary(
        string='Meta Total a Distribuir',
        currency_field='currency_id',
        help='Se divide en partes iguales entre los asignados. '
             'Visible cuando "Distribuir" está activo.',
    )
    target_amount = fields.Monetary(
        string='Meta por Asignado',
        currency_field='currency_id',
        help='Monto asignado a cada vendedor/filial/zona. '
             'Visible cuando "Distribuir" está inactivo.',
    )

    # ─────────────────────────────────────────────────────────────────
    # Campo computado: resumen de asignados
    # ─────────────────────────────────────────────────────────────────

    assignee_count = fields.Integer(
        string='Nº Asignados',
        compute='_compute_assignee_count',
    )
    effective_amount = fields.Monetary(
        string='Meta Efectiva por Asignado',
        currency_field='currency_id',
        compute='_compute_effective_amount',
        help='Monto real que recibirá cada asignado según la '
             'configuración actual.',
    )

    # ─────────────────────────────────────────────────────────────────
    # Cómputos
    # ─────────────────────────────────────────────────────────────────

    @api.depends('goal_type', 'user_ids', 'team_ids', 'zone_ids')
    def _compute_assignee_count(self):
        for rec in self:
            if rec.goal_type == 'seller':
                rec.assignee_count = len(rec.user_ids)
            elif rec.goal_type == 'branch':
                rec.assignee_count = len(rec.team_ids)
            elif rec.goal_type == 'zone':
                rec.assignee_count = len(rec.zone_ids)
            else:  # company
                rec.assignee_count = 1

    @api.depends(
        'distribute_evenly', 'total_target', 'target_amount',
        'assignee_count',
    )
    def _compute_effective_amount(self):
        for rec in self:
            if rec.distribute_evenly:
                count = rec.assignee_count or 1
                rec.effective_amount = rec.total_target / count
            else:
                rec.effective_amount = rec.target_amount

    # ─────────────────────────────────────────────────────────────────
    # Onchange: limpiar asignados al cambiar tipo
    # ─────────────────────────────────────────────────────────────────

    @api.onchange('goal_type')
    def _onchange_goal_type(self):
        self.user_ids = [(5, 0, 0)]
        self.team_ids = [(5, 0, 0)]
        self.zone_ids = [(5, 0, 0)]

    # ─────────────────────────────────────────────────────────────────
    # Validaciones
    # ─────────────────────────────────────────────────────────────────

    def _get_assignee_list(self):
        """
        Retorna la lista de asignados según el goal_type.
        Para 'company' retorna un registro ficticio con id=None.
        """
        if self.goal_type == 'seller':
            return [('seller', u.id, u.name) for u in self.user_ids]
        elif self.goal_type == 'branch':
            return [('branch', t.id, t.name) for t in self.team_ids]
        elif self.goal_type == 'zone':
            return [('zone', z.id, z.name) for z in self.zone_ids]
        else:  # company
            return [('company', None, self.company_id.name)]

    def _validate(self):
        """Validaciones previas a la generación."""
        assignees = self._get_assignee_list()

        # 1. Debe haber asignados (excepto tipo empresa)
        if self.goal_type != 'company' and not assignees:
            raise UserError(
                _('Debes seleccionar al menos un %(tipo)s antes de generar.',
                  tipo=dict(self._fields['goal_type'].selection)[self.goal_type])
            )

        # 2. Monto debe ser positivo
        amount = self.total_target if self.distribute_evenly else self.target_amount
        if amount <= 0:
            raise ValidationError(
                _('El monto de la meta debe ser mayor que cero.')
            )

        # 3. Con distribute_evenly, no dividir entre cero
        if self.distribute_evenly and not assignees:
            raise UserError(_('No hay asignados entre quienes distribuir la meta.'))

        # 4. Detectar duplicados: ya existe una meta para este período + asignado
        SalesGoal = self.env['sales.goal']
        duplicates = []
        for gtype, res_id, label in assignees:
            domain = [
                ('period_id', '=', self.period_id.id),
                ('goal_type', '=', gtype),
            ]
            if gtype == 'seller':
                domain.append(('user_id', '=', res_id))
            elif gtype == 'branch':
                domain.append(('team_id', '=', res_id))
            elif gtype == 'zone':
                domain.append(('zone_id', '=', res_id))
            # company: solo puede haber una meta de empresa por período
            if SalesGoal.search_count(domain):
                duplicates.append(label)

        if duplicates:
            raise UserError(
                _('Ya existen metas para este período y los siguientes '
                  'asignados: %s.\n\n'
                  'Elimínalas primero o escoge asignados distintos.')
                % ', '.join(duplicates)
            )

    # ─────────────────────────────────────────────────────────────────
    # Acción principal
    # ─────────────────────────────────────────────────────────────────

    def action_generate(self):
        """
        Genera una sales.goal por cada asignado seleccionado.

        Pasos:
          1. Validar entradas (monto, asignados, duplicados).
          2. Calcular el monto efectivo por asignado.
          3. Crear las metas en batch.
          4. Retornar acción que muestre las metas del período creadas.
        """
        self.ensure_one()
        self._validate()

        assignees = self._get_assignee_list()
        count = len(assignees) or 1  # 'company' → 1

        # Monto efectivo por asignado
        if self.distribute_evenly:
            amount_each = self.total_target / count
        else:
            amount_each = self.target_amount

        # Construir vals_list
        SalesGoal = self.env['sales.goal']
        vals_list = []
        for gtype, res_id, _label in assignees:
            vals = {
                'period_id':     self.period_id.id,
                'goal_type':     gtype,
                'company_id':    self.company_id.id,
                'target_amount': amount_each,
            }
            if gtype == 'seller':
                vals['user_id'] = res_id
            elif gtype == 'branch':
                vals['team_id'] = res_id
            elif gtype == 'zone':
                vals['zone_id'] = res_id
            vals_list.append(vals)

        created = SalesGoal.create(vals_list)

        # Retornar vista de las metas recién creadas
        return {
            'type': 'ir.actions.act_window',
            'name': _('Metas generadas — %s') % self.period_id.name,
            'res_model': 'sales.goal',
            'view_mode': 'list,form',
            'domain': [('id', 'in', created.ids)],
            'context': {'default_period_id': self.period_id.id},
        }
