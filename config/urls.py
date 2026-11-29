from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),

    # Google Login and Email Authentication
    path('accounts/', include('allauth.urls')),

    # Twamev Website
    path('', include('store.urls')),
]