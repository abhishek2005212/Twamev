import uuid
from decimal import Decimal
from django.db import models
from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


# ==========================================
# STORE SETTINGS (Admin Controlled)
# ==========================================

class StoreSettings(models.Model):
    store_name = models.CharField(max_length=100, default="Tvamev")
    tagline = models.CharField(
        max_length=200,
        default="Shuddh Pooja Samagri & Sacred Essentials"
    )
    announcement_text = models.CharField(
        max_length=250,
        blank=True,
        default="Free Delivery on orders above ₹999 • Authentic Pooja Essentials"
    )
    is_announcement_active = models.BooleanField(default=True)

    # Contact & Support
    support_phone = models.CharField(max_length=20, blank=True)
    whatsapp_number = models.CharField(max_length=20, blank=True)
    support_email = models.EmailField(blank=True)
    store_address = models.TextField(blank=True)

    # Payment Controls (COD + Manual UPI QR until Razorpay is live)
    cod_enabled = models.BooleanField(default=True)
    upi_enabled = models.BooleanField(default=False)
    upi_id = models.CharField(max_length=120, blank=True)
    upi_payee_name = models.CharField(max_length=120, default="Tvamev")
    upi_qr_image = models.ImageField(
        upload_to="store/payment/",
        blank=True,
        null=True
    )
    upi_qr_url = models.URLField(max_length=500, blank=True)
    upi_instructions = models.CharField(
        max_length=250,
        blank=True,
        default="Scan the QR or pay to the UPI ID, then enter your 12-digit UTR number."
    )

    # Shipping & Inventory
    free_shipping_threshold = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("999.00")
    )
    delivery_charge = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("79.00")
    )
    low_stock_threshold = models.PositiveIntegerField(default=5)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Store Settings"
        verbose_name_plural = "Store Settings"

    def __str__(self):
        return f"{self.store_name} Settings"

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    @property
    def active_upi_qr(self):
        if self.upi_qr_image:
            try:
                return self.upi_qr_image.url
            except ValueError:
                pass
        return self.upi_qr_url or ""

    @property
    def is_upi_ready(self):
        return bool(self.upi_enabled and (self.upi_id or self.active_upi_qr))


# ==========================================
# PRODUCT MODEL
# ==========================================

class Product(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(
        max_length=220,
        unique=True,
        blank=True,
        null=True
    )
    category = models.CharField(
        max_length=100,
        default="Pooja Samagri",
        db_index=True
    )
    sku = models.CharField(max_length=40, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    original_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0
    )
    short_desc = models.CharField(max_length=250, blank=True)
    description = models.TextField(blank=True)

    # Direct upload + external URLs dono supported
    image = models.ImageField(
        upload_to="products/",
        blank=True,
        null=True
    )
    image_url = models.URLField(max_length=500, blank=True)
    images = models.JSONField(default=list, blank=True)
    highlights = models.JSONField(default=list, blank=True)

    rating = models.DecimalField(
        max_digits=3,
        decimal_places=2,
        default=5.0
    )
    reviews_count = models.PositiveIntegerField(default=0)
    stock = models.PositiveIntegerField(default=25)

    is_bestseller = models.BooleanField(default=False, db_index=True)
    is_new_arrival = models.BooleanField(default=False, db_index=True)
    is_available = models.BooleanField(default=True, db_index=True)

    # SEO fields for Google traffic
    meta_title = models.CharField(max_length=160, blank=True)
    meta_description = models.CharField(max_length=300, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_bestseller", "-created_at"]
        indexes = [
            models.Index(fields=["is_available", "category"]),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)[:180] or f"product-{uuid.uuid4().hex[:6]}"
            slug = base_slug
            counter = 1
            while Product.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def primary_image(self):
        if self.image:
            try:
                return self.image.url
            except ValueError:
                pass
        if self.image_url:
            return self.image_url
        if self.images and isinstance(self.images, list):
            return self.images[0]
        return ""

    @property
    def all_images(self):
        gallery = []
        if self.image:
            try:
                gallery.append(self.image.url)
            except ValueError:
                pass
        if self.image_url and self.image_url not in gallery:
            gallery.append(self.image_url)
        if isinstance(self.images, list):
            for img in self.images:
                if img and img not in gallery:
                    gallery.append(img)
        return gallery

    @property
    def discount_percent(self):
        if self.original_price and self.original_price > self.price and self.original_price > 0:
            diff = self.original_price - self.price
            return int((diff / self.original_price) * 100)
        return 0

    def get_absolute_url(self):
        if self.slug:
            return reverse("product_detail", kwargs={"slug": self.slug})
        return reverse("home")

    def __str__(self):
        return self.name


# ==========================================
# COUPON MODEL (Admin Controlled)
# ==========================================

class Coupon(models.Model):
    DISCOUNT_TYPE_CHOICES = [
        ("PERCENT", "Percentage (%)"),
        ("FLAT", "Flat Amount (₹)"),
    ]

    code = models.CharField(max_length=30, unique=True)
    description = models.CharField(max_length=180, blank=True)
    discount_type = models.CharField(
        max_length=15,
        choices=DISCOUNT_TYPE_CHOICES,
        default="PERCENT"
    )
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    min_order_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal("0.00")
    )
    max_discount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True
    )
    usage_limit = models.PositiveIntegerField(
        default=0,
        help_text="0 means unlimited uses"
    )
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def is_valid_for(self, subtotal):
        if not self.is_active:
            return False, "This coupon is currently inactive."
        if self.expires_at and timezone.now() > self.expires_at:
            return False, "This coupon has expired."
        if self.usage_limit > 0 and self.used_count >= self.usage_limit:
            return False, "This coupon usage limit has been reached."
        if subtotal < self.min_order_amount:
            return False, f"Minimum order of ₹{int(self.min_order_amount)} required."
        return True, "Valid"

    def calculate_discount(self, subtotal):
        if self.discount_type == "PERCENT":
            discount = (subtotal * self.discount_value / Decimal("100")).quantize(Decimal("1"))
            if self.max_discount and discount > self.max_discount:
                discount = self.max_discount
        else:
            discount = self.discount_value
        return min(discount, subtotal)

    def __str__(self):
        return self.code


