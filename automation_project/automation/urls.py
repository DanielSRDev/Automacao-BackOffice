# automation/urls.py
from django.urls import path
from .views import process_file

urlpatterns = [
    path('', process_file, name='upload'),
]
