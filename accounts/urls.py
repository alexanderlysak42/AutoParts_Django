from . import views
from django.urls import path, include

urlpatterns = [
    path('home/', views.home, name='home'),
    path('', include('django.contrib.auth.urls')),
]