# ==========================================
# CUSTOMER PROFILE & ADDRESS MODELS
# ==========================================

class CustomerProfile(models.Model):
    LOGIN_METHOD_CHOICES = [
        ("email", "Email"),
        ("google", "Google"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="customer_profile"
    )
    display_name = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=15, blank=True)
    login_method = models.CharField(
        max_length=20,
        choices=LOGIN_METHOD_CHOICES,
        default="email"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.display_name or self.user.email or self.user.username


class CustomerAddress(models.Model):
    customer = models.ForeignKey(
        CustomerProfile,
        on_delete=models.CASCADE,
        related_name="addresses"
    )
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=15)
    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=6)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.full_name} - {self.city}"


# ==========================================
# STAFF ROLE & PERMISSIONS MODEL
# ==========================================

class StaffProfile(models.Model):
    ROLE_CHOICES = [
        ("MANAGER", "Store Manager"),
        ("ORDER_STAFF", "Orders & Dispatch Staff"),
        ("CATALOG_STAFF", "Products & Inventory Staff"),
        ("SUPPORT_STAFF", "Customer Support Staff"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_profile"
    )
    role = models.CharField(
        max_length=25,
        choices=ROLE_CHOICES,
        default="ORDER_STAFF"
    )
    phone = models.CharField(max_length=15, blank=True)

    # Granular e-commerce permissions
    can_manage_products = models.BooleanField(default=False)
    can_manage_orders = models.BooleanField(default=True)
    can_manage_customers = models.BooleanField(default=False)
    can_manage_coupons = models.BooleanField(default=False)
    can_manage_messages = models.BooleanField(default=True)
    can_manage_settings = models.BooleanField(default=False)
    can_view_analytics = models.BooleanField(default=False)

    is_active_staff = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_staff_members"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"


# ==========================================
# ADMIN & STAFF ACTIVITY AUDIT LOG
# ==========================================

class AdminActivityLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="admin_logs"
    )
    action = models.CharField(max_length=120)
    target = models.CharField(max_length=200, blank=True)
    details = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        who = self.actor.username if self.actor else "System"
        return f"{who}: {self.action}"


# ==========================================
# ORDER & ORDER ITEM MODELS
# ==========================================

class Order(models.Model):
    STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Confirmed", "Confirmed"),
        ("Packed", "Packed"),
        ("Shipped", "Shipped"),
        ("Delivered", "Delivered"),
        ("Cancelled", "Cancelled"),
    ]

    PAYMENT_METHOD_CHOICES = [
        ("COD", "Cash on Delivery"),
        ("UPI_QR", "UPI / QR Payment"),
        ("RAZORPAY_ONLINE", "Online Payment"),
    ]

    PAYMENT_STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Verification Pending", "Verification Pending"),
        ("Paid", "Paid"),
        ("Failed", "Failed"),
        ("Refunded", "Refunded"),
    ]

    order_number = models.CharField(
        max_length=30,
        unique=True
    )

    # Keep related_name intact for backward compatibility
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="twamev_orders"
    )

    customer_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=15)
    email = models.EmailField(blank=True)
    address = models.TextField()
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=6)
    customer_note = models.TextField(blank=True)

    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    coupon_code = models.CharField(max_length=30, blank=True)
    delivery_charge = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    payment_method = models.CharField(
        max_length=30,
        choices=PAYMENT_METHOD_CHOICES,
        default="COD"
    )
    payment_status = models.CharField(
        max_length=25,
        choices=PAYMENT_STATUS_CHOICES,
        default="Pending",
        db_index=True
    )
    upi_transaction_id = models.CharField(max_length=60, blank=True)

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="Pending",
        db_index=True
    )

    # Fulfillment & Internal Tracking
    courier_name = models.CharField(max_length=100, blank=True)
    tracking_id = models.CharField(max_length=100, blank=True)
    admin_note = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.order_number} - {self.customer_name}"


class OrderItem(models.Model):
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="items"
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )
    product_name = models.CharField(max_length=200)
    sku = models.CharField(max_length=40, blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()

    def __str__(self):
        return f"{self.product_name} x {self.quantity}"

    @property
    def line_total(self):
        return self.price * self.quantity


# ==========================================
# CONTACT MESSAGE MODEL
# ==========================================

class ContactMessage(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=15, blank=True)
    subject = models.CharField(max_length=200, blank=True)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_resolved = models.BooleanField(default=False, db_index=True)
    admin_reply_note = models.TextField(blank=True)

    class Meta:
        ordering = ["is_resolved", "-created_at"]

    def __str__(self):
        return f"{self.name} - {self.created_at:%d-%m-%Y}"