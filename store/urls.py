from django.urls import path
from . import views
from . import auth_views
from . import desk_views

urlpatterns = [
    # ==================================================
    # STOREFRONT & SEO ROUTES
    # ==================================================
    path("", views.home, name="home"),
    path("shop/", views.shop, name="shop"),
    path("product/<slug:slug>/", views.product_detail, name="product_detail"),
    path("contact/", views.contact, name="contact"),
    path("order-confirmation/", views.order_confirmation, name="order_confirmation"),

    # Google SEO
    path("robots.txt", views.robots_txt, name="robots_txt"),
    path("sitemap.xml", views.sitemap_xml, name="sitemap_xml"),

    # Storefront APIs
    path("api/orders/", views.create_order, name="create_order"),
    path("api/coupon/", views.validate_coupon_api, name="validate_coupon_api"),
    path("api/contact/", views.submit_contact, name="submit_contact"),

    # ==================================================
    # CUSTOMER AUTH & FLIPKART-STYLE DASHBOARD
    # ==================================================
    path("register/", auth_views.register_view, name="register"),
    path("login/", auth_views.login_view, name="login"),
    path("logout/", auth_views.logout_view, name="logout"),
    path("dashboard/", auth_views.dashboard_view, name="dashboard"),
    path("dashboard/profile/", auth_views.update_profile_view, name="update_profile"),
    path("dashboard/address/save/", auth_views.save_address_view, name="save_address"),
    path(
        "dashboard/address/<int:address_id>/default/",
        auth_views.set_default_address_view,
        name="set_default_address",
    ),
    path(
        "dashboard/address/<int:address_id>/delete/",
        auth_views.delete_address_view,
        name="delete_address",
    ),
    path(
        "dashboard/order/<int:order_id>/cancel/",
        auth_views.cancel_order_view,
        name="cancel_order",
    ),

    # ==================================================
    # CUSTOM TVAMEV ADMIN & STAFF PORTAL (/tvamev-desk/)
    # ==================================================
    path("tvamev-desk/login/", desk_views.desk_login_view, name="desk_login"),
    path("tvamev-desk/logout/", desk_views.desk_logout_view, name="desk_logout"),
    path("tvamev-desk/", desk_views.desk_dashboard, name="desk_dashboard"),

    # Products
    path("tvamev-desk/products/", desk_views.desk_products, name="desk_products"),
    path("tvamev-desk/products/save/", desk_views.desk_product_save, name="desk_product_save"),
    path(
        "tvamev-desk/products/<int:product_id>/quick/",
        desk_views.desk_product_quick_stock,
        name="desk_product_quick_stock",
    ),
    path(
        "tvamev-desk/products/<int:product_id>/delete/",
        desk_views.desk_product_delete,
        name="desk_product_delete",
    ),

    # Orders & UPI Verification
    path("tvamev-desk/orders/", desk_views.desk_orders, name="desk_orders"),
    path(
        "tvamev-desk/orders/export/",
        desk_views.desk_orders_export_csv,
        name="desk_orders_export_csv",
    ),
    path(
        "tvamev-desk/orders/<int:order_id>/",
        desk_views.desk_order_detail,
        name="desk_order_detail",
    ),
    path(
        "tvamev-desk/orders/<int:order_id>/update/",
        desk_views.desk_order_update,
        name="desk_order_update",
    ),
    path(
        "tvamev-desk/orders/<int:order_id>/approve-upi/",
        desk_views.desk_order_approve_upi,
        name="desk_order_approve_upi",
    ),

    # Customers
    path("tvamev-desk/customers/", desk_views.desk_customers, name="desk_customers"),
    path(
        "tvamev-desk/customers/<int:profile_id>/",
        desk_views.desk_customer_detail,
        name="desk_customer_detail",
    ),

    # Coupons
    path("tvamev-desk/coupons/", desk_views.desk_coupons, name="desk_coupons"),
    path("tvamev-desk/coupons/save/", desk_views.desk_coupon_save, name="desk_coupon_save"),
    path(
        "tvamev-desk/coupons/<int:coupon_id>/toggle/",
        desk_views.desk_coupon_toggle,
        name="desk_coupon_toggle",
    ),
    path(
        "tvamev-desk/coupons/<int:coupon_id>/delete/",
        desk_views.desk_coupon_delete,
        name="desk_coupon_delete",
    ),

    # Enquiries
    path("tvamev-desk/messages/", desk_views.desk_messages, name="desk_messages"),
    path(
        "tvamev-desk/messages/<int:message_id>/update/",
        desk_views.desk_message_update,
        name="desk_message_update",
    ),
    path(
        "tvamev-desk/messages/<int:message_id>/delete/",
        desk_views.desk_message_delete,
        name="desk_message_delete",
    ),

    # Store Settings & UPI QR
    path("tvamev-desk/settings/", desk_views.desk_settings, name="desk_settings"),

    # Staff Management & Logs (Super Admin Only)
    path("tvamev-desk/staff/", desk_views.desk_staff_list, name="desk_staff_list"),
    path("tvamev-desk/staff/create/", desk_views.desk_staff_create, name="desk_staff_create"),
    path(
        "tvamev-desk/staff/<int:staff_id>/update/",
        desk_views.desk_staff_update,
        name="desk_staff_update",
    ),
    path(
        "tvamev-desk/staff/<int:staff_id>/password/",
        desk_views.desk_staff_reset_password,
        name="desk_staff_reset_password",
    ),
    path(
        "tvamev-desk/staff/<int:staff_id>/delete/",
        desk_views.desk_staff_delete,
        name="desk_staff_delete",
    ),
    path("tvamev-desk/logs/", desk_views.desk_activity_logs, name="desk_activity_logs"),
]