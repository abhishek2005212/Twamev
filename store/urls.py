
from django.urls import path
from . import views
from . import auth_views

urlpatterns = [
    # Homepage
    path("", views.home, name="home"),

    # Existing order routes
    path(
        "api/orders/",
        views.create_order,
        name="create_order"
    ),

    path(
        "order-confirmation/",
        views.order_confirmation,
        name="order_confirmation"
    ),

    # Existing contact routes
    path(
        "api/contact/",
        views.submit_contact,
        name="submit_contact"
    ),

    path(
        "contact/",
        views.contact,
        name="contact"
    ),

    # Customer authentication
    path(
        "register/",
        auth_views.register_view,
        name="register"
    ),

    path(
        "login/",
        auth_views.login_view,
        name="login"
    ),

    path(
        "dashboard/",
        auth_views.dashboard_view,
        name="dashboard"
    ),

    path(
        "logout/",
        auth_views.logout_view,
        name="logout"
    ),
]
