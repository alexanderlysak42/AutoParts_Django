from django.urls import path

from . import views

urlpatterns = [
    path('accounts/register/', views.RegisterView.as_view(), name='register'),
    path('cabinet/', views.cabinet, name='cabinet'),
    path('cabinet/orders/', views.order_list, name='cabinet_orders'),
    path('cabinet/orders/<int:pk>/', views.order_detail, name='cabinet_order'),
    path('cabinet/orders/<int:pk>/return/', views.order_return, name='cabinet_order_return'),
    path('cabinet/returns/', views.return_list, name='cabinet_returns'),
    path('cabinet/finance/', views.finance, name='cabinet_finance'),
    path('cabinet/profile/', views.profile, name='cabinet_profile'),
]
