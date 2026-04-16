# -*- coding: utf-8 -*-
# Orden de importación — respeta dependencias entre modelos:
#   1. Zone   → referenciado por sales.goal
#   2. Period → referenciado por sales.goal
#   3. Goal   → referenciado por sales.goal.line
#   4. Line   → depende de sales.goal
from . import sales_goal_zone
from . import sales_goal_period
from . import sales_goal
from . import sales_goal_line
from . import sales_goal_dashboard
from . import crm_lead_inherit
from . import sale_order_inherit
