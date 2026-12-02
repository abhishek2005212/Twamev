import os
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import path, include

# Backup Django Admin branding
admin.site.site_header = "Tvamev System Admin"
admin.site.site_title = "Tvamev Admin"
admin.site.index_title = "System Database Control"

# Hidden backup admin path (Render par env var se kabhi bhi badal sakte ho)
ADMIN_URL_PATH = os.environ.get('DJANGO_ADMIN_PATH', 'tvamev-sys-9482').strip('/') + '/'

urlpatterns = [
    path(ADMIN_URL_PATH, admin.site.urls),

    # Google Login and Email Authentication
    path('accounts/', include('allauth.urls')),

    # Tvamev Website & Custom Staff Portal
    path('', include('store.urls')),
]

# Local development mein uploaded product images serve karne ke liye
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)