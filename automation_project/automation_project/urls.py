from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('core.urls')),  # <- Página principal no root
    path('zap/', include('automationzap.urls')),
    path('upload/', include('automation.urls')),
    path('sms/', include('autosms.urls')),
    path('autouau/', include('autouau.urls')),
]
