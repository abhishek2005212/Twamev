import csv
import os
from decimal import Decimal, InvalidOperation
from functools import wraps

from PIL import Image, UnidentifiedImageError

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Sum, Count, Q, F
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import (
    StoreSettings,
    Product,
    Coupon,
    Order,
    CustomerProfile,
    ContactMessage,
    StaffProfile,
    AdminActivityLog,
)
from .security import (
    get_client_ip,
    check_login_lockout,
    record_failed_login,
    clear_failed_login,
    log_admin_action,
)


# ==================================================
# PERMISSION & SECURITY HELPERS
# ==================================================

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_SIZE_BYTES = 4 * 1024 * 1024  # 4 MB


def _validate_uploaded_image(uploaded_file):
    """Uploaded photo ko safely validate karta hai (extension, size, Pillow check)."""
    ext = os.path.splitext(uploaded_file.name or "")[1].lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        return False, "Only JPG, JPEG, PNG, or WEBP images are allowed."

    if uploaded_file.size > MAX_IMAGE_SIZE_BYTES:
        return False, "Image size must be 4 MB or smaller."

    try:
        uploaded_file.seek(0)
        img = Image.open(uploaded_file)
        img.verify()
        uploaded_file.seek(0)
    except (UnidentifiedImageError, Exception):
        return False, "Uploaded file is not a valid image."

    return True, ""


def _get_staff_permissions(user):
    """Superuser ko full rights aur Staff ko sirf assigned rights deta hai."""
    if not user or not user.is_authenticated:
        return None

    if user.is_superuser:
        return {
            "is_superadmin": True,
            "role_label": "Super Admin",
            "can_manage_products": True,
            "can_manage_orders": True,
            "can_manage_customers": True,
            "can_manage_coupons": True,
            "can_manage_messages": True,
            "can_manage_settings": True,
            "can_view_analytics": True,
            "can_manage_staff": True,
        }

    if not user.is_staff:
        return None

    try:
        sp = user.staff_profile
    except StaffProfile.DoesNotExist:
        return None

    if not sp.is_active_staff:
        return None

    return {
        "is_superadmin": False,
        "role_label": sp.get_role_display(),
        "can_manage_products": sp.can_manage_products,
        "can_manage_orders": sp.can_manage_orders,
        "can_manage_customers": sp.can_manage_customers,
        "can_manage_coupons": sp.can_manage_coupons,
        "can_manage_messages": sp.can_manage_messages,
        "can_manage_settings": sp.can_manage_settings,
        "can_view_analytics": sp.can_view_analytics,
        "can_manage_staff": False,
    }


def desk_required(permission=None, superadmin_only=False):
    """Har Admin/Staff view par strict authentication aur permission check lagata hai."""
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect(f"/tvamev-desk/login/?next={request.path}")

            perms = _get_staff_permissions(request.user)
            if not perms:
                messages.error(request, "Access denied. Authorized Tvamev staff only.")
                return redirect("desk_login")

            if superadmin_only and not perms["is_superadmin"]:
                messages.error(request, "Only Super Admin can access this section.")
                return redirect("desk_dashboard")

            if permission and not perms.get(permission, False):
                messages.error(request, "You do not have permission for this section.")
                return redirect("desk_dashboard")

            request.desk_perms = perms
            return view_func(request, *args, **kwargs)
        return _wrapped
    return decorator


