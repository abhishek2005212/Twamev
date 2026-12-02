from django.contrib import admin
from .models import (
    StoreSettings,
    Product,
    Coupon,
    Order,
    OrderItem,
    ContactMessage,
    CustomerProfile,
    CustomerAddress,
    StaffProfile,
    AdminActivityLog,
)


@admin.register(StoreSettings)
class StoreSettingsAdmin(admin.ModelAdmin):
    list_display = (
        "store_name",
        "cod_enabled",
        "upi_enabled",
        "upi_id",
        "free_shipping_threshold",
        "delivery_charge",
        "updated_at",
    )


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "name",
        "category",
        "price",
        "stock",
        "is_available",
        "is_bestseller",
    )
    list_filter = (
        "category",
        "is_available",
        "is_bestseller",
        "is_new_arrival",
    )
    search_fields = ("name", "slug", "sku", "category")
    list_editable = ("price", "stock", "is_available")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "discount_type",
        "discount_value",
        "min_order_amount",
        "used_count",
        "usage_limit",
        "is_active",
        "expires_at",
    )
    list_filter = ("discount_type", "is_active")
    search_fields = ("code", "description")
    list_editable = ("is_active",)


@admin.register(CustomerAddress)
class CustomerAddressAdmin(admin.ModelAdmin):
    list_display = (
        "full_name",
        "customer",
        "phone",
        "city",
        "state",
        "pincode",
        "is_default",
    )
    list_filter = ("city", "state", "is_default")
    search_fields = (
        "full_name",
        "phone",
        "customer__display_name",
        "customer__user__email",
        "city",
        "pincode",
    )


class CustomerAddressInline(admin.TabularInline):
    model = CustomerAddress
    extra = 0


@admin.register(CustomerProfile)
class CustomerProfileAdmin(admin.ModelAdmin):
    list_display = (
        "display_name",
        "get_email",
        "phone",
        "login_method",
        "created_at",
    )
    list_filter = ("login_method", "created_at")
    search_fields = ("display_name", "phone", "user__email")
    readonly_fields = ("created_at", "updated_at")
    inlines = [CustomerAddressInline]

    @admin.display(description="Email")
    def get_email(self, obj):
        return obj.user.email


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ("product_name", "sku", "price", "quantity")
    can_delete = False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "order_number",
        "customer_name",
        "phone",
        "total_amount",
        "payment_method",
        "payment_status",
        "upi_transaction_id",
        "status",
        "created_at",
    )
    list_filter = ("status", "payment_status", "payment_method", "created_at")
    search_fields = (
        "order_number",
        "customer_name",
        "phone",
        "email",
        "upi_transaction_id",
        "tracking_id",
        "user__email",
    )
    list_editable = ("status", "payment_status")
    readonly_fields = ("order_number", "created_at", "updated_at")
    inlines = [OrderItemInline]


@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):
    list_display = ("order", "product_name", "sku", "price", "quantity")
    search_fields = ("order__order_number", "product_name", "sku")


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "email",
        "phone",
        "subject",
        "is_resolved",
        "created_at",
    )
    list_filter = ("is_resolved", "created_at")
    search_fields = ("name", "email", "phone", "subject", "message")
    list_editable = ("is_resolved",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(StaffProfile)
class StaffProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "role",
        "is_active_staff",
        "can_manage_products",
        "can_manage_orders",
        "can_manage_customers",
        "can_manage_settings",
    )
    list_filter = ("role", "is_active_staff")
    search_fields = ("user__username", "user__email", "phone")


@admin.register(AdminActivityLog)
class AdminActivityLogAdmin(admin.ModelAdmin):
    list_display = ("actor", "action", "target", "ip_address", "created_at")
    list_filter = ("created_at",)
    search_fields = ("actor__username", "action", "target", "ip_address")
    readonly_fields = ("actor", "action", "target", "details", "ip_address", "created_at")