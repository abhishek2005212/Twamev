import json
import re
import uuid
import logging

from decimal import Decimal
from json import JSONDecodeError
from xml.sax.saxutils import escape as xml_escape

from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse, HttpResponse
from django.db import transaction
from django.db.models import Q, F
from django.core.paginator import Paginator
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import ensure_csrf_cookie

from .models import (
    Product,
    Order,
    OrderItem,
    ContactMessage,
    StoreSettings,
    Coupon,
    CustomerProfile,
    CustomerAddress,
)
from .security import get_client_ip, check_rate_limit


def _serialize_product(product):
    return {
        "id": product.id,
        "slug": product.slug or "",
        "sku": product.sku,
        "name": product.name,
        "category": product.category,
        "price": float(product.price),
        "originalPrice": float(product.original_price),
        "discountPercent": product.discount_percent,
        "rating": float(product.rating),
        "reviewsCount": product.reviews_count,
        "stock": product.stock,
        "isBestseller": product.is_bestseller,
        "isNewArrival": product.is_new_arrival,
        "shortDesc": product.short_desc,
        "description": product.description,
        "highlights": product.highlights or [],
        "images": product.all_images,
        "primaryImage": product.primary_image,
    }


def _get_user_saved_addresses(user):
    if not user.is_authenticated:
        return []
    try:
        profile = user.customer_profile
    except CustomerProfile.DoesNotExist:
        return []

    addresses = CustomerAddress.objects.filter(customer=profile).order_by(
        "-is_default", "-created_at"
    )
    return [
        {
            "id": addr.id,
            "full_name": addr.full_name,
            "phone": addr.phone,
            "address": addr.address,
            "city": addr.city,
            "state": addr.state,
            "pincode": addr.pincode,
            "is_default": addr.is_default,
        }
        for addr in addresses
    ]


# ==================================================
# 1. HOME PAGE
# ==================================================

@ensure_csrf_cookie
def home(request):
    products = Product.objects.filter(is_available=True)
    products_data = [_serialize_product(p) for p in products]

    bestsellers = products.filter(is_bestseller=True)[:8]
    new_arrivals = products.filter(is_new_arrival=True)[:8]
    categories = list(
        products.values_list("category", flat=True).distinct().order_by("category")
    )

    saved_addresses = _get_user_saved_addresses(request.user)

    return render(
        request,
        "home.html",
        {
            "products": products,
            "products_data": products_data,
            "bestsellers": bestsellers,
            "new_arrivals": new_arrivals,
            "categories": categories,
            "saved_addresses": saved_addresses,
        },
    )


# ==================================================
# 2. SHOP / CATALOG PAGE (SEO & High Traffic Ready)
# ==================================================

@ensure_csrf_cookie
def shop(request):
    qs = Product.objects.filter(is_available=True)

    query = request.GET.get("q", "").strip()
    selected_category = request.GET.get("category", "").strip()
    sort_by = request.GET.get("sort", "featured").strip()

    if query:
        qs = qs.filter(
            Q(name__icontains=query)
            | Q(category__icontains=query)
            | Q(short_desc__icontains=query)
            | Q(description__icontains=query)
        )

    if selected_category:
        qs = qs.filter(category__iexact=selected_category)

    if sort_by == "price_asc":
        qs = qs.order_by("price", "-created_at")
    elif sort_by == "price_desc":
        qs = qs.order_by("-price", "-created_at")
    elif sort_by == "newest":
        qs = qs.order_by("-created_at")
    else:
        qs = qs.order_by("-is_bestseller", "-created_at")

    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(request.GET.get("page"))

    categories = list(
        Product.objects.filter(is_available=True)
        .values_list("category", flat=True)
        .distinct()
        .order_by("category")
    )
    products_data = [_serialize_product(p) for p in page_obj.object_list]
    saved_addresses = _get_user_saved_addresses(request.user)

    return render(
        request,
        "shop.html",
        {
            "page_obj": page_obj,
            "products": page_obj.object_list,
            "products_data": products_data,
            "categories": categories,
            "selected_category": selected_category,
            "search_query": query,
            "sort_by": sort_by,
            "saved_addresses": saved_addresses,
        },
    )


# ==================================================
# 3. DEDICATED PRODUCT DETAIL PAGE (Google + WhatsApp Share)
# ==================================================

@ensure_csrf_cookie
def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug, is_available=True)
    related_products = (
        Product.objects.filter(is_available=True, category=product.category)
        .exclude(pk=product.pk)[:4]
    )
    saved_addresses = _get_user_saved_addresses(request.user)

    return render(
        request,
        "product_detail.html",
        {
            "product": product,
            "product_data": _serialize_product(product),
            "related_products": related_products,
            "saved_addresses": saved_addresses,
        },
    )


# ==================================================
# 4. LIVE COUPON VALIDATION API (Admin Controlled)
# ==================================================