def _safe_csv_cell(value):
    """CSV formula injection (=, +, -, @) se bachata hai."""
    text = str(value or "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def _desk_ctx(request, active_tab, extra=None):
    ctx = {
        "active_tab": active_tab,
        "perms": getattr(request, "desk_perms", _get_staff_permissions(request.user) or {}),
    }
    if extra:
        ctx.update(extra)
    return ctx


# ==================================================
# 1. ADMIN & STAFF LOGIN / LOGOUT
# ==================================================

def desk_login_view(request):
    if request.user.is_authenticated and _get_staff_permissions(request.user):
        return redirect("desk_dashboard")

    if request.method == "POST":
        staff_id = request.POST.get("staff_id", "").strip()
        password = request.POST.get("password", "")
        ip = get_client_ip(request)

        locked_ip, mins_ip = check_login_lockout("desk_ip", ip, max_attempts=6)
        locked_id, mins_id = check_login_lockout(
            "desk_id", staff_id.lower(), max_attempts=5
        )

        if locked_ip or locked_id:
            wait = max(mins_ip, mins_id)
            messages.error(
                request,
                f"Portal temporarily locked due to failed attempts. Try again in {wait} minute(s).",
            )
            return render(
                request,
                "desk/login.html",
                {"next": request.POST.get("next", "")},
            )

        matched_user = (
            User.objects.filter(username__iexact=staff_id).first()
            or User.objects.filter(email__iexact=staff_id).first()
        )

        user = None
        if matched_user:
            user = authenticate(
                request,
                username=matched_user.username,
                password=password,
            )

        if user and user.is_active and _get_staff_permissions(user):
            clear_failed_login("desk_ip", ip)
            clear_failed_login("desk_id", staff_id.lower())
            login(request, user)
            log_admin_action(request, "Staff Login", target=user.username)

            next_url = request.POST.get("next") or request.GET.get("next")
            if (
                next_url
                and next_url.startswith("/tvamev-desk/")
                and url_has_allowed_host_and_scheme(
                    next_url,
                    allowed_hosts={request.get_host()},
                    require_https=request.is_secure(),
                )
            ):
                return redirect(next_url)
            return redirect("desk_dashboard")

        record_failed_login("desk_ip", ip, max_attempts=6, lockout_seconds=900)
        _, rem = record_failed_login(
            "desk_id", staff_id.lower(), max_attempts=5, lockout_seconds=900
        )

        if rem == 0:
            messages.error(
                request,
                "Too many failed attempts. Portal login locked for 15 minutes.",
            )
        else:
            messages.error(
                request,
                f"Invalid Staff ID / Password or unauthorized account. ({rem} attempt(s) left)",
            )

    return render(
        request,
        "desk/login.html",
        {"next": request.GET.get("next") or request.POST.get("next", "")},
    )


@require_POST
def desk_logout_view(request):
    if request.user.is_authenticated:
        log_admin_action(request, "Staff Logout", target=request.user.username)
        logout(request)
    messages.success(request, "Signed out of Tvamev Desk securely.")
    return redirect("desk_login")


# ==================================================
# 2. DASHBOARD OVERVIEW
# ==================================================

@desk_required()
def desk_dashboard(request):
    settings_obj = StoreSettings.get_solo()
    today = timezone.localdate()

    all_orders = Order.objects.all()
    active_orders = all_orders.exclude(status="Cancelled")

    total_revenue = (
        active_orders.aggregate(total=Sum("total_amount"))["total"] or Decimal("0.00")
    )
    paid_revenue = (
        active_orders.filter(payment_status="Paid").aggregate(total=Sum("total_amount"))["total"]
        or Decimal("0.00")
    )
    today_orders_count = all_orders.filter(created_at__date=today).count()
    pending_orders_count = all_orders.filter(status="Pending").count()
    upi_pending_count = all_orders.filter(
        payment_method="UPI_QR",
        payment_status="Verification Pending",
    ).exclude(status="Cancelled").count()

    low_stock_products = Product.objects.filter(
        is_available=True,
        stock__lte=settings_obj.low_stock_threshold,
    ).order_by("stock")[:8]

    total_products = Product.objects.count()
    total_customers = CustomerProfile.objects.count()
    unresolved_messages = ContactMessage.objects.filter(is_resolved=False).count()

    recent_orders = all_orders.prefetch_related("items")[:8]

    return render(
        request,
        "desk/dashboard.html",
        _desk_ctx(
            request,
            "dashboard",
            {
                "total_revenue": total_revenue,
                "paid_revenue": paid_revenue,
                "total_orders": all_orders.count(),
                "today_orders_count": today_orders_count,
                "pending_orders_count": pending_orders_count,
                "upi_pending_count": upi_pending_count,
                "total_products": total_products,
                "total_customers": total_customers,
                "unresolved_messages": unresolved_messages,
                "low_stock_products": low_stock_products,
                "recent_orders": recent_orders,
                "low_stock_threshold": settings_obj.low_stock_threshold,
            },
        ),
    )


# ==================================================
# 3. PRODUCTS & INVENTORY MANAGEMENT
# ==================================================

@desk_required(permission="can_manage_products")
def desk_products(request):
    qs = Product.objects.all().order_by("-created_at")

    q = request.GET.get("q", "").strip()
    cat = request.GET.get("category", "").strip()
    stock_filter = request.GET.get("stock", "").strip()

    if q:
        qs = qs.filter(
            Q(name__icontains=q) | Q(sku__icontains=q) | Q(category__icontains=q)
        )
    if cat:
        qs = qs.filter(category__iexact=cat)
    if stock_filter == "low":
        threshold = StoreSettings.get_solo().low_stock_threshold
        qs = qs.filter(stock__lte=threshold, stock__gt=0)
    elif stock_filter == "out":
        qs = qs.filter(stock=0)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    categories = list(
        Product.objects.values_list("category", flat=True).distinct().order_by("category")
    )

    edit_id = request.GET.get("edit", "").strip()
    edit_product = None
    if edit_id.isdigit():
        edit_product = Product.objects.filter(id=int(edit_id)).first()

    return render(
        request,
        "desk/products.html",
        _desk_ctx(
            request,
            "products",
            {
                "page_obj": page_obj,
                "products": page_obj.object_list,
                "categories": categories,
                "search_q": q,
                "selected_category": cat,
                "stock_filter": stock_filter,
                "edit_product": edit_product,
            },
        ),
    )


@desk_required(permission="can_manage_products")
@require_POST
def desk_product_save(request):
    product_id = request.POST.get("product_id", "").strip()
    name = request.POST.get("name", "").strip()
    category = request.POST.get("category", "").strip() or "Pooja Samagri"
    sku = request.POST.get("sku", "").strip()
    short_desc = request.POST.get("short_desc", "").strip()
    description = request.POST.get("description", "").strip()
    image_url = request.POST.get("image_url", "").strip()
    extra_images_raw = request.POST.get("extra_images", "").strip()
    highlights_raw = request.POST.get("highlights", "").strip()
    meta_title = request.POST.get("meta_title", "").strip()
    meta_description = request.POST.get("meta_description", "").strip()

    if len(name) < 2:
        messages.error(request, "Product name is required.")
        return redirect("desk_products")

    try:
        price = Decimal(request.POST.get("price", "0").strip())
        original_price = Decimal(request.POST.get("original_price", "0").strip() or "0")
        stock = int(request.POST.get("stock", "0").strip() or "0")
        if price < 0 or original_price < 0 or stock < 0:
            raise ValueError("Negative value")
    except (InvalidOperation, ValueError):
        messages.error(request, "Please enter valid numeric price and stock values.")
        return redirect("desk_products")

    uploaded_image = request.FILES.get("image")
    if uploaded_image:
        ok, err = _validate_uploaded_image(uploaded_image)
        if not ok:
            messages.error(request, err)
            return redirect("desk_products")

    extra_images = [
        line.strip()
        for line in extra_images_raw.splitlines()
        if line.strip().startswith(("http://", "https://", "/"))
    ]
    highlights = [
        line.strip()
        for line in highlights_raw.splitlines()
        if line.strip()
    ]

    is_bestseller = request.POST.get("is_bestseller") == "on"
    is_new_arrival = request.POST.get("is_new_arrival") == "on"
    is_available = request.POST.get("is_available") == "on"

    if product_id.isdigit():
        product = get_object_or_404(Product, id=int(product_id))
        action = "Updated Product"
    else:
        product = Product()
        action = "Added Product"

    product.name = name
    product.category = category
    product.sku = sku
    product.price = price
    product.original_price = original_price
    product.stock = stock
    product.short_desc = short_desc
    product.description = description
    product.image_url = image_url
    product.images = extra_images
    product.highlights = highlights
    product.is_bestseller = is_bestseller
    product.is_new_arrival = is_new_arrival
    product.is_available = is_available
    product.meta_title = meta_title
    product.meta_description = meta_description

    if uploaded_image:
        product.image = uploaded_image

    product.save()
    log_admin_action(request, action, target=f"{product.name} (#{product.id})")
    messages.success(request, f"Product '{product.name}' saved successfully.")
    return redirect("desk_products")


@desk_required(permission="can_manage_products")
@require_POST
def desk_product_quick_stock(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    try:
        new_stock = int(request.POST.get("stock", product.stock))
        new_price = Decimal(request.POST.get("price", product.price))
        if new_stock < 0 or new_price < 0:
            raise ValueError
    except (InvalidOperation, ValueError):
        messages.error(request, "Invalid stock or price value.")
        return redirect("desk_products")

    product.stock = new_stock
    product.price = new_price
    product.is_available = request.POST.get("is_available") == "on"
    product.save(update_fields=["stock", "price", "is_available", "updated_at"])

    log_admin_action(
        request,
        "Quick Stock/Price Update",
        target=product.name,
        details=f"Price: ₹{new_price}, Stock: {new_stock}, Live: {product.is_available}",
    )
    messages.success(request, f"Updated {product.name}.")
    return redirect("desk_products")


@desk_required(permission="can_manage_products")
@require_POST
def desk_product_delete(request, product_id):
    product = get_object_or_404(Product, id=product_id)
    name = product.name
    product.delete()
    log_admin_action(request, "Deleted Product", target=name)
    messages.success(request, f"Product '{name}' deleted.")
    return redirect("desk_products")


# ==================================================
# 4. ORDERS, UPI UTR VERIFICATION & CSV EXPORT
# ==================================================

@desk_required(permission="can_manage_orders")
def desk_orders(request):
    qs = Order.objects.all().prefetch_related("items").order_by("-created_at")

    q = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()
    payment_status_filter = request.GET.get("payment_status", "").strip()
    payment_method_filter = request.GET.get("payment_method", "").strip()

    if q:
        qs = qs.filter(
            Q(order_number__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(phone__icontains=q)
            | Q(upi_transaction_id__icontains=q)
            | Q(tracking_id__icontains=q)
        )
    if status_filter:
        qs = qs.filter(status=status_filter)
    if payment_status_filter:
        qs = qs.filter(payment_status=payment_status_filter)
    if payment_method_filter:
        qs = qs.filter(payment_method=payment_method_filter)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "desk/orders.html",
        _desk_ctx(
            request,
            "orders",
            {
                "page_obj": page_obj,
                "orders": page_obj.object_list,
                "search_q": q,
                "status_filter": status_filter,
                "payment_status_filter": payment_status_filter,
                "payment_method_filter": payment_method_filter,
                "status_choices": Order.STATUS_CHOICES,
                "payment_status_choices": Order.PAYMENT_STATUS_CHOICES,
                "payment_method_choices": Order.PAYMENT_METHOD_CHOICES,
            },
        ),
    )


@desk_required(permission="can_manage_orders")
def desk_order_detail(request, order_id):
    order = get_object_or_404(
        Order.objects.prefetch_related("items__product"),
        id=order_id,
    )
    return render(
        request,
        "desk/order_detail.html",
        _desk_ctx(
            request,
            "orders",
            {
                "order": order,
                "status_choices": Order.STATUS_CHOICES,
                "payment_status_choices": Order.PAYMENT_STATUS_CHOICES,
            },
        ),
    )


@desk_required(permission="can_manage_orders")
@require_POST
def desk_order_update(request, order_id):
    valid_statuses = {c[0] for c in Order.STATUS_CHOICES}
    valid_pay_statuses = {c[0] for c in Order.PAYMENT_STATUS_CHOICES}

    new_status = request.POST.get("status", "").strip()
    new_pay_status = request.POST.get("payment_status", "").strip()
    courier_name = request.POST.get("courier_name", "").strip()[:100]
    tracking_id = request.POST.get("tracking_id", "").strip()[:100]
    admin_note = request.POST.get("admin_note", "").strip()[:1000]

    if new_status not in valid_statuses or new_pay_status not in valid_pay_statuses:
        messages.error(request, "Invalid order or payment status.")
        return redirect("desk_order_detail", order_id=order_id)

    with transaction.atomic():
        order = get_object_or_404(Order.objects.select_for_update(), id=order_id)
        old_status = order.status

        # Cancel hone par stock wapas restore karo
        if old_status != "Cancelled" and new_status == "Cancelled":
            for item in order.items.select_related("product").all():
                if item.product_id:
                    Product.objects.filter(id=item.product_id).update(
                        stock=F("stock") + item.quantity
                    )

        # Cancelled se wapas active karne par stock check + deduct karo
        elif old_status == "Cancelled" and new_status != "Cancelled":
            for item in order.items.select_related("product").all():
                if item.product_id:
                    prod = Product.objects.select_for_update().get(id=item.product_id)
                    if prod.stock < item.quantity:
                        messages.error(
                            request,
                            f"Cannot reactivate order: insufficient stock for {prod.name}.",
                        )
                        return redirect("desk_order_detail", order_id=order_id)
                    prod.stock -= item.quantity
                    prod.save(update_fields=["stock"])

        order.status = new_status
        order.payment_status = new_pay_status
        order.courier_name = courier_name
        order.tracking_id = tracking_id
        order.admin_note = admin_note
        order.save()

    log_admin_action(
        request,
        "Updated Order",
        target=order.order_number,
        details=f"Status: {old_status} -> {new_status}, Payment: {new_pay_status}",
    )
    messages.success(request, f"Order {order.order_number} updated.")
    return redirect("desk_order_detail", order_id=order.id)


@desk_required(permission="can_manage_orders")
@require_POST
def desk_order_approve_upi(request, order_id):
    """1-click UPI UTR verify -> Paid + Confirmed."""
    order = get_object_or_404(Order, id=order_id)
    order.payment_status = "Paid"
    if order.status == "Pending":
        order.status = "Confirmed"
    order.save(update_fields=["payment_status", "status", "updated_at"])

    log_admin_action(
        request,
        "Approved UPI Payment",
        target=order.order_number,
        details=f"UTR: {order.upi_transaction_id}",
    )
    messages.success(
        request,
        f"UPI payment verified for {order.order_number} (UTR: {order.upi_transaction_id}).",
    )
    next_to = request.POST.get("next", "detail")
    if next_to == "list":
        return redirect("desk_orders")
    return redirect("desk_order_detail", order_id=order.id)


@desk_required(permission="can_manage_orders")
def desk_orders_export_csv(request):
    """Filtered orders ko CSV file mein safely download karta hai."""
    qs = Order.objects.all().order_by("-created_at")
    status_filter = request.GET.get("status", "").strip()
    if status_filter:
        qs = qs.filter(status=status_filter)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = (
        f'attachment; filename="tvamev-orders-{timezone.localdate()}.csv"'
    )

    writer = csv.writer(response)
    writer.writerow([
        "Order Number",
        "Date (IST)",
        "Customer Name",
        "Phone",
        "City",
        "State",
        "Pincode",
        "Total (INR)",
        "Payment Method",
        "Payment Status",
        "UPI UTR",
        "Order Status",
        "Courier",
        "Tracking ID",
    ])

    for o in qs:
        dt_str = timezone.localtime(o.created_at).strftime("%d-%m-%Y %I:%M %p")
        writer.writerow([
            _safe_csv_cell(o.order_number),
            dt_str,
            _safe_csv_cell(o.customer_name),
            _safe_csv_cell(o.phone),
            _safe_csv_cell(o.city),
            _safe_csv_cell(o.state),
            _safe_csv_cell(o.pincode),
            str(o.total_amount),
            _safe_csv_cell(o.payment_method),
            _safe_csv_cell(o.payment_status),
            _safe_csv_cell(o.upi_transaction_id),
            _safe_csv_cell(o.status),
            _safe_csv_cell(o.courier_name),
            _safe_csv_cell(o.tracking_id),
        ])

    log_admin_action(request, "Exported Orders CSV", target=f"{qs.count()} orders")
    return response


# ==================================================
# 5. CUSTOMERS MANAGEMENT
# ==================================================

@desk_required(permission="can_manage_customers")
def desk_customers(request):
    qs = (
        CustomerProfile.objects.select_related("user")
        .annotate(
            orders_count=Count("user__twamev_orders"),
            total_spent=Sum(
                "user__twamev_orders__total_amount",
                filter=~Q(user__twamev_orders__status="Cancelled"),
            ),
        )
        .order_by("-created_at")
    )

    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(
            Q(display_name__icontains=q)
            | Q(phone__icontains=q)
            | Q(user__email__icontains=q)
            | Q(user__username__icontains=q)
        )

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "desk/customers.html",
        _desk_ctx(
            request,
            "customers",
            {
                "page_obj": page_obj,
                "customers": page_obj.object_list,
                "search_q": q,
            },
        ),
    )


@desk_required(permission="can_manage_customers")
def desk_customer_detail(request, profile_id):
    profile = get_object_or_404(
        CustomerProfile.objects.select_related("user").prefetch_related("addresses"),
        id=profile_id,
    )
    orders = (
        Order.objects.filter(user=profile.user)
        .prefetch_related("items")
        .order_by("-created_at")
    )
    return render(
        request,
        "desk/customer_detail.html",
        _desk_ctx(
            request,
            "customers",
            {
                "customer_profile": profile,
                "orders": orders,
            },
        ),
    )


# ==================================================
# 6. COUPONS MANAGEMENT
# ==================================================

@desk_required(permission="can_manage_coupons")
def desk_coupons(request):
    coupons = Coupon.objects.all().order_by("-created_at")
    return render(
        request,
        "desk/coupons.html",
        _desk_ctx(request, "coupons", {"coupons": coupons}),
    )


@desk_required(permission="can_manage_coupons")
@require_POST
def desk_coupon_save(request):
    code = request.POST.get("code", "").strip().upper()
    description = request.POST.get("description", "").strip()
    discount_type = request.POST.get("discount_type", "PERCENT").strip()
    expires_raw = request.POST.get("expires_at", "").strip()

    if len(code) < 3 or len(code) > 30:
        messages.error(request, "Coupon code must be 3 to 30 characters.")
        return redirect("desk_coupons")

    if discount_type not in ("PERCENT", "FLAT"):
        messages.error(request, "Invalid discount type.")
        return redirect("desk_coupons")

    try:
        discount_value = Decimal(request.POST.get("discount_value", "0").strip())
        min_order_amount = Decimal(request.POST.get("min_order_amount", "0").strip() or "0")
        max_disc_raw = request.POST.get("max_discount", "").strip()
        max_discount = Decimal(max_disc_raw) if max_disc_raw else None
        usage_limit = int(request.POST.get("usage_limit", "0").strip() or "0")
        if discount_value <= 0 or min_order_amount < 0 or usage_limit < 0:
            raise ValueError
        if discount_type == "PERCENT" and discount_value > 90:
            messages.error(request, "Percentage discount cannot exceed 90%.")
            return redirect("desk_coupons")
    except (InvalidOperation, ValueError):
        messages.error(request, "Please enter valid discount numbers.")
        return redirect("desk_coupons")

    expires_at = None
    if expires_raw:
        parsed = parse_datetime(expires_raw)
        if parsed and timezone.is_naive(parsed):
            parsed = timezone.make_aware(parsed)
        expires_at = parsed

    coupon, created = Coupon.objects.update_or_create(
        code=code,
        defaults={
            "description": description,
            "discount_type": discount_type,
            "discount_value": discount_value,
            "min_order_amount": min_order_amount,
            "max_discount": max_discount,
            "usage_limit": usage_limit,
            "is_active": request.POST.get("is_active") == "on",
            "expires_at": expires_at,
        },
    )
    log_admin_action(
        request,
        "Created Coupon" if created else "Updated Coupon",
        target=coupon.code,
    )
    messages.success(request, f"Coupon '{coupon.code}' saved.")
    return redirect("desk_coupons")


@desk_required(permission="can_manage_coupons")
@require_POST
def desk_coupon_toggle(request, coupon_id):
    coupon = get_object_or_404(Coupon, id=coupon_id)
    coupon.is_active = not coupon.is_active
    coupon.save(update_fields=["is_active"])
    log_admin_action(
        request,
        "Toggled Coupon",
        target=coupon.code,
        details=f"Active: {coupon.is_active}",
    )
    messages.success(
        request,
        f"Coupon '{coupon.code}' is now {'Active' if coupon.is_active else 'Paused'}.",
    )
    return redirect("desk_coupons")


@desk_required(permission="can_manage_coupons")
@require_POST
def desk_coupon_delete(request, coupon_id):
    coupon = get_object_or_404(Coupon, id=coupon_id)
    code = coupon.code
    coupon.delete()
    log_admin_action(request, "Deleted Coupon", target=code)
    messages.success(request, f"Coupon '{code}' deleted.")
    return redirect("desk_coupons")


# ==================================================
# 7. CONTACT ENQUIRIES / SUPPORT MESSAGES
# ==================================================

@desk_required(permission="can_manage_messages")
def desk_messages(request):
    qs = ContactMessage.objects.all().order_by("is_resolved", "-created_at")
    state = request.GET.get("state", "").strip()
    if state == "open":
        qs = qs.filter(is_resolved=False)
    elif state == "resolved":
        qs = qs.filter(is_resolved=True)

    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "desk/messages.html",
        _desk_ctx(
            request,
            "messages",
            {
                "page_obj": page_obj,
                "enquiries": page_obj.object_list,
                "state_filter": state,
            },
        ),
    )


