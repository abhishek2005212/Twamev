from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import F
from django.shortcuts import render, redirect, get_object_or_404
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Order, Product, CustomerProfile, CustomerAddress
from .security import (
    get_client_ip,
    check_rate_limit,
    check_login_lockout,
    record_failed_login,
    clear_failed_login,
)


def get_safe_next_url(request, default="dashboard"):
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return default


def register_view(request):
    if request.user.is_authenticated:
        return redirect(get_safe_next_url(request))

    if request.method == "POST":
        ip = get_client_ip(request)
        allowed, _ = check_rate_limit("register", ip, max_requests=6, window_seconds=3600)
        if not allowed:
            messages.error(request, "Too many signup attempts. Please try again later.")
            return render(request, "register.html", {"next": request.POST.get("next", "")})

        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        phone = request.POST.get("phone", "").strip()
        password = request.POST.get("password", "")
        confirm_password = request.POST.get("confirm_password", "")

        if len(name) < 2 or not email or not password:
            messages.error(request, "Please fill all required fields.")
        else:
            try:
                validate_email(email)
            except ValidationError:
                messages.error(request, "Please enter a valid email address.")
                return render(request, "register.html", {"next": request.POST.get("next", "")})

            if phone and (not phone.isdigit() or len(phone) != 10 or phone[0] not in "6789"):
                messages.error(request, "Please enter a valid 10-digit mobile number.")
            elif User.objects.filter(email__iexact=email).exists() or User.objects.filter(username__iexact=email).exists():
                messages.error(request, "This email is already registered. Please sign in.")
            elif password != confirm_password:
                messages.error(request, "Passwords do not match.")
            else:
                try:
                    validate_password(password)
                    user = User.objects.create_user(
                        username=email[:150],
                        email=email,
                        password=password,
                        first_name=name[:150],
                    )
                    CustomerProfile.objects.get_or_create(
                        user=user,
                        defaults={
                            "display_name": name[:150],
                            "phone": phone,
                            "login_method": "email",
                        },
                    )
                    login(
                        request,
                        user,
                        backend="django.contrib.auth.backends.ModelBackend",
                    )
                    messages.success(request, f"Welcome to Tvamev, {name}!")
                    return redirect(get_safe_next_url(request))
                except ValidationError as error:
                    for msg in error.messages:
                        messages.error(request, msg)

    return render(
        request,
        "register.html",
        {"next": request.GET.get("next") or request.POST.get("next", "")},
    )


def login_view(request):
    if request.user.is_authenticated:
        return redirect(get_safe_next_url(request))

    if request.method == "POST":
        email_or_user = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        ip = get_client_ip(request)

        locked_ip, mins_ip = check_login_lockout("cust_ip", ip, max_attempts=8)
        locked_acc, mins_acc = check_login_lockout("cust_acc", email_or_user, max_attempts=5)

        if locked_ip or locked_acc:
            wait = max(mins_ip, mins_acc)
            messages.error(
                request,
                f"Too many failed login attempts. Please wait {wait} minute(s) and try again.",
            )
            return render(
                request,
                "login.html",
                {"next": request.POST.get("next", "")},
            )

        # Google aur Email dono users ko cleanly find karta hai
        matched_user = (
            User.objects.filter(email__iexact=email_or_user).first()
            or User.objects.filter(username__iexact=email_or_user).first()
        )

        user = None
        if matched_user:
            user = authenticate(
                request,
                username=matched_user.username,
                password=password,
            )

        if user and user.is_active:
            clear_failed_login("cust_ip", ip)
            clear_failed_login("cust_acc", email_or_user)
            login(request, user)
            return redirect(get_safe_next_url(request))

        record_failed_login("cust_ip", ip, max_attempts=8, lockout_seconds=900)
        _, rem = record_failed_login(
            "cust_acc", email_or_user, max_attempts=5, lockout_seconds=900
        )

        if rem == 0:
            messages.error(
                request,
                "Account temporarily locked for 15 minutes due to multiple failed attempts.",
            )
        else:
            messages.error(
                request,
                f"Invalid email or password. ({rem} attempt(s) left before temporary lock.)",
            )

    return render(
        request,
        "login.html",
        {"next": request.GET.get("next") or request.POST.get("next", "")},
    )


@login_required(login_url="login")
def dashboard_view(request):
    orders = (
        Order.objects.filter(user=request.user)
        .prefetch_related("items")
        .order_by("-created_at")
    )

    profile, _ = CustomerProfile.objects.get_or_create(
        user=request.user,
        defaults={
            "display_name": request.user.first_name or request.user.username,
        },
    )

    addresses = CustomerAddress.objects.filter(customer=profile).order_by(
        "-is_default", "-created_at"
    )

    total_orders = orders.count()
    active_orders = orders.filter(
        status__in=["Pending", "Confirmed", "Packed", "Shipped"]
    ).count()
    delivered_orders = orders.filter(status="Delivered").count()

    return render(
        request,
        "dashboard.html",
        {
            "orders": orders,
            "total_orders": total_orders,
            "active_orders": active_orders,
            "delivered_orders": delivered_orders,
            "profile": profile,
            "addresses": addresses,
        },
    )


