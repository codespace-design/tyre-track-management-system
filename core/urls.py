from django.urls import path
from . import views

app_name = 'core'

urlpatterns = [
    path('', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('signup/', views.staff_signup, name='staff_signup'),
    path('staff/pending/', views.staff_pending_list, name='staff_pending'),
    path('staff/', views.staff_list, name='staff_list'),
    path('billing/create/', views.billing_create, name='billing_create'),
    path('billing/list/', views.billing_list, name='billing_list'),
    path('inventory/', views.inventory_list, name='inventory_list'),
    path('suppliers/', views.supplier_list, name='supplier_list'),
    # Customers + vehicle add
    path('customers/', views.customer_list, name='customer_list'),
    path('customers/<int:customer_id>/vehicle/add/', views.vehicle_create, name='vehicle_create'),
    path('tyres/', views.tyre_size_list, name='tyre_size_list'),

    # AJAX endpoint: return unit_cost for an inventory item (used in billing_create JS)
    path('api/inventory/<int:pk>/unit_cost/', views.inventory_unit_cost, name='inventory_unit_cost'),
    path('api/inventory/<int:pk>/detail/', views.inventory_detail_api, name='inventory_detail_api'),

    path('api/tyresize/<int:pk>/price/', views.tyresize_price_api, name='tyresize_price_api'),
    # Inline create APIs for billing page
    path('api/customer/create/', views.customer_create_api, name='customer_create_api'),
    path('api/vehicle/create/', views.vehicle_create_api, name='vehicle_create_api'),
    path('bill/<int:pk>/print/pdf/', views.bill_print_pdf, name='bill_print_pdf'),
    path('bill/<int:pk>/', views.bill_detail, name='bill_detail'),

    # Admin reports
    path('reports/sales.pdf', views.sales_report_pdf, name='sales_report_pdf'),


]
