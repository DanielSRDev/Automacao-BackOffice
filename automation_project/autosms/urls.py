from django.urls import path
from . import views

urlpatterns = [
    path('', views.sms_view, name='sms'),
]