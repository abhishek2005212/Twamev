
from .models import Order, CustomerProfile, CustomerAddress
from django.contrib.auth import logout, authenticate, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.shortcuts import render, redirect
from django.contrib import messages
from django.utils.http import url_has_allowed_host_and_scheme

from .models import Order


def get_safe_next_url(request, default="dashboard"):
    next_url = request.POST.get("next") or request.GET.get("next")

    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure()
    ):
        return next_url

    return default


def register_view(request):
    if request.user.is_authenticated:
        return redirect(get_safe_next_url(request))

    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")

        if not name or not email or not password:
            messages.error(request, "Please fill all fields.")

        elif User.objects.filter(email__iexact=email).exists():
            messages.error(request, "Email already registered.")

        elif password != confirm_password:
            messages.error(request, "Passwords do not match.")

        else:
            try:
                validate_password(password)

                user = User.objects.create_user(
                    username=email,
                    email=email,
                    password=password,
                    first_name=name
                )

                login(request, user)
                return redirect(get_safe_next_url(request))

            except ValidationError as error:
                for msg in error.messages:
                    messages.error(request, msg)

    return render(request, "register.html", {
        "next": request.GET.get("next", "")
    })


def login_view(request):
    if request.user.is_authenticated:
        return redirect(get_safe_next_url(request))

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")

        user = authenticate(
            request,
            username=email,
            password=password
        )

        if user:
            login(request, user)
            return redirect(get_safe_next_url(request))

        messages.error(request, "Invalid email or password.")

    return render(request, "login.html", {
        "next": request.GET.get("next") or request.POST.get("next", "")
    })




@login_required(login_url="login")
def dashboard_view(request):

    # Current customer ke orders
    orders = (
        Order.objects
        .filter(user=request.user)
        .prefetch_related("items")
        .order_by("-created_at")
    )

    # Customer profile
    profile, created = CustomerProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "display_name": request.user.first_name or request.user.username
        }
    )

    # Customer ke saved addresses
    addresses = CustomerAddress.objects.filter(
        customer=profile
    ).order_by("-is_default", "-created_at")

    # Order statistics
    total_orders = orders.count()

    active_orders = orders.filter(
        status__in=["Pending", "Confirmed", "Packed", "Shipped"]
    ).count()

    delivered_orders = orders.filter(
        status="Delivered"
    ).count()

    context = {
        "orders": orders,
        "total_orders": total_orders,
        "active_orders": active_orders,
        "delivered_orders": delivered_orders,
        "profile": profile,
        "addresses": addresses,
    }

    return render(request, "dashboard.html", context)



def logout_view(request):
    if request.method == "POST":
        logout(request)

    return redirect("home")