@desk_required(permission="can_manage_messages")
@require_POST
def desk_message_update(request, message_id):
    enquiry = get_object_or_404(ContactMessage, id=message_id)
    enquiry.is_resolved = request.POST.get("is_resolved") == "on"
    enquiry.admin_reply_note = request.POST.get("admin_reply_note", "").strip()[:1000]
    enquiry.save(update_fields=["is_resolved", "admin_reply_note", "updated_at"])

    log_admin_action(
        request,
        "Updated Enquiry",
        target=f"#{enquiry.id} - {enquiry.name}",
        details=f"Resolved: {enquiry.is_resolved}",
    )
    messages.success(request, "Enquiry updated.")
    return redirect("desk_messages")


@desk_required(permission="can_manage_messages")
@require_POST
def desk_message_delete(request, message_id):
    enquiry = get_object_or_404(ContactMessage, id=message_id)
    target = f"#{enquiry.id} - {enquiry.name}"
    enquiry.delete()
    log_admin_action(request, "Deleted Enquiry", target=target)
    messages.success(request, "Enquiry deleted.")
    return redirect("desk_messages")


# ==================================================
# 8. STORE SETTINGS & UPI QR UPLOAD
# ==================================================

@desk_required(permission="can_manage_settings")
def desk_settings(request):
    settings_obj = StoreSettings.get_solo()

    if request.method == "POST":
        settings_obj.store_name = request.POST.get("store_name", "Tvamev").strip() or "Tvamev"
        settings_obj.tagline = request.POST.get("tagline", "").strip()
        settings_obj.announcement_text = request.POST.get("announcement_text", "").strip()
        settings_obj.is_announcement_active = (
            request.POST.get("is_announcement_active") == "on"
        )

        settings_obj.support_phone = request.POST.get("support_phone", "").strip()
        settings_obj.whatsapp_number = request.POST.get("whatsapp_number", "").strip()
        settings_obj.support_email = request.POST.get("support_email", "").strip()
        settings_obj.store_address = request.POST.get("store_address", "").strip()

        settings_obj.cod_enabled = request.POST.get("cod_enabled") == "on"
        settings_obj.upi_enabled = request.POST.get("upi_enabled") == "on"
        settings_obj.upi_id = request.POST.get("upi_id", "").strip()
        settings_obj.upi_payee_name = request.POST.get("upi_payee_name", "Tvamev").strip()
        settings_obj.upi_qr_url = request.POST.get("upi_qr_url", "").strip()
        settings_obj.upi_instructions = request.POST.get("upi_instructions", "").strip()

        if request.POST.get("clear_upi_qr") == "on":
            settings_obj.upi_qr_image = None

        qr_file = request.FILES.get("upi_qr_image")
        if qr_file:
            ok, err = _validate_uploaded_image(qr_file)
            if not ok:
                messages.error(request, err)
                return redirect("desk_settings")
            settings_obj.upi_qr_image = qr_file

        try:
            settings_obj.free_shipping_threshold = Decimal(
                request.POST.get("free_shipping_threshold", "999").strip()
            )
            settings_obj.delivery_charge = Decimal(
                request.POST.get("delivery_charge", "79").strip()
            )
            settings_obj.low_stock_threshold = int(
                request.POST.get("low_stock_threshold", "5").strip()
            )
            if (
                settings_obj.free_shipping_threshold < 0
                or settings_obj.delivery_charge < 0
                or settings_obj.low_stock_threshold < 0
            ):
                raise ValueError
        except (InvalidOperation, ValueError):
            messages.error(request, "Please enter valid shipping and stock numbers.")
            return redirect("desk_settings")

        settings_obj.save()
        log_admin_action(
            request,
            "Updated Store Settings",
            target="StoreSettings",
            details=f"COD: {settings_obj.cod_enabled}, UPI: {settings_obj.upi_enabled}",
        )
        messages.success(request, "Store settings and payment configuration saved.")
        return redirect("desk_settings")

    return render(
        request,
        "desk/settings.html",
        _desk_ctx(request, "settings", {"settings_obj": settings_obj}),
    )


