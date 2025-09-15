# autouau/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='autouau_home'),
    path('autouau/', views.processar, name='autouau_processar'),
]
