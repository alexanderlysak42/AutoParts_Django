from django.urls import path

from . import views

app_name = 'integrations'

urlpatterns = [
    path('delivery/cities/', views.city_search, name='city_search'),
    path('delivery/quote/', views.delivery_quote, name='delivery_quote'),
]
