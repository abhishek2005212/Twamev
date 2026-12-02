from django.db.utils import OperationalError, ProgrammingError
from .models import StoreSettings, Product, StaffProfile


def store_context(request):
    """Har page par store settings, nav categories aur staff status provide karta hai."""
    store_settings = None
    nav_categories = []
    is_desk_user = False

    try:
        store_settings = StoreSettings.get_solo()
        nav_categories = list(
            Product.objects.filter(is_available=True)
            .values_list("category", flat=True)
            .distinct()
            .order_by("category")[:8]
        )
    except (OperationalError, ProgrammingError):
        pass

    user = getattr(request, "user", None)
    if user and user.is_authenticated:
        if user.is_superuser:
            is_desk_user = True
        elif user.is_staff:
            try:
                is_desk_user = StaffProfile.objects.filter(
                    user=user,
                    is_active_staff=True
                ).exists()
            except (OperationalError, ProgrammingError):
                is_desk_user = False

    return {
        "store_settings": store_settings,
        "nav_categories": nav_categories,
        "is_desk_user": is_desk_user,
    }