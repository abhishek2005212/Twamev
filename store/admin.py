
from django.contrib import admin
from .models import (
    Product,
    Order,
    OrderItem,
    ContactMessage,
    CustomerProfile,
    CustomerAddress,
)


# =====================================
# PRODUCT ADMIN
# Products aur stock manage karne ke liye
# =====================================

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "name",
        "category",
        "price",
        "stock",
        "is_available",
    )

    list_filter = (
        "category",
        "is_available",
        "is_bestseller",
        "is_new_arrival",
    )

    search_fields = ("name", "sku", "category")

    list_editable = ("price", "stock", "is_available")


# =====================================
# CUSTOMER ADDRESS ADMIN
# Customer ke saved addresses
# =====================================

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

    list_filter = (
        "city",
        "state",
        "is_default",
    )

    search_fields = (
        "full_name",
        "phone",
        "customer__display_name",
        "customer__user__email",
        "city",
        "pincode",
    )


# =====================================
# CUSTOMER PROFILE ADMIN
# Customer accounts manage karne ke liye
# =====================================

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

    list_filter = (
        "login_method",
        "created_at",
    )

    search_fields = (
        "display_name",
        "phone",
        "user__email",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    inlines = [CustomerAddressInline]

    @admin.display(description="Email")
    def get_email(self, obj):
        return obj.user.email


# =====================================
# ORDER ITEMS INLINE
# =====================================

class OrderItemInline(admin.TabularInline):

    model = OrderItem
    extra = 0

    readonly_fields = (
        "product_name",
        "sku",
        "price",
        "quantity",
    )

    can_delete = False


# =====================================
# ORDER ADMIN
# Customer orders aur payment status
# =====================================

@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):

    list_display = (
        "order_number",
        "customer_name",
        "user",
        "phone",
        "total_amount",
        "payment_method",
        "payment_status",
        "status",
        "created_at",
    )

    list_filter = (
        "status",
        "payment_status",
        "payment_method",
        "created_at",
    )

    search_fields = (
        "order_number",
        "customer_name",
        "phone",
        "email",
        "user__email",
    )

    list_editable = (
        "status",
        "payment_status",
    )

    readonly_fields = (
        "order_number",
        "created_at",
    )

    inlines = [OrderItemInline]


# =====================================
# ORDER ITEM ADMIN
# =====================================

@admin.register(OrderItem)
class OrderItemAdmin(admin.ModelAdmin):

    list_display = (
        "order",
        "product_name",
        "sku",
        "price",
        "quantity",
    )

    search_fields = (
        "order__order_number",
        "product_name",
        "sku",
    )


# =====================================
# CONTACT MESSAGE ADMIN
# =====================================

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

    list_filter = (
        "is_resolved",
        "created_at",
    )

    search_fields = (
        "name",
        "email",
        "phone",
        "subject",
        "message",
    )

    list_editable = ("is_resolved",)

    readonly_fields = ("created_at",)
