from django.urls import path

from . import api, views

urlpatterns = [
    # public + customer
    path("", views.home, name="home"),
    path("menu/", views.menu_page, name="menu"),
    path("planner/", views.meal_planner, name="meal_planner"),
    path("register/", views.register, name="register"),
    path("go/", views.post_login, name="post_login"),
    path("orders/", views.my_orders, name="my_orders"),
    path("profile/", views.customer_profile, name="customer_profile"),
    path("profile/qr/", views.customer_qr, name="customer_qr"),
    path("feedback/", views.customer_feedback, name="customer_feedback"),
    path("orders/<int:pk>/exit-qr/", views.exit_pass_qr, name="exit_pass_qr"),
    path("orders/<int:pk>/edit/", views.order_edit, name="order_edit"),
    path("reservations/", views.my_reservations, name="my_reservations"),
    path("reservations/<int:pk>/edit/", views.reservation_edit, name="reservation_edit"),
    path("reservations/<int:pk>/cancel/", views.reservation_cancel, name="reservation_cancel"),
    # staff
    path("staff/orders/", views.staff_orders, name="staff_orders"),
    path("staff/pos/", views.staff_pos, name="staff_pos"),
    path("staff/reservations/", views.staff_reservations, name="staff_reservations"),
    path("staff/reservations/<int:pk>/status/", views.reservation_status, name="reservation_status"),
    path("staff/inventory/", views.staff_inventory, name="staff_inventory"),
    path("staff/exit-scanner/", views.staff_exit_scanner, name="staff_exit_scanner"),
    path("staff/exit-verify/", views.staff_exit_verify, name="staff_exit_verify"),
    path("staff/orders/<int:pk>/bill/", views.staff_bill, name="staff_bill"),
    # manager
    path("manage/menu/", views.manager_menu, name="manager_menu"),
    path("manage/menu/new/", views.menu_form, name="menu_new"),
    path("manage/menu/<int:pk>/edit/", views.menu_form, name="menu_edit"),
    path("manage/menu/<int:pk>/delete/", views.menu_delete, name="menu_delete"),
    path("manage/reports/", views.manager_reports, name="manager_reports"),
    # JSON API
    path("api/menu/", api.menu),
    path("api/orders/", api.order_create),
    path("api/orders/<int:pk>/modify/", api.order_modify),
    path("api/orders/<int:pk>/status/", api.order_status),
    path("api/orders/<int:pk>/cancel/", api.order_cancel),
    path("api/orders/<int:pk>/state/", api.order_state),
    path("api/reservations/slots/", api.reservation_slots),
    path("api/inventory/<int:pk>/", api.inventory_update),
    path("api/ai/chat/", api.ai_chat),
    path("api/ai/recommend/", api.ai_recommend),
    path("api/ai/describe/", api.ai_describe),
    path("api/ai/insights/", api.ai_insights),
    path("api/ai/forecast/", api.ai_forecast),
]
