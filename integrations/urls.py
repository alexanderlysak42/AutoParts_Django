from django.urls import path

from . import views

app_name = 'integrations'

urlpatterns = [
    path('delivery/cities/', views.city_search, name='city_search'),
    path('delivery/warehouses/', views.warehouse_search, name='warehouse_search'),
    path('delivery/quote/', views.delivery_quote, name='delivery_quote'),
    path('orders/<int:pk>/pay/', views.pay_order, name='pay_order'),
    path('payments/callback/', views.payment_callback, name='payment_callback'),
    path('payments/<str:reference>/return/', views.payment_return, name='payment_return'),
    path('payments/<str:reference>/test/', views.stub_payment, name='stub_payment'),
]