@require_POST
def validate_coupon_api(request):
    ip = get_client_ip(request)
    allowed, _ = check_rate_limit("coupon", ip, max_requests=25, window_seconds=300)
    if not allowed:
        return JsonResponse(
            {"valid": False, "error": "Too many coupon attempts. Please wait a few minutes."},
            status=429,
        )

    try:
        data = json.loads(request.body)
    except (JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"valid": False, "error": "Invalid request."}, status=400)

    code = str(data.get("code", "")).strip().upper()
    try:
        subtotal = Decimal(str(data.get("subtotal", "0")))
    except Exception:
        return JsonResponse({"valid": False, "error": "Invalid subtotal."}, status=400)

    if not code:
        return JsonResponse({"valid": False, "error": "Please enter a coupon code."}, status=400)

    coupon = Coupon.objects.filter(code=code).first()
    if not coupon:
        return JsonResponse({"valid": False, "error": "Invalid coupon code."}, status=404)

    ok, msg = coupon.is_valid_for(subtotal)
    if not ok:
        return JsonResponse({"valid": False, "error": msg}, status=400)

    discount = coupon.calculate_discount(subtotal)
    return JsonResponse(
        {
            "valid": True,
            "code": coupon.code,
            "discount": float(discount),
            "description": coupon.description or f"Saved ₹{int(discount)}",
        }
    )


# ==================================================
# 5. CREATE ORDER (COD + UPI QR/UTR + Auto-Save Address)
# ==================================================

