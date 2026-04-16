# -*- coding: utf-8 -*-
"""
Modelo: sales.goal
Propósito: Meta individual asignada a un vendedor, filial, zona o empresa
           dentro de un período de medición.
"""
from datetime import datetime, time

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SalesGoal(models.Model):
    """Meta comercial individual con seguimiento de cumplimiento."""

    _name = 'sales.goal'
    _description = 'Meta Comercial'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'period_id desc, goal_type, name'
    _rec_name = 'name'

    # ─────────────────────────────────────────────────────────────────
    # Identificación
    # ─────────────────────────────────────────────────────────────────

    name = fields.Char(
        string='Nombre',
        compute='_compute_name',
        store=True,
        help='Generado automáticamente: "Vendedor — Período — Monto".',
    )

    # ─────────────────────────────────────────────────────────────────
    # Relaciones de período y compañía
    # ─────────────────────────────────────────────────────────────────

    period_id = fields.Many2one(
        'sales.goal.period',
        string='Período',
        required=True,
        ondelete='cascade',
        index=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Moneda',
        related='company_id.currency_id',
        readonly=True,
        store=True,
    )

    # ─────────────────────────────────────────────────────────────────
    # Tipo de meta y entidades asignadas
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
        tracking=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Vendedor',
        ondelete='set null',
        domain=[('share', '=', False)],
        tracking=True,
        help='Requerido cuando el tipo de meta es "Vendedor".',
    )
    team_id = fields.Many2one(
        'crm.team',
        string='Equipo / Filial',
        ondelete='set null',
        tracking=True,
        help='Requerido cuando el tipo de meta es "Filial".',
    )
    zone_id = fields.Many2one(
        'sales.goal.zone',
        string='Zona',
        ondelete='set null',
        tracking=True,
        help='Requerido cuando el tipo de meta es "Zona".',
    )

    # ─────────────────────────────────────────────────────────────────
    # Montos de la meta
    # ─────────────────────────────────────────────────────────────────

    target_amount = fields.Monetary(
        string='Meta (Monto)',
        currency_field='currency_id',
        required=True,
        tracking=True,
    )
    # Los campos siguientes son computed+stored; se actualizan por cron
    # o cuando cambian los campos de origen directamente en el goal.
    achieved_amount = fields.Monetary(
        string='Logrado',
        currency_field='currency_id',
        compute='_compute_achieved_amount',
        store=True,
        tracking=True,
        help='Suma de pedidos de venta confirmados dentro del período, '
             'filtrados por el tipo de meta.',
    )
    achievement_pct = fields.Float(
        string='Cumplimiento (%)',
        compute='_compute_achievement_pct',
        store=True,
        digits=(5, 2),
    )
    gap_amount = fields.Monetary(
        string='Brecha',
        currency_field='currency_id',
        compute='_compute_gap_amount',
        store=True,
        help='target_amount − achieved_amount. Negativo = superó la meta.',
    )
    projected_amount = fields.Monetary(
        string='Proyección Lineal',
        currency_field='currency_id',
        compute='_compute_projected_amount',
        store=True,
        help='Proyección al cierre del período basada en la tasa diaria actual.',
    )
    pipeline_amount = fields.Monetary(
        string='Pipeline Ponderado',
        currency_field='currency_id',
        compute='_compute_pipeline_amount',
        store=True,
        help='Suma de oportunidades CRM activas × (probabilidad / 100).',
    )

    # ─────────────────────────────────────────────────────────────────
    # Líneas de detalle
    # ─────────────────────────────────────────────────────────────────

    line_ids = fields.One2many(
        'sales.goal.line',
        'goal_id',
        string='Detalle de Cumplimiento',
        help='Ventas y oportunidades que aportan a esta meta. '
             'Se recalculan automáticamente por el cron diario.',
    )
    # Vistas filtradas de líneas — usadas en los tabs del formulario
    sale_line_ids = fields.One2many(
        'sales.goal.line',
        'goal_id',
        string='Ventas Confirmadas',
        domain=[('source_type', '=', 'sale')],
    )
    opportunity_line_ids = fields.One2many(
        'sales.goal.line',
        'goal_id',
        string='Oportunidades Pipeline',
        domain=[('source_type', '=', 'opportunity')],
    )
    line_count = fields.Integer(
        string='Nº Registros',
        compute='_compute_line_count',
    )

    # ─────────────────────────────────────────────────────────────────
    # Notas / comentarios internos
    # ─────────────────────────────────────────────────────────────────

    notes = fields.Html(
        string='Notas',
        sanitize=True,
        help='Comentarios, observaciones o contexto sobre esta meta.',
    )

    # ─────────────────────────────────────────────────────────────────
    # Estado y semáforo
    # ─────────────────────────────────────────────────────────────────

    state = fields.Selection(
        string='Estado del Período',
        related='period_id.state',
        store=True,
    )
    alert_level = fields.Selection(
        selection=[
            ('on_track', 'En Meta'),
            ('warning',  'Alerta'),
            ('critical', 'Crítico'),
        ],
        string='Nivel de Alerta',
        compute='_compute_alert_level',
        store=True,
        help='Semáforo de cumplimiento basado en tiempo transcurrido vs. logro.',
    )
    last_alert_level = fields.Selection(
        selection=[
            ('on_track', 'En Meta'),
            ('warning',  'Alerta'),
            ('critical', 'Crítico'),
        ],
        string='Último Nivel Notificado',
        default='on_track',
        copy=False,
        help='Nivel de alerta en el último envío de notificación. '
             'Permite detectar escalaciones y evitar notificaciones repetidas.',
    )

    # ─────────────────────────────────────────────────────────────────
    # Contador de líneas
    # ─────────────────────────────────────────────────────────────────

    @api.depends('line_ids')
    def _compute_line_count(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)

    # ─────────────────────────────────────────────────────────────────
    # Restricciones Python
    # ─────────────────────────────────────────────────────────────────

    @api.constrains('goal_type', 'user_id', 'team_id', 'zone_id')
    def _check_entity_required(self):
        """Valida que la entidad correspondiente al tipo esté definida."""
        messages = {
            'seller': (_('Se requiere un Vendedor para metas de tipo "Vendedor".'),
                       lambda r: r.user_id),
            'branch': (_('Se requiere un Equipo/Filial para metas de tipo "Filial".'),
                       lambda r: r.team_id),
            'zone':   (_('Se requiere una Zona para metas de tipo "Zona".'),
                       lambda r: r.zone_id),
        }
        for rec in self:
            entry = messages.get(rec.goal_type)
            if entry:
                msg, check = entry
                if not check(rec):
                    raise ValidationError(msg)

    @api.constrains('target_amount')
    def _check_target_positive(self):
        for rec in self:
            if rec.target_amount <= 0:
                raise ValidationError(
                    _('El monto de la meta debe ser mayor que cero.')
                )

    # ─────────────────────────────────────────────────────────────────
    # Métodos de soporte interno
    # ─────────────────────────────────────────────────────────────────

    def _get_period_progress(self):
        """
        Retorna (elapsed_days, total_days, pct_tiempo) para el período actual.
        Usa min(hoy, date_to) para no salirse del rango del período.
        """
        today = fields.Date.today()
        date_from = self.period_id.date_from
        date_to = self.period_id.date_to
        total_days = (date_to - date_from).days + 1
        effective_today = min(today, date_to)
        # Si hoy es antes del inicio, no ha comenzado
        if effective_today < date_from:
            return 0, total_days, 0.0
        elapsed_days = (effective_today - date_from).days + 1
        pct_tiempo = (elapsed_days / total_days * 100.0) if total_days else 0.0
        return elapsed_days, total_days, pct_tiempo

    def _build_sale_order_domain(self):
        """Construye el dominio base para buscar sale.order del goal."""
        date_from_dt = datetime.combine(self.period_id.date_from, time.min)
        date_to_dt = datetime.combine(self.period_id.date_to, time.max)
        domain = [
            ('state', '=', 'sale'),
            ('date_order', '>=', date_from_dt),
            ('date_order', '<=', date_to_dt),
            ('company_id', '=', self.company_id.id),
        ]
        if self.goal_type == 'seller' and self.user_id:
            domain.append(('user_id', '=', self.user_id.id))
        elif self.goal_type == 'branch' and self.team_id:
            domain.append(('team_id', '=', self.team_id.id))
        elif self.goal_type == 'zone' and self.zone_id:
            # Filtra por los equipos asociados a la zona
            team_ids = self.zone_id.team_ids.ids
            if team_ids:
                domain.append(('team_id', 'in', team_ids))
        # goal_type == 'company': solo se filtra por company_id (ya incluido)
        return domain

    def _build_crm_lead_domain(self):
        """Construye el dominio base para buscar crm.lead del goal."""
        domain = [
            ('type', '=', 'opportunity'),
            ('active', '=', True),           # leads perdidos están archivados
            ('stage_id.is_won', '=', False),  # excluye ganados
            ('company_id', '=', self.company_id.id),
        ]
        # Filtro de fecha: oportunidades con fecha cierre esperada en el período
        domain += [
            '|',
            ('date_deadline', '=', False),
            '&',
            ('date_deadline', '>=', self.period_id.date_from),
            ('date_deadline', '<=', self.period_id.date_to),
        ]
        if self.goal_type == 'seller' and self.user_id:
            domain.append(('user_id', '=', self.user_id.id))
        elif self.goal_type == 'branch' and self.team_id:
            domain.append(('team_id', '=', self.team_id.id))
        elif self.goal_type == 'zone' and self.zone_id:
            team_ids = self.zone_id.team_ids.ids
            if team_ids:
                domain.append(('team_id', 'in', team_ids))
        return domain

    # ─────────────────────────────────────────────────────────────────
    # Campos computados
    # ─────────────────────────────────────────────────────────────────

    @api.depends(
        'user_id', 'team_id', 'zone_id',
        'period_id', 'period_id.name',
        'target_amount', 'currency_id',
        'goal_type', 'company_id',
    )
    def _compute_name(self):
        for rec in self:
            parts = []
            # Entidad
            if rec.goal_type == 'seller' and rec.user_id:
                parts.append(rec.user_id.name)
            elif rec.goal_type == 'branch' and rec.team_id:
                parts.append(rec.team_id.name)
            elif rec.goal_type == 'zone' and rec.zone_id:
                parts.append(rec.zone_id.name)
            elif rec.goal_type == 'company' and rec.company_id:
                parts.append(rec.company_id.name)
            # Período
            if rec.period_id:
                parts.append(rec.period_id.name)
            # Monto
            if rec.target_amount and rec.currency_id:
                sym = rec.currency_id.symbol or ''
                parts.append(f"{sym}{rec.target_amount:,.2f}")
            rec.name = ' — '.join(parts) if parts else _('Meta sin definir')

    @api.depends(
        'period_id.date_from', 'period_id.date_to',
        'goal_type', 'user_id', 'team_id', 'zone_id', 'company_id',
    )
    def _compute_achieved_amount(self):
        """
        Suma el amount_untaxed de los pedidos de venta confirmados
        que caen dentro del período y corresponden a la entidad del goal.
        Usa read_group para eficiencia en grandes volúmenes.
        """
        SaleOrder = self.env['sale.order']
        for rec in self:
            if not rec.period_id:
                rec.achieved_amount = 0.0
                continue
            domain = rec._build_sale_order_domain()
            result = SaleOrder.read_group(domain, ['amount_untaxed:sum'], [])
            rec.achieved_amount = result[0]['amount_untaxed'] or 0.0 if result else 0.0

    @api.depends('achieved_amount', 'target_amount')
    def _compute_achievement_pct(self):
        for rec in self:
            rec.achievement_pct = (
                (rec.achieved_amount / rec.target_amount * 100.0)
                if rec.target_amount
                else 0.0
            )

    @api.depends('target_amount', 'achieved_amount')
    def _compute_gap_amount(self):
        for rec in self:
            rec.gap_amount = rec.target_amount - rec.achieved_amount

    @api.depends(
        'achieved_amount',
        'period_id.date_from', 'period_id.date_to',
    )
    def _compute_projected_amount(self):
        """
        Proyección lineal al cierre: (logrado / días_transcurridos) × días_totales.
        Si el período no ha comenzado o no hay logro, proyecta 0.
        """
        for rec in self:
            if not rec.period_id or not rec.achieved_amount:
                rec.projected_amount = 0.0
                continue
            elapsed_days, total_days, _ = rec._get_period_progress()
            if elapsed_days <= 0:
                rec.projected_amount = 0.0
            else:
                daily_rate = rec.achieved_amount / elapsed_days
                rec.projected_amount = daily_rate * total_days

    @api.depends(
        'period_id.date_from', 'period_id.date_to',
        'goal_type', 'user_id', 'team_id', 'zone_id', 'company_id',
    )
    def _compute_pipeline_amount(self):
        """
        Suma ponderada de oportunidades CRM activas (no ganadas, no perdidas)
        con fecha de cierre estimada dentro del período.
        Fórmula: Σ (expected_revenue × probability / 100)
        """
        Lead = self.env['crm.lead']
        for rec in self:
            if not rec.period_id:
                rec.pipeline_amount = 0.0
                continue
            domain = rec._build_crm_lead_domain()
            leads = Lead.search(domain)
            rec.pipeline_amount = sum(
                (lead.expected_revenue or 0.0) * (lead.probability or 0.0) / 100.0
                for lead in leads
            )

    @api.depends(
        'achievement_pct',
        'period_id.date_from', 'period_id.date_to',
    )
    def _compute_alert_level(self):
        """
        Semáforo de cumplimiento:
        - critical : tiempo > 50% Y cumplimiento < 50%
        - warning  : tiempo > 30% Y cumplimiento < (tiempo - 20pp)
        - on_track : cualquier otro caso
        """
        for rec in self:
            if not rec.period_id:
                rec.alert_level = 'on_track'
                continue
            _, _, pct_tiempo = rec._get_period_progress()
            pct = rec.achievement_pct

            if pct_tiempo > 50.0 and pct < 50.0:
                rec.alert_level = 'critical'
            elif pct_tiempo > 30.0 and pct < (pct_tiempo - 20.0):
                rec.alert_level = 'warning'
            else:
                rec.alert_level = 'on_track'

    # ─────────────────────────────────────────────────────────────────
    # Reconstrucción de líneas de detalle
    # ─────────────────────────────────────────────────────────────────

    def _compute_goal_lines(self):
        """
        Reconstruye las líneas de detalle (sales.goal.line) para cada goal
        del recordset.

        Proceso:
          1. Elimina todas las líneas existentes del goal.
          2. Busca sale.orders confirmadas dentro del período/asignación.
          3. Busca crm.leads activas dentro del período/asignación.
          4. Crea las nuevas líneas en batch (un solo create por goal).

        Llamado desde _cron_recompute_goals() y disponible para invocación
        manual desde un botón de vista (en sprints futuros).
        """
        GoalLine = self.env['sales.goal.line']
        for rec in self:
            if not rec.period_id:
                continue

            # ── 1. Eliminar líneas existentes ─────────────────────────
            GoalLine.search([('goal_id', '=', rec.id)]).unlink()

            vals_list = []

            # ── 2. Ventas confirmadas ─────────────────────────────────
            sale_domain = rec._build_sale_order_domain()
            orders = self.env['sale.order'].search(sale_domain)
            for order in orders:
                vals_list.append({
                    'goal_id':        rec.id,
                    'source_type':    'sale',
                    'sale_order_id':  order.id,
                    'amount':         order.amount_untaxed,
                    'probability':    100.0,
                    'date':           order.date_order.date() if order.date_order else False,
                })

            # ── 3. Oportunidades CRM activas ─────────────────────────
            lead_domain = rec._build_crm_lead_domain()
            leads = self.env['crm.lead'].search(lead_domain)
            for lead in leads:
                vals_list.append({
                    'goal_id':      rec.id,
                    'source_type':  'opportunity',
                    'lead_id':      lead.id,
                    'amount':       lead.expected_revenue or 0.0,
                    'probability':  lead.probability or 0.0,
                    'date':         lead.date_deadline or False,
                })

            # ── 4. Crear todas las líneas en batch ────────────────────
            if vals_list:
                GoalLine.create(vals_list)

    def action_recompute_lines(self):
        """Botón manual para reconstruir las líneas de detalle."""
        self._compute_goal_lines()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Líneas actualizadas'),
                'message': _('Las líneas de detalle se han reconstruido correctamente.'),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_view_sale_orders(self):
        """Abre los pedidos de venta confirmados que aportan a esta meta."""
        self.ensure_one()
        domain = self._build_sale_order_domain()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Ventas — %s') % self.name,
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': domain,
        }

    def action_view_opportunities(self):
        """Abre las oportunidades CRM activas del pipeline de esta meta."""
        self.ensure_one()
        domain = self._build_crm_lead_domain()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Pipeline — %s') % self.name,
            'res_model': 'crm.lead',
            'view_mode': 'list,form',
            'domain': domain,
        }

    # ─────────────────────────────────────────────────────────────────
    # Cron
    # ─────────────────────────────────────────────────────────────────

    @api.model
    def _cron_recompute_goals(self):
        """
        Recalcula todos los campos computados de goals cuyo período esté activo.
        Diseñado para ejecutarse diariamente (ver data/sales_goal_cron.xml).

        Orden de ejecución:
          1. Campos numéricos (achieved, pct, gap, projected, pipeline, alert)
          2. Líneas de detalle (borrar + recrear)
        """
        active_goals = self.search([('period_id.state', '=', 'active')])
        if not active_goals:
            return

        # Campos computados — orden de dependencias
        active_goals._compute_achieved_amount()
        active_goals._compute_achievement_pct()
        active_goals._compute_gap_amount()
        active_goals._compute_projected_amount()
        active_goals._compute_pipeline_amount()
        active_goals._compute_alert_level()

        # Líneas de detalle — más costoso, al final
        active_goals._compute_goal_lines()

    # ─────────────────────────────────────────────────────────────────
    # Sistema de alertas
    # ─────────────────────────────────────────────────────────────────

    def _get_alert_recipients(self):
        """
        Retorna la lista de IDs de partner que deben recibir la alerta
        según el tipo de meta y el nivel de alerta actual.

        Reglas:
          warning  → vendedor + líder del equipo
          critical → vendedor + líder del equipo + gerente de zona
        """
        self.ensure_one()
        partners = self.env['res.partner']
        if self.user_id:
            partners |= self.user_id.partner_id
        if self.team_id and self.team_id.user_id:
            partners |= self.team_id.user_id.partner_id
        if self.alert_level == 'critical' and self.zone_id and self.zone_id.manager_id:
            partners |= self.zone_id.manager_id.partner_id
        return partners

    def _post_alert_chatter_message(self):
        """
        Publica una nota interna en el chatter con el resumen del estado
        de la meta y notifica a los destinatarios vía inbox de Odoo.
        """
        self.ensure_one()
        recipients = self._get_alert_recipients()
        if not recipients:
            return

        today = fields.Date.today()
        remaining_days = max(0, (self.period_id.date_to - today).days)
        sym = self.currency_id.symbol or ''

        icon = '⚠️' if self.alert_level == 'warning' else '🔴'
        level_label = dict(self._fields['alert_level'].selection).get(
            self.alert_level, self.alert_level
        )

        body = (
            f'<p><strong>{icon} Nivel de Alerta escalado a: {level_label}</strong></p>'
            f'<table style="border-collapse:collapse;font-size:13px;">'
            f'<tr><td style="padding:4px 10px 4px 0;color:#666;">🎯 Meta</td>'
            f'<td style="padding:4px 0;font-weight:bold;">'
            f'{sym}{self.target_amount:,.2f}</td></tr>'
            f'<tr><td style="padding:4px 10px 4px 0;color:#666;">✅ Logrado</td>'
            f'<td style="padding:4px 0;color:#198754;font-weight:bold;">'
            f'{sym}{self.achieved_amount:,.2f} ({self.achievement_pct:.1f}%)</td></tr>'
            f'<tr><td style="padding:4px 10px 4px 0;color:#666;">📉 Brecha</td>'
            f'<td style="padding:4px 0;color:#dc3545;font-weight:bold;">'
            f'{sym}{self.gap_amount:,.2f}</td></tr>'
            f'<tr><td style="padding:4px 10px 4px 0;color:#666;">🔮 Pipeline</td>'
            f'<td style="padding:4px 0;">{sym}{self.pipeline_amount:,.2f}</td></tr>'
            f'<tr><td style="padding:4px 10px 4px 0;color:#666;">📅 Días restantes</td>'
            f'<td style="padding:4px 0;font-weight:bold;">{remaining_days}</td></tr>'
            f'</table>'
        )

        self.message_post(
            body=body,
            partner_ids=recipients.ids,
            message_type='comment',
            subtype_xmlid='mail.mt_note',
        )

    @api.model
    def _cron_check_alerts(self):
        """
        Detecta escalaciones de nivel de alerta y envía notificaciones.

        Lógica de escalación:
          - Solo notifica cuando el nivel SUBE:
              on_track → warning   (envía template warning)
              on_track → critical  (envía template critical)
              warning  → critical  (envía template critical)
          - Si el nivel baja (recuperación), actualiza last_alert_level
            silenciosamente sin enviar notificación.
          - Evita spam: no reenvía si el nivel no cambió.

        Destinatarios por nivel:
          warning  → vendedor + líder del equipo
          critical → vendedor + líder del equipo + gerente de zona
        """
        _ALERT_RANK = {'on_track': 0, 'warning': 1, 'critical': 2}

        active_goals = self.search([('period_id.state', '=', 'active')])
        if not active_goals:
            return

        tmpl_warning = self.env.ref(
            'sales_goal_management.sgm_mail_template_warning',
            raise_if_not_found=False,
        )
        tmpl_critical = self.env.ref(
            'sales_goal_management.sgm_mail_template_critical',
            raise_if_not_found=False,
        )

        goals_to_update = []  # [(goal, new_level)] para actualizar en batch al final

        for goal in active_goals:
            prev_rank = _ALERT_RANK.get(goal.last_alert_level or 'on_track', 0)
            curr_rank = _ALERT_RANK.get(goal.alert_level, 0)

            if curr_rank == prev_rank:
                continue  # Sin cambio — no hacer nada

            if curr_rank < prev_rank:
                # Recuperación: actualizar silenciosamente
                goals_to_update.append((goal, goal.alert_level))
                continue

            # ── Escalación detectada: notificar ──────────────────────

            # 1. Email vía template
            template = tmpl_warning if goal.alert_level == 'warning' else tmpl_critical
            if template:
                try:
                    template.send_mail(
                        goal.id,
                        force_send=True,
                        raise_exception=False,
                    )
                except Exception:
                    # No interrumpir el cron por fallo de envío de correo
                    pass

            # 2. Notificación interna en chatter + inbox Odoo
            try:
                goal._post_alert_chatter_message()
            except Exception:
                pass

            goals_to_update.append((goal, goal.alert_level))

        # Actualizar last_alert_level en batch (evita N writes individuales)
        for goal, new_level in goals_to_update:
            goal.sudo().write({'last_alert_level': new_level})