# ==================================================
# 9. STAFF ACCOUNTS & ROLE MANAGEMENT (SUPER ADMIN ONLY)
# ==================================================

@desk_required(superadmin_only=True)
def desk_staff_list(request):
    staff_members = (
        StaffProfile.objects.select_related("user", "created_by")
        .order_by("-created_at")
    )
    return render(
        request,
        "desk/staff.html",
        _desk_ctx(
            request,
            "staff",
            {
                "staff_members": staff_members,
                "role_choices": StaffProfile.ROLE_CHOICES,
            },
        ),
    )


@desk_required(superadmin_only=True)
@require_POST
def desk_staff_create(request):
    username = request.POST.get("username", "").strip().lower()
    full_name = request.POST.get("full_name", "").strip()
    email = request.POST.get("email", "").strip().lower()
    phone = request.POST.get("phone", "").strip()
    password = request.POST.get("password", "")
    role = request.POST.get("role", "ORDER_STAFF").strip()

    valid_roles = {r[0] for r in StaffProfile.ROLE_CHOICES}
    if role not in valid_roles:
        role = "ORDER_STAFF"

    if len(username) < 3 or " " in username:
        messages.error(request, "Staff ID must be at least 3 characters with no spaces.")
        return redirect("desk_staff_list")

    if User.objects.filter(username__iexact=username).exists():
        messages.error(request, "This Staff ID already exists.")
        return redirect("desk_staff_list")

    if email and User.objects.filter(email__iexact=email).exists():
        messages.error(request, "This email is already in use.")
        return redirect("desk_staff_list")

    try:
        validate_password(password)
    except ValidationError as err:
        for msg in err.messages:
            messages.error(request, msg)
        return redirect("desk_staff_list")

    with transaction.atomic():
        staff_user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=full_name[:150],
            is_staff=True,
            is_superuser=False,
        )
        StaffProfile.objects.create(
            user=staff_user,
            role=role,
            phone=phone,
            can_manage_products=request.POST.get("can_manage_products") == "on",
            can_manage_orders=request.POST.get("can_manage_orders") == "on",
            can_manage_customers=request.POST.get("can_manage_customers") == "on",
            can_manage_coupons=request.POST.get("can_manage_coupons") == "on",
            can_manage_messages=request.POST.get("can_manage_messages") == "on",
            can_manage_settings=request.POST.get("can_manage_settings") == "on",
            can_view_analytics=request.POST.get("can_view_analytics") == "on",
            is_active_staff=True,
            created_by=request.user,
        )

    log_admin_action(
        request,
        "Created Staff Account",
        target=username,
        details=f"Role: {role}",
    )
    messages.success(
        request,
        f"Staff account '{username}' created. Share the Staff ID and password privately.",
    )
    return redirect("desk_staff_list")