@require_POST
def create_order(request):
    # 1. Login check
    if not request.user.is_authenticated:
        return JsonResponse(
            {
                "success": False,
                "error": "Please login before placing an order.",
                "login_required": True,
            },
            status=401,
        )

    # 2. Anti-spam rate limit (max 8 orders per 15 min per user/IP)
    ip = get_client_ip(request)
    allowed_ip, _ = check_rate_limit("order_ip", ip, max_requests=8, window_seconds=900)
    allowed_usr, _ = check_rate_limit(
        "order_usr", str(request.user.id), max_requests=6, window_seconds=900
    )
    if not allowed_ip or not allowed_usr:
        return JsonResponse(
            {"error": "Too many order attempts. Please wait a few minutes."},
            status=429,
        )

    # 3. Parse JSON payload
    try:
        data = json.loads(request.body)
    except (JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid order data."}, status=400)

    if not isinstance(data, dict):
        return JsonResponse({"error": "Invalid order data."}, status=400)

    customer = data.get("customer", {})
    items = data.get("items", [])
    pricing = data.get("pricing", {})

    if not isinstance(customer, dict) or not isinstance(pricing, dict):
        return JsonResponse({"error": "Invalid customer or pricing details."}, status=400)

    # 4. Validate customer details
    name = str(customer.get("full_name", "")).strip()
    phone = str(customer.get("phone", "")).strip()
    email = str(customer.get("email", "")).strip() or (request.user.email or "")
    address = str(customer.get("street_address", "")).strip()
    city = str(customer.get("city", "")).strip()
    state = str(customer.get("state", "")).strip()
    pincode = str(customer.get("pincode", "")).strip()
    note = str(customer.get("note", "")).strip()[:500]
    save_address = bool(customer.get("save_address", True))

    if len(name) < 3 or len(name) > 150:
        return JsonResponse({"error": "Please enter a valid full name."}, status=400)

    if not phone.isdigit() or len(phone) != 10 or phone[0] not in "6789":
        return JsonResponse(
            {"error": "Please enter a valid 10-digit Indian mobile number."},
            status=400,
        )

    if email:
        try:
            validate_email(email)
        except ValidationError:
            return JsonResponse({"error": "Please enter a valid email address."}, status=400)

    if len(address) < 8 or not city or not state:
        return JsonResponse({"error": "Please enter a complete delivery address."}, status=400)

    if not pincode.isdigit() or len(pincode) != 6:
        return JsonResponse({"error": "Please enter a valid 6-digit PIN code."}, status=400)

    # 5. Cart validation
    if not isinstance(items, list) or not items or len(items) > 100:
        return JsonResponse({"error": "Cart is empty or contains too many items."}, status=400)

    quantities = {}
    try:
        for item in items:
            if not isinstance(item, dict):
                return JsonResponse({"error": "Invalid cart item."}, status=400)

            product_id = int(item.get("product_id"))
            quantity = int(item.get("quantity"))

            if product_id < 1 or quantity < 1 or quantity > 50:
                return JsonResponse({"error": "Invalid product ID or quantity."}, status=400)

            quantities[product_id] = quantities.get(product_id, 0) + quantity
            if quantities[product_id] > 50:
                return JsonResponse({"error": "Maximum 50 units per product allowed."}, status=400)
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid product ID or quantity."}, status=400)

    # 6. Payment method & UPI UTR validation
    store_settings = StoreSettings.get_solo()
    payment_method = str(data.get("payment_method", "COD")).strip().upper()
    upi_transaction_id = str(data.get("upi_transaction_id", "")).strip()

    if payment_method == "COD":
        if not store_settings.cod_enabled:
            return JsonResponse(
                {"error": "Cash on Delivery is currently disabled."},
                status=400,
            )
        payment_status = "Pending"
        upi_transaction_id = ""

    elif payment_method == "UPI_QR":
        if not store_settings.is_upi_ready:
            return JsonResponse(
                {"error": "UPI QR payment is currently unavailable. Please choose COD."},
                status=400,
            )
        if not re.fullmatch(r"[A-Za-z0-9\-_]{10,35}", upi_transaction_id):
            return JsonResponse(
                {"error": "Please enter a valid 12-digit UPI UTR / Transaction Reference ID."},
                status=400,
            )
        if (
            Order.objects.filter(upi_transaction_id__iexact=upi_transaction_id)
            .exclude(status="Cancelled")
            .exists()
        ):
            return JsonResponse(
                {"error": "This UPI UTR / Reference ID has already been used for another order."},
                status=400,
            )
        payment_status = "Verification Pending"

    else:
        return JsonResponse(
            {"error": "Selected payment method is currently unavailable."},
            status=400,
        )

    # 7. Atomic transaction: verify stock, calculate price from DB, apply coupon, save order
    try:
        with transaction.atomic():
            order_items = []
            subtotal = Decimal("0.00")

            for product_id in sorted(quantities):
                product = (
                    Product.objects.select_for_update().get(
                        id=product_id, is_available=True
                    )
                )
                quantity = quantities[product_id]

                if product.stock < quantity:
                    return JsonResponse(
                        {
                            "error": (
                                f"Not enough stock for {product.name}. "
                                f"Available stock: {product.stock}"
                            )
                        },
                        status=400,
                    )

                subtotal += product.price * quantity
                order_items.append(
                    {
                        "product": product,
                        "product_name": product.name,
                        "sku": product.sku,
                        "price": product.price,
                        "quantity": quantity,
                    }
                )

            # Coupon calculation from DB (Admin controlled)
            raw_coupon = str(pricing.get("coupon_code") or "").strip().upper()
            coupon_code = ""
            discount = Decimal("0.00")

            if raw_coupon:
                coupon = Coupon.objects.select_for_update().filter(code=raw_coupon).first()
                if coupon:
                    is_valid, err_msg = coupon.is_valid_for(subtotal)
                    if not is_valid:
                        return JsonResponse({"error": err_msg}, status=400)
                    discount = coupon.calculate_discount(subtotal)
                    coupon_code = coupon.code
                    coupon.used_count = F("used_count") + 1
                    coupon.save(update_fields=["used_count"])
                else:
                    return JsonResponse({"error": "Invalid coupon code."}, status=400)

            after_discount = max(Decimal("0.00"), subtotal - discount)

            if after_discount >= store_settings.free_shipping_threshold:
                delivery_charge = Decimal("0.00")
            else:
                delivery_charge = store_settings.delivery_charge

            total_amount = after_discount + delivery_charge

            # Generate unique Tvamev order number
            order_number = "TVM-" + uuid.uuid4().hex[:10].upper()

            order = Order.objects.create(
                user=request.user,
                order_number=order_number,
                customer_name=name,
                phone=phone,
                email=email,
                address=address,
                city=city,
                state=state,
                pincode=pincode,
                customer_note=note,
                subtotal=subtotal,
                discount=discount,
                coupon_code=coupon_code,
                delivery_charge=delivery_charge,
                total_amount=total_amount,
                payment_method=payment_method,
                payment_status=payment_status,
                upi_transaction_id=upi_transaction_id,
                status="Pending",
            )

            for item in order_items:
                OrderItem.objects.create(
                    order=order,
                    product=item["product"],
                    product_name=item["product_name"],
                    sku=item["sku"],
                    price=item["price"],
                    quantity=item["quantity"],
                )
                product = item["product"]
                product.stock -= item["quantity"]
                product.save(update_fields=["stock"])

            # Flipkart-style auto-save delivery address for future orders
            if save_address:
                profile, _ = CustomerProfile.objects.get_or_create(
                    user=request.user,
                    defaults={
                        "display_name": request.user.first_name or name,
                        "phone": phone,
                    },
                )
                if not profile.phone:
                    profile.phone = phone
                    profile.save(update_fields=["phone"])

                already_saved = CustomerAddress.objects.filter(
                    customer=profile,
                    address__iexact=address,
                    pincode=pincode,
                ).exists()

                if not already_saved:
                    has_any = CustomerAddress.objects.filter(customer=profile).exists()
                    CustomerAddress.objects.create(
                        customer=profile,
                        full_name=name,
                        phone=phone,
                        address=address,
                        city=city,
                        state=state,
                        pincode=pincode,
                        is_default=not has_any,
                    )

    except Product.DoesNotExist:
        return JsonResponse({"error": "A selected product is unavailable."}, status=400)
    except Exception:
        logging.exception("Tvamev order creation failed.")
        return JsonResponse(
            {"error": "Order save nahi ho saka. Please try again."},
            status=500,
        )

    return JsonResponse(
        {
            "success": True,
            "order_number": order.order_number,
            "status": order.status,
            "payment_status": order.payment_status,
            "total_amount": str(order.total_amount),
            "redirect_url": f"/order-confirmation/?order={order.order_number}",
            "message": "Order placed successfully.",
        },
        status=201,
    )


# ==================================================
# 6. ORDER CONFIRMATION (IDOR Protected)
# ==================================================

@login_required(login_url="login")
def order_confirmation(request):
    order_number = request.GET.get("order", "").strip()
    order = None

    if order_number:
        order = (
            Order.objects.filter(order_number=order_number, user=request.user)
            .prefetch_related("items")
            .first()
        )
    if not order:
        order = (
            Order.objects.filter(user=request.user)
            .prefetch_related("items")
            .order_by("-created_at")
            .first()
        )

    return render(request, "order_confirmation.html", {"order": order})


# ==================================================
# 7. CONTACT PAGE & ENQUIRY API (Crash Fixed + Spam Protected)
# ==================================================

@ensure_csrf_cookie
def contact(request):
    return render(request, "contact.html")


@require_POST
def submit_contact(request):
    ip = get_client_ip(request)
    allowed, _ = check_rate_limit("contact", ip, max_requests=5, window_seconds=900)
    if not allowed:
        return JsonResponse(
            {"error": "Too many enquiries sent. Please try again after 15 minutes."},
            status=429,
        )

    name = request.POST.get("name", "").strip()
    phone = request.POST.get("phone", "").strip()
    email = request.POST.get("email", "").strip()
    subject = request.POST.get("subject", "").strip()
    message = request.POST.get("message", "").strip()

    if len(name) < 2 or len(name) > 100:
        return JsonResponse({"error": "Please enter a valid name."}, status=400)

    if not phone.isdigit() or len(phone) != 10 or phone[0] not in "6789":
        return JsonResponse(
            {"error": "Please enter a valid 10-digit mobile number."},
            status=400,
        )

    if email:
        try:
            validate_email(email)
        except ValidationError:
            return JsonResponse({"error": "Please enter a valid email address."}, status=400)

    if len(message) < 10 or len(message) > 2000:
        return JsonResponse(
            {"error": "Message must be between 10 and 2000 characters."},
            status=400,
        )

    if len(subject) > 200:
        return JsonResponse({"error": "Subject is too long."}, status=400)

    enquiry = ContactMessage.objects.create(
        name=name,
        phone=phone,
        email=email,
        subject=subject,
        message=message,
    )

    return JsonResponse(
        {
            "success": True,
            "message": "Your enquiry has been received. Our Tvamev team will reach out soon.",
            "id": enquiry.id,
        },
        status=201,
    )


# ==================================================
# 8. SEO ENDPOINTS (Google Indexing)
# ==================================================

def robots_txt(request):
    sitemap_url = request.build_absolute_uri("/sitemap.xml")
    lines = [
        "User-agent: *",
        "Allow: /",
        "Disallow: /tvamev-desk/",
        "Disallow: /tvamev-sys-9482/",
        "Disallow: /dashboard/",
        "Disallow: /api/",
        "Disallow: /accounts/",
        f"Sitemap: {sitemap_url}",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


def sitemap_xml(request):
    base_urls = [
        (request.build_absolute_uri("/"), "1.0", "daily"),
        (request.build_absolute_uri("/shop/"), "0.9", "daily"),
        (request.build_absolute_uri("/contact/"), "0.6", "monthly"),
    ]

    xml_entries = []
    for loc, priority, freq in base_urls:
        xml_entries.append(
            f"  <url><loc>{xml_escape(loc)}</loc><changefreq>{freq}</changefreq><priority>{priority}</priority></url>"
        )

    products = Product.objects.filter(is_available=True).exclude(slug__isnull=True).exclude(slug="")
    for p in products:
        loc = request.build_absolute_uri(p.get_absolute_url())
        lastmod = p.updated_at.strftime("%Y-%m-%d")
        xml_entries.append(
            f"  <url><loc>{xml_escape(loc)}</loc><lastmod>{lastmod}</lastmod><changefreq>weekly</changefreq><priority>0.8</priority></url>"
        )

    xml_content = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(xml_entries)
        + "\n</urlset>"
    )
    return HttpResponse(xml_content, content_type="application/xml")