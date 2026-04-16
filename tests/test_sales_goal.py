# -*- coding: utf-8 -*-
"""
Tests unitarios — sales_goal_management
=========================================
Cubren:
  1. Restricciones de períodos (solapamiento)
  2. Cómputo de achieved_amount desde sale.order
  3. Cálculo de alert_level con umbrales deterministas
  4. Wizard de generación masiva (batch, distribución, duplicados)
  5. Cómputo de pipeline_amount desde crm.lead
  6. Reglas de seguridad por rol (ir.rule)

Convención:
  - setUpClass crea datos compartidos (solo lectura en los tests).
  - _make_goal / _make_sale_order: helpers para reducir boilerplate.
  - Todos los tests se ejecutan con usuario admin salvo los de seguridad,
    que usan with_user() para activar las ir.rule.
"""
from datetime import date, datetime, time, timedelta

from dateutil.relativedelta import relativedelta

from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestSalesGoal(TransactionCase):
    """Suite de tests para el módulo Gestión de Metas Comerciales."""

    # ─────────────────────────────────────────────────────────────────
    # Setup compartido
    # ─────────────────────────────────────────────────────────────────

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        today = date.today()

        # ── Período del mes actual (estado draft para no disparar cron) ──
        date_from = today.replace(day=1)
        date_to = date_from + relativedelta(months=1, days=-1)
        cls.period = cls.env['sales.goal.period'].create({
            'period_type': 'monthly',
            'date_from':   date_from,
            'date_to':     date_to,
            'state':       'draft',
            'company_id':  cls.company.id,
        })

        # ── Grupos de seguridad ──────────────────────────────────────
        seller_group = cls.env.ref('sales_goal_management.sgm_group_seller')
        leader_group = cls.env.ref('sales_goal_management.sgm_group_team_leader')

        # ── Usuarios internos ────────────────────────────────────────
        cls.user_a = cls.env['res.users'].create({
            'name':      'SGM Test Seller A',
            'login':     'sgm_test_seller_a@test.local',
            'groups_id': [(4, seller_group.id)],
        })
        cls.user_b = cls.env['res.users'].create({
            'name':      'SGM Test Seller B',
            'login':     'sgm_test_seller_b@test.local',
            'groups_id': [(4, seller_group.id)],
        })
        cls.user_leader = cls.env['res.users'].create({
            'name':      'SGM Test Team Leader',
            'login':     'sgm_test_leader@test.local',
            'groups_id': [(4, leader_group.id)],
        })

        # ── Equipo (user_leader como responsable) ───────────────────
        cls.team = cls.env['crm.team'].create({
            'name':    'SGM Test Team',
            'user_id': cls.user_leader.id,
        })

        # ── Zona ────────────────────────────────────────────────────
        cls.zone = cls.env['sales.goal.zone'].create({
            'name':       'SGM Test Zone',
            'code':       'TSGM',
            'company_id': cls.company.id,
            'manager_id': cls.user_leader.id,
            'team_ids':   [(4, cls.team.id)],
        })

        # ── Producto y cliente para órdenes de venta ────────────────
        cls.product = cls.env['product.product'].create({
            'name':       'SGM Test Product',
            'type':       'service',
            'list_price': 1000.0,
        })
        cls.partner = cls.env['res.partner'].create({
            'name':          'SGM Test Customer',
            'customer_rank': 1,
        })

    # ─────────────────────────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────────────────────────

    def _make_goal(self, period=None, goal_type='seller', user=None,
                   team=None, zone=None, target=100_000.0):
        """Crea un sales.goal con los valores mínimos necesarios."""
        vals = {
            'period_id':     (period or self.period).id,
            'goal_type':     goal_type,
            'target_amount': target,
            'company_id':    self.company.id,
        }
        if user:
            vals['user_id'] = user.id
        if team:
            vals['team_id'] = team.id
        if zone:
            vals['zone_id'] = zone.id
        return self.env['sales.goal'].create(vals)

    def _make_confirmed_order(self, user, qty=50, price=1_000.0, order_date=None):
        """Crea y confirma un sale.order para el usuario dado."""
        order_dt = datetime.combine(order_date or date.today(), time.min)
        order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'user_id':    user.id,
            'date_order': order_dt,
            'order_line': [(0, 0, {
                'product_id':       self.product.id,
                'product_uom_qty':  qty,
                'price_unit':       price,
            })],
        })
        order.action_confirm()
        return order

    # ─────────────────────────────────────────────────────────────────
    # 1. Restricciones de período
    # ─────────────────────────────────────────────────────────────────

    def test_goal_period_overlap_raises(self):
        """
        Crear dos períodos del mismo tipo y compañía que se solapan
        debe lanzar ValidationError (_check_date_overlap).
        """
        with self.assertRaises(ValidationError):
            self.env['sales.goal.period'].create({
                'period_type': 'monthly',
                # Solapa con cls.period (mismo inicio, termina antes)
                'date_from':   self.period.date_from,
                'date_to':     self.period.date_from + timedelta(days=10),
                'state':       'draft',
                'company_id':  self.company.id,
            })

    def test_goal_period_different_type_no_overlap(self):
        """
        Dos períodos con el mismo rango de fechas pero distinto tipo
        (monthly vs quarterly) no deben generar restricción de solapamiento.
        """
        period2 = self.env['sales.goal.period'].create({
            'period_type': 'quarterly',      # distinto tipo
            'date_from':   self.period.date_from,
            'date_to':     self.period.date_to,
            'state':       'draft',
            'company_id':  self.company.id,
        })
        self.assertTrue(period2.id > 0)

    def test_goal_period_date_order_constraint(self):
        """date_to debe ser estrictamente posterior a date_from."""
        with self.assertRaises(ValidationError):
            self.env['sales.goal.period'].create({
                'period_type': 'monthly',
                'date_from':   date(2025, 3, 31),
                'date_to':     date(2025, 3, 1),   # date_to < date_from
                'state':       'draft',
                'company_id':  self.company.id,
            })

    # ─────────────────────────────────────────────────────────────────
    # 2. Cómputo de achieved_amount
    # ─────────────────────────────────────────────────────────────────

    def test_goal_achievement_from_confirmed_order(self):
        """
        Confirmar una venta dentro del período y recomputar manualmente
        debe actualizar achieved_amount y achievement_pct.
        """
        goal = self._make_goal(user=self.user_a, target=100_000.0)
        self.assertEqual(goal.achieved_amount, 0.0, "Sin ventas debe ser 0")

        order = self._make_confirmed_order(self.user_a, qty=50, price=1_000.0)
        # order.amount_untaxed = 50 × 1.000 = 50.000

        goal._compute_achieved_amount()
        goal._compute_achievement_pct()

        self.assertAlmostEqual(goal.achieved_amount, order.amount_untaxed, places=2)
        self.assertGreater(goal.achievement_pct, 0.0)
        self.assertAlmostEqual(
            goal.achievement_pct,
            order.amount_untaxed / 100_000.0 * 100.0,
            places=1,
        )

    def test_goal_achievement_ignores_draft_orders(self):
        """Las órdenes en estado draft no deben contabilizarse."""
        goal = self._make_goal(user=self.user_a, target=100_000.0)
        # Crear orden SIN confirmar
        self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'user_id':    self.user_a.id,
            'date_order': datetime.combine(date.today(), time.min),
            'order_line': [(0, 0, {
                'product_id':      self.product.id,
                'product_uom_qty': 50,
                'price_unit':      1_000.0,
            })],
        })
        goal._compute_achieved_amount()
        self.assertEqual(goal.achieved_amount, 0.0, "Órdenes draft no cuentan")

    def test_goal_achievement_respects_date_range(self):
        """Una venta fuera del rango del período no debe contabilizarse."""
        goal = self._make_goal(user=self.user_a, target=100_000.0)
        # Crear orden con fecha en el MES PASADO (fuera del período actual)
        past_date = self.period.date_from - timedelta(days=1)
        order = self._make_confirmed_order(
            self.user_a, qty=50, price=1_000.0, order_date=past_date,
        )
        goal._compute_achieved_amount()
        self.assertEqual(
            goal.achieved_amount, 0.0,
            "Ventas fuera del período no deben sumarse",
        )

    def test_goal_target_must_be_positive(self):
        """El monto de la meta debe ser mayor que cero."""
        with self.assertRaises(ValidationError):
            self._make_goal(user=self.user_a, target=0.0)
        with self.assertRaises(ValidationError):
            self._make_goal(user=self.user_a, target=-500.0)

    def test_goal_entity_required_for_type(self):
        """Cada tipo de meta requiere su entidad correspondiente."""
        # seller sin user_id
        with self.assertRaises(ValidationError):
            self.env['sales.goal'].create({
                'period_id':     self.period.id,
                'goal_type':     'seller',
                'target_amount': 10_000.0,
                'company_id':    self.company.id,
            })
        # branch sin team_id
        with self.assertRaises(ValidationError):
            self.env['sales.goal'].create({
                'period_id':     self.period.id,
                'goal_type':     'branch',
                'target_amount': 10_000.0,
                'company_id':    self.company.id,
            })
        # zone sin zone_id
        with self.assertRaises(ValidationError):
            self.env['sales.goal'].create({
                'period_id':     self.period.id,
                'goal_type':     'zone',
                'target_amount': 10_000.0,
                'company_id':    self.company.id,
            })

    # ─────────────────────────────────────────────────────────────────
    # 3. Cálculo de alert_level
    # ─────────────────────────────────────────────────────────────────

    def test_goal_alert_levels(self):
        """
        Con el período pasado (pct_tiempo = 100 %) los umbrales son:
          critical : achievement_pct < 50 %
          warning  : 50 % ≤ achievement_pct < 80 %
          on_track : achievement_pct ≥ 80 %

        Usamos Enero 2025 (fecha fija pasada) para resultados
        deterministas independientemente de la fecha de ejecución.
        """
        period_past = self.env['sales.goal.period'].create({
            'period_type': 'monthly',
            'date_from':   date(2025, 1, 1),
            'date_to':     date(2025, 1, 31),
            'state':       'draft',
            'company_id':  self.company.id,
        })

        def make_and_check(achieved, expected_level):
            goal = self._make_goal(period=period_past, user=self.user_a, target=100_000.0)
            # Forzar achieved_amount directamente en el campo stored
            goal.write({'achieved_amount': achieved})
            goal._compute_achievement_pct()
            goal._compute_alert_level()
            pct = achieved / 100_000.0 * 100.0
            self.assertEqual(
                goal.alert_level, expected_level,
                f"Con {pct:.0f} % de logro esperaba '{expected_level}', "
                f"pero obtuvo '{goal.alert_level}'",
            )

        make_and_check(95_000.0,  'on_track')   # 95 % ≥ 80 %
        make_and_check(110_000.0, 'on_track')   # 110 % — superó la meta
        make_and_check(60_000.0,  'warning')    # 60 % → 50 ≤ 60 < 80
        make_and_check(30_000.0,  'critical')   # 30 % < 50 %
        make_and_check(49_999.0,  'critical')   # justo bajo el límite crítico
        make_and_check(50_000.0,  'warning')    # justo en el límite warning

    # ─────────────────────────────────────────────────────────────────
    # 4. Wizard de generación masiva
    # ─────────────────────────────────────────────────────────────────

    def test_wizard_generate_goals_fixed_amount(self):
        """
        El wizard crea una meta por vendedor con el monto fijo indicado.
        """
        wizard = self.env['sales.goal.generate.wizard'].create({
            'period_id':        self.period.id,
            'goal_type':        'seller',
            'user_ids':         [(4, self.user_a.id), (4, self.user_b.id)],
            'target_amount':    50_000.0,
            'distribute_evenly': False,
        })
        self.assertEqual(wizard.assignee_count, 2)
        self.assertEqual(wizard.effective_amount, 50_000.0)

        result = wizard.action_generate()
        self.assertEqual(result['type'], 'ir.actions.act_window')

        created_ids = result['domain'][0][2]   # [('id', 'in', [...])]
        created = self.env['sales.goal'].browse(created_ids)
        self.assertEqual(len(created), 2)
        self.assertTrue(
            all(g.target_amount == 50_000.0 for g in created),
            "Cada meta debe tener el monto fijo de 50.000",
        )
        # Los vendedores asignados son user_a y user_b
        assigned_users = created.mapped('user_id')
        self.assertIn(self.user_a, assigned_users)
        self.assertIn(self.user_b, assigned_users)

    def test_wizard_distribute_evenly(self):
        """
        Con distribute_evenly=True, el wizard divide el total entre
        la cantidad de asignados.
        """
        wizard = self.env['sales.goal.generate.wizard'].create({
            'period_id':        self.period.id,
            'goal_type':        'seller',
            'user_ids':         [(4, self.user_a.id), (4, self.user_b.id)],
            'total_target':     100_000.0,
            'distribute_evenly': True,
        })
        self.assertEqual(wizard.assignee_count, 2)
        self.assertAlmostEqual(wizard.effective_amount, 50_000.0, places=2)

        result = wizard.action_generate()
        created_ids = result['domain'][0][2]
        created = self.env['sales.goal'].browse(created_ids)
        self.assertTrue(
            all(abs(g.target_amount - 50_000.0) < 0.01 for g in created),
            "Con distribución equitativa, cada meta debe ser 50.000 (100.000 / 2)",
        )

    def test_wizard_rejects_duplicate_goals(self):
        """
        Si ya existe una meta para el período y el vendedor,
        el wizard debe lanzar UserError.
        """
        # Meta preexistente para user_a
        self._make_goal(user=self.user_a, target=100_000.0)

        wizard = self.env['sales.goal.generate.wizard'].create({
            'period_id':        self.period.id,
            'goal_type':        'seller',
            'user_ids':         [(4, self.user_a.id)],
            'target_amount':    60_000.0,
            'distribute_evenly': False,
        })
        with self.assertRaises(UserError):
            wizard.action_generate()

    def test_wizard_rejects_zero_amount(self):
        """El wizard no debe generar metas con monto cero o negativo."""
        wizard = self.env['sales.goal.generate.wizard'].create({
            'period_id':        self.period.id,
            'goal_type':        'seller',
            'user_ids':         [(4, self.user_a.id)],
            'target_amount':    0.0,
            'distribute_evenly': False,
        })
        with self.assertRaises((UserError, ValidationError)):
            wizard.action_generate()

    def test_wizard_rejects_empty_assignees(self):
        """El wizard debe fallar si no hay vendedores seleccionados."""
        wizard = self.env['sales.goal.generate.wizard'].create({
            'period_id':        self.period.id,
            'goal_type':        'seller',
            'target_amount':    50_000.0,
            'distribute_evenly': False,
            # user_ids vacío intencional
        })
        with self.assertRaises(UserError):
            wizard.action_generate()

    # ─────────────────────────────────────────────────────────────────
    # 5. Cómputo de pipeline_amount
    # ─────────────────────────────────────────────────────────────────

    def test_pipeline_computation(self):
        """
        pipeline_amount = Σ(expected_revenue × probability / 100)
        para oportunidades activas no ganadas dentro del período.
        """
        goal = self._make_goal(user=self.user_a, target=200_000.0)
        mid_period = self.period.date_from + timedelta(days=15)

        self.env['crm.lead'].create({
            'name':             'SGM Pipeline Opp 1',
            'type':             'opportunity',
            'user_id':          self.user_a.id,
            'company_id':       self.company.id,
            'expected_revenue': 100_000.0,
            'probability':      50.0,
            'date_deadline':    mid_period,
        })
        self.env['crm.lead'].create({
            'name':             'SGM Pipeline Opp 2',
            'type':             'opportunity',
            'user_id':          self.user_a.id,
            'company_id':       self.company.id,
            'expected_revenue': 80_000.0,
            'probability':      75.0,
            'date_deadline':    mid_period,
        })

        goal._compute_pipeline_amount()

        expected = (100_000.0 * 0.50) + (80_000.0 * 0.75)  # 50.000 + 60.000 = 110.000
        self.assertAlmostEqual(goal.pipeline_amount, expected, places=2)

    def test_pipeline_excludes_won_opportunities(self):
        """Las oportunidades ganadas no deben incluirse en el pipeline."""
        goal = self._make_goal(user=self.user_a, target=200_000.0)
        mid_period = self.period.date_from + timedelta(days=15)

        lead = self.env['crm.lead'].create({
            'name':             'SGM Won Opp',
            'type':             'opportunity',
            'user_id':          self.user_a.id,
            'company_id':       self.company.id,
            'expected_revenue': 100_000.0,
            'probability':      80.0,
            'date_deadline':    mid_period,
        })
        # Mover a stage ganada (si existe)
        won_stage = self.env['crm.stage'].search([('is_won', '=', True)], limit=1)
        if won_stage:
            lead.write({'stage_id': won_stage.id})
            goal._compute_pipeline_amount()
            self.assertEqual(
                goal.pipeline_amount, 0.0,
                "Oportunidades en stage ganada no deben contar en el pipeline",
            )

    def test_pipeline_excludes_out_of_period_leads(self):
        """Oportunidades fuera del rango del período no deben contarse."""
        goal = self._make_goal(user=self.user_a, target=200_000.0)
        out_of_period = self.period.date_to + timedelta(days=5)

        self.env['crm.lead'].create({
            'name':             'SGM Out-of-period Opp',
            'type':             'opportunity',
            'user_id':          self.user_a.id,
            'company_id':       self.company.id,
            'expected_revenue': 100_000.0,
            'probability':      80.0,
            'date_deadline':    out_of_period,  # fuera del período
        })
        goal._compute_pipeline_amount()
        self.assertEqual(goal.pipeline_amount, 0.0)

    # ─────────────────────────────────────────────────────────────────
    # 6. Reglas de seguridad (ir.rule)
    # ─────────────────────────────────────────────────────────────────

    def test_security_seller_sees_only_own_goals(self):
        """
        Un vendedor (sgm_group_seller) solo ve las metas donde
        user_id coincide con el suyo. Las metas de otros vendedores
        no deben aparecer en su búsqueda.
        """
        goal_a = self._make_goal(user=self.user_a, target=100_000.0)
        goal_b = self._make_goal(user=self.user_b, target=80_000.0)

        # Buscar con el contexto de user_a
        SG_as_a = self.env['sales.goal'].with_user(self.user_a)
        visible = SG_as_a.search([('period_id', '=', self.period.id)])

        self.assertIn(goal_a, visible, "user_a debe ver su propia meta")
        self.assertNotIn(goal_b, visible, "user_a NO debe ver la meta de user_b")

    def test_security_team_leader_sees_branch_goals(self):
        """
        Un líder de equipo ve las metas de tipo branch asignadas a su equipo
        (team_id.user_id = uid). Un vendedor sin ese rol no debe verlas.
        """
        # Meta de filial: team_id = cls.team; user_leader es responsable
        goal_branch = self._make_goal(
            goal_type='branch',
            team=self.team,
            target=500_000.0,
        )

        # user_a (solo vendedor) no debe ver la meta de filial
        SG_as_a = self.env['sales.goal'].with_user(self.user_a)
        self.assertFalse(
            SG_as_a.search([('id', '=', goal_branch.id)]),
            "Un vendedor sin rol de líder no debe ver metas de filial ajenas",
        )

        # user_leader (líder del equipo) SÍ debe verla
        SG_as_leader = self.env['sales.goal'].with_user(self.user_leader)
        self.assertTrue(
            bool(SG_as_leader.search([('id', '=', goal_branch.id)])),
            "El líder de equipo debe ver las metas de filial de su equipo",
        )

    def test_security_seller_cannot_write(self):
        """
        Un vendedor no debe poder modificar un sales.goal
        (perm_write=False en la ir.rule del vendedor).
        """
        goal_a = self._make_goal(user=self.user_a, target=100_000.0)
        with self.assertRaises(Exception):
            # Cualquier excepción de permisos es válida (AccessError)
            goal_a.with_user(self.user_a).write({'target_amount': 9_999.0})