@desk_required(superadmin_only=True)
@require_POST
def desk_staff_update(request, staff_id):
    sp = get_object_or_404(StaffProfile.objects.select_related("user"), id=staff_id)
    if sp.user.is_superuser:
        messages.error(request, "Super Admin account cannot be modified here.")
        return redirect("desk_staff_list")

    valid_roles = {r[0] for r in StaffProfile.ROLE_CHOICES}
    role = request.POST.get("role", sp.role).strip()
    if role in valid_roles:
        sp.role = role

    sp.can_manage_products = request.POST.get("can_manage_products") == "on"
    sp.can_manage_orders = request.POST.get("can_manage_orders") == "on"
    sp.can_manage_customers = request.POST.get("can_manage_customers") == "on"
    sp.can_manage_coupons = request.POST.get("can_manage_coupons") == "on"
    sp.can_manage_messages = request.POST.get("can_manage_messages") == "on"
    sp.can_manage_settings = request.POST.get("can_manage_settings") == "on"
    sp.can_view_analytics = request.POST.get("can_view_analytics") == "on"
    sp.is_active_staff = request.POST.get("is_active_staff") == "on"
    sp.save()

    sp.user.is_active = sp.is_active_staff
    sp.user.save(update_fields=["is_active"])

    log_admin_action(
        request,
        "Updated Staff Permissions",
        target=sp.user.username,
        details=f"Active: {sp.is_active_staff}, Role: {sp.role}",
    )
    messages.success(request, f"Updated permissions for '{sp.user.username}'.")
    return redirect("desk_staff_list")


