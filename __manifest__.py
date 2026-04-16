# -*- coding: utf-8 -*-
{
    'name': 'Gestión de Metas Comerciales',
    'version': '17.0.1.0.0',
    'summary': 'Define y monitorea metas de ventas por vendedor, equipo, zona y período.',
    'description': """
Gestión de Metas Comerciales
=============================
Módulo para definir, asignar y monitorear metas de ventas por:
- Vendedor
- Equipo de ventas
- Zona geográfica
- Período (mensual, trimestral, anual)

Incluye alertas automáticas y reportes de cumplimiento.
    """,
    'author': 'D2i Solutions',
    'website': 'https://www.d2isolutions.com',
    'license': 'LGPL-3',
    'category': 'Sales/Sales',
    'depends': [
        'sale',
        'crm',
        'sales_team',
        'mail',
    ],
    'data': [
        # 1. Grupos primero: el CSV y las reglas los referencian
        'security/sales_goal_security.xml',
        # 2. Derechos de acceso (referencia grupos ya definidos)
        'security/ir.model.access.csv',
        # 3. Reglas de registro (referencia grupos y modelos)
        'security/sales_goal_rules.xml',
        'security/sales_goal_dashboard_rules.xml',
        # 4. Datos: crons y mail templates (antes de vistas)
        'data/sales_goal_cron.xml',
        'data/sales_goal_mail_templates.xml',
        # 5. Vistas — orden: acciones antes de menús que las referencian
        'views/sales_goal_period_views.xml',
        'views/sales_goal_zone_views.xml',
        'views/sales_goal_views.xml',
        # 6. Wizards
        'views/sales_goal_generate_wizard_views.xml',
        # 7. Dashboard
        'views/sales_goal_dashboard_views.xml',
        # 8. Herencias de módulos externos (CRM y Ventas)
        'views/crm_lead_views_inherit.xml',
        'views/sale_order_views_inherit.xml',
        # 9. Menú — al final, referencia acciones ya definidas
        'views/sgm_menu.xml',
    ],
    'demo': [
        'demo/sales_goal_demo.xml',
    ],
    'assets': {},
    # icon.png autodescubierto por Odoo en static/description/icon.png
    # images: capturas de pantalla para la página del módulo en App Store
    'images': ['static/description/icon.png'],
    'installable': True,
    'application': True,
    'auto_install': False,
}
