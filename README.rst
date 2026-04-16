.. image:: static/description/icon.png
   :align: right
   :width: 96px

==================================
Gestión de Metas Comerciales
==================================

**Versión**: 17.0.1.0.0 | **Licencia**: LGPL-3 | **Autor**: D2i Solutions

.. contents::
   :local:
   :depth: 2


Descripción
===========

Módulo para definir, asignar y monitorear **metas de ventas** por vendedor,
equipo de ventas (filial), zona geográfica y empresa, dentro de períodos
configurables (mensual, trimestral o anual).

Ofrece visibilidad completa del desempeño comercial con semáforos de alerta,
integración en tiempo real con CRM y Ventas, y notificaciones automáticas
cuando una meta entra en zona de riesgo.


Características principales
=============================

Metas y períodos
----------------

* Definición de **períodos** de medición: mensual, trimestral o anual.
* Metas asignadas por cuatro dimensiones:

  - **Vendedor** – meta individual por usuario.
  - **Filial** – meta por equipo de ventas (``crm.team``).
  - **Zona** – meta por zona geográfica (agrupa equipos).
  - **Empresa** – meta global de la compañía.

* Wizard de **generación masiva** de metas con distribución equitativa
  opcional del monto total entre los asignados.

Seguimiento automático
----------------------

* ``achieved_amount`` calculado desde pedidos de venta confirmados
  (``sale.order`` en estado ``sale``).
* ``pipeline_amount`` calculado desde oportunidades CRM activas ponderadas
  por probabilidad (excluye ganadas y archivadas).
* ``projected_amount``: proyección lineal al cierre del período.
* Recálculo diario vía **cron** (06:00 UTC) con segundo cron de alertas
  (06:30 UTC) que detecta escalaciones y envía correos electrónicos.

Semáforo de alerta
------------------

Niveles calculados en función del tiempo transcurrido vs. logro:

+------------+---------------------------------------+
| Nivel      | Condición                             |
+============+=======================================+
| 🟢 En Meta | Cumplimiento adecuado al tiempo       |
+------------+---------------------------------------+
| 🟡 Alerta  | Rezago moderado respecto al período   |
+------------+---------------------------------------+
| 🔴 Crítico | Tiempo > 50 % y cumplimiento < 50 %   |
+------------+---------------------------------------+

Integración CRM y Ventas
------------------------

* **crm.lead**: smart button *Metas* + pestaña *Metas Relacionadas* con
  aporte ponderado (``expected_revenue × probability / 100``).
* **sale.order**: smart button *Metas* que muestra las metas activas a las
  que contribuye el pedido.
* Al confirmar una orden, los goals relacionados se recomputan en tiempo real.

Dashboard
---------

Vista SQL de solo lectura (``_auto = False``) con pivot y gráfico de barras
adaptativos al rol del usuario:

* **Gerente Comercial** → panorama completo agrupado por tipo de meta.
* **Gerente de Zona** → filtra por zonas propias, agrupa por zona.
* **Líder de Equipo** → filtra por equipos propios, agrupa por equipo.
* **Vendedor** → solo sus metas personales.

Seguridad por roles
-------------------

Cuatro grupos en jerarquía ascendente (cada uno implica los inferiores):

1. ``sgm_group_seller`` — Vendedor: solo lectura de sus metas.
2. ``sgm_group_team_leader`` — Líder de Equipo: lectura de metas de su equipo.
3. ``sgm_group_zone_manager`` — Gerente de Zona: lectura de metas de su zona.
4. ``sgm_group_manager`` — Gerente Comercial: CRUD completo + configuración.


Instalación y dependencias
===========================

Dependencias de módulos
-----------------------

.. code-block:: text

   sale
   crm
   sales_team
   mail

Odoo.sh / Docker
----------------

No requiere librerías Python adicionales. Compatible con Odoo 17.0 Community
y Enterprise.

Para activar los datos demo al instalar:

.. code-block:: bash

   odoo-bin -i sales_goal_management --load-demo


Configuración
=============

1. **Asignar roles**: ir a *Ajustes → Usuarios* y asignar el grupo
   ``Gestión de Metas Comerciales / Gerente Comercial`` a los responsables.

2. **Crear zonas** *(opcional)*: *Metas Comerciales → Configuración → Zonas
   de Ventas*. Asignar equipos y un gerente de zona.