@login_required(login_url="login")
@require_POST
def update_profile_view(request):
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    display_name = request.POST.get("display_name", "").strip()
    phone = request.POST.get("phone", "").strip()

    if len(display_name) < 2 or len(display_name) > 150:
        messages.error(request, "Please enter a valid name.")
        return redirect("dashboard")

    if phone and (not phone.isdigit() or len(phone) != 10 or phone[0] not in "6789"):
        messages.error(request, "Please enter a valid 10-digit Indian mobile number.")
        return redirect("dashboard")

    profile.display_name = display_name
    profile.phone = phone
    profile.save(update_fields=["display_name", "phone", "updated_at"])

    request.user.first_name = display_name
    request.user.save(update_fields=["first_name"])

    messages.success(request, "Profile updated successfully.")
    return redirect("dashboard")


@login_required(login_url="login")
@require_POST
def save_address_view(request):
    """Flipkart-style naya address add ya purana address edit karta hai."""
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)

    address_id = request.POST.get("address_id", "").strip()
    full_name = request.POST.get("full_name", "").strip()
    phone = request.POST.get("phone", "").strip()
    address_text = request.POST.get("address", "").strip()
    city = request.POST.get("city", "").strip()
    state = request.POST.get("state", "").strip()
    pincode = request.POST.get("pincode", "").strip()
    make_default = request.POST.get("is_default") in ("on", "true", "1")

    if len(full_name) < 2 or len(address_text) < 8 or not city or not state:
        messages.error(request, "Please fill complete address details.")
        return redirect("dashboard")

    if not phone.isdigit() or len(phone) != 10 or phone[0] not in "6789":
        messages.error(request, "Please enter a valid 10-digit mobile number.")
        return redirect("dashboard")

    if not pincode.isdigit() or len(pincode) != 6:
        messages.error(request, "Please enter a valid 6-digit PIN code.")
        return redirect("dashboard")

    with transaction.atomic():
        if address_id:
            addr = get_object_or_404(CustomerAddress, id=address_id, customer=profile)
            addr.full_name = full_name
            addr.phone = phone
            addr.address = address_text
            addr.city = city
            addr.state = state
            addr.pincode = pincode
            if make_default:
                CustomerAddress.objects.filter(customer=profile).update(is_default=False)
                addr.is_default = True
            addr.save()
            messages.success(request, "Saved address updated.")
        else:
            if CustomerAddress.objects.filter(customer=profile).count() >= 10:
                messages.error(request, "You can save up to 10 delivery addresses.")
                return redirect("dashboard")

            has_existing = CustomerAddress.objects.filter(customer=profile).exists()
            should_be_default = make_default or not has_existing
            if should_be_default:
                CustomerAddress.objects.filter(customer=profile).update(is_default=False)

            CustomerAddress.objects.create(
                customer=profile,
                full_name=full_name,
                phone=phone,
                address=address_text,
                city=city,
                state=state,
                pincode=pincode,
                is_default=should_be_default,
            )
            messages.success(request, "New delivery address saved for faster checkout.")

    return redirect("dashboard")


@login_required(login_url="login")
@require_POST
def set_default_address_view(request, address_id):
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    addr = get_object_or_404(CustomerAddress, id=address_id, customer=profile)

    with transaction.atomic():
        CustomerAddress.objects.filter(customer=profile).update(is_default=False)
        addr.is_default = True
        addr.save(update_fields=["is_default"])

    messages.success(request, "Default delivery address updated.")
    return redirect("dashboard")


@login_required(login_url="login")
@require_POST
def delete_address_view(request, address_id):
    profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    addr = get_object_or_404(CustomerAddress, id=address_id, customer=profile)
    was_default = addr.is_default
    addr.delete()

    if was_default:
        latest = CustomerAddress.objects.filter(customer=profile).order_by("-created_at").first()
        if latest:
            latest.is_default = True
            latest.save(update_fields=["is_default"])

    messages.success(request, "Address removed.")
    return redirect("dashboard")


@login_required(login_url="login")
@require_POST
def cancel_order_view(request, order_id):
    """Customer sirf apna Pending order cancel kar sakta hai; stock wapas restore hoga."""
    with transaction.atomic():
        order = get_object_or_404(
            Order.objects.select_for_update(),
            id=order_id,
            user=request.user,
        )

        if order.status != "Pending":
            messages.error(
                request,
                f"Order {order.order_number} cannot be cancelled because it is already {order.status}.",
            )
            return redirect("dashboard")

        order.status = "Cancelled"
        order.save(update_fields=["status", "updated_at"])

        for item in order.items.select_related("product").all():
            if item.product_id:
                Product.objects.filter(id=item.product_id).update(
                    stock=F("stock") + item.quantity
                )

    messages.success(request, f"Order {order.order_number} has been cancelled.")
    return redirect("dashboard")


def logout_view(request):
    if request.method == "POST":
        logout(request)
    return redirect("home")