@desk_required(superadmin_only=True)
@require_POST
def desk_staff_reset_password(request, staff_id):
    sp = get_object_or_404(StaffProfile.objects.select_related("user"), id=staff_id)
    if sp.user.is_superuser:
        messages.error(request, "Cannot reset Super Admin password from staff panel.")
        return redirect("desk_staff_list")

    new_password = request.POST.get("new_password", "")
    try:
        validate_password(new_password, user=sp.user)
    except ValidationError as err:
        for msg in err.messages:
            messages.error(request, msg)
        return redirect("desk_staff_list")

    sp.user.set_password(new_password)
    sp.user.save()

    log_admin_action(request, "Reset Staff Password", target=sp.user.username)
    messages.success(request, f"Password updated for '{sp.user.username}'.")
    return redirect("desk_staff_list")


@desk_required(superadmin_only=True)
@require_POST
def desk_staff_delete(request, staff_id):
    sp = get_object_or_404(StaffProfile.objects.select_related("user"), id=staff_id)
    if sp.user.is_superuser or sp.user == request.user:
        messages.error(request, "Cannot delete Super Admin account.")
        return redirect("desk_staff_list")

    username = sp.user.username
    sp.user.delete()
    log_admin_action(request, "Deleted Staff Account", target=username)
    messages.success(request, f"Staff account '{username}' deleted permanently.")
    return redirect("desk_staff_list")


# ==================================================
# 10. SECURITY & ACTIVITY AUDIT LOGS (SUPER ADMIN ONLY)
# ==================================================

@desk_required(superadmin_only=True)
def desk_activity_logs(request):
    logs_qs = AdminActivityLog.objects.select_related("actor").order_by("-created_at")
    paginator = Paginator(logs_qs, 40)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "desk/logs.html",
        _desk_ctx(
            request,
            "logs",
            {
                "page_obj": page_obj,
                "logs": page_obj.object_list,
            },
        ),
    )