3. **Crear un período**:

   a. *Metas Comerciales → Configuración → Períodos* → **Nuevo**.
   b. Seleccionar tipo (Mensual / Trimestral / Anual), fechas y compañía.
   c. Clic en **Activar** para que el período acepte metas y sea visible
      en el dashboard.

4. **Generar metas**:

   a. Abrir el período activo.
   b. Clic en **Generar Metas...** (wizard).
   c. Seleccionar tipo, asignados y monto (fijo por asignado o total
      a distribuir equitativamente).
   d. Clic en **Generar Metas** — las metas se crean y quedan visibles
      en la pestaña *Metas* del período.

5. **Configurar destinatarios de alertas**: Las plantillas de correo
   (*SGM: Alerta de Meta — Warning/Crítico*) están en *Ajustes → Técnico →
   Correo electrónico → Plantillas*. Se envían automáticamente por el cron
   cuando el nivel de alerta escala.


Guía de uso
===========

Para vendedores
---------------

Acceder a *Metas Comerciales → Mis Metas* para ver el estado de las metas
propias: porcentaje de cumplimiento, pipeline ponderado y días restantes.

Desde cualquier oportunidad CRM o pedido de venta confirmado, el smart button
**Metas** muestra las metas activas a las que contribuye ese documento.

Para gerentes
-------------

* *Metas Comerciales → Metas → Todas las Metas*: vista completa con filtros
  por alerta, tipo de meta, período y vendedor.
* *Metas Comerciales → Reportes → Dashboard*: pivot y gráfico interactivos
  filtrados automáticamente por el rol del usuario.
* Botón **Recalcular Líneas** en el formulario de una meta para forzar
  la reconstrucción del detalle de ventas y oportunidades sin esperar al cron.

Crons
-----

+------------------------------------------+-----------+-------+
| Tarea                                    | Intervalo | UTC   |
+==========================================+===========+=======+
| Recálculo Diario de Metas Comerciales    | 1 día     | 06:00 |
+------------------------------------------+-----------+-------+
| Verificación de Alertas de Metas         | 1 día     | 06:30 |
+------------------------------------------+-----------+-------+

Los horarios se pueden ajustar desde *Ajustes → Técnico → Automatización →
Acciones Programadas* sin que una actualización del módulo los restaure
(``noupdate="1"``).


Issues conocidos y roadmap
===========================

* **Múltiples monedas**: los montos se calculan en la moneda de la compañía.
  La conversión multi-moneda entre compañías no está implementada.
* **Reportes PDF**: no incluidos en esta versión; planificados para v1.1.
* **Metas de tipo "Empresa" en dashboard**: la regla de seguridad de
  Gerente de Zona no cubre metas de empresa de equipos externos a su zona
  (se implementará junto con el campo ``zone_id`` en ``crm.team``).
* **Alertas de recuperación**: si un nivel de alerta baja (p.ej. critical →
  warning), se actualiza ``last_alert_level`` silenciosamente sin enviar
  correo de recuperación. Esto es intencional para evitar spam.
* **Rendimiento con gran volumen**: ``_compute_goal_ids`` en ``crm.lead``
  carga todos los goals activos en memoria. Para instancias con > 10.000
  goals activos simultáneos se recomienda revisar la lógica de caching.


Changelog
=========

17.0.1.0.0 (2026-04)
---------------------

**Funcionalidades:**

* Modelos base: ``sales.goal``, ``sales.goal.period``, ``sales.goal.zone``,
  ``sales.goal.line``.
* Wizard de generación masiva de metas (``sales.goal.generate.wizard``).
* Crons de recálculo y alertas con plantillas HTML responsive.
* Dashboard SQL (``sales.goal.dashboard``) con vistas pivot y gráfico.
* Integración con ``crm.lead`` (campos ``goal_ids``, ``goal_contribution``)
  y ``sale.order`` (campo ``goal_ids``, override de ``action_confirm``).
* Seguridad por roles con 4 grupos jerárquicos e ``ir.rule`` granulares.
* Datos demo y 14 tests unitarios (``@tagged post_install``).


Autoría y soporte
=================

:Autor: `D2i Solutions <https://www.d2isolutions.com>`_
:Correo: dev@d2isolutions.com
:Licencia: `LGPL-3 <https://www.gnu.org/licenses/lgpl-3.0.html>`_
