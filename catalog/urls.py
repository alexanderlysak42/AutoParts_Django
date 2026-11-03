from django.urls import path

from catalog import views

app_name = 'catalog'

urlpatterns = [
    path('', views.PartListView.as_view(), name='list'),
    path('<int:pk>/', views.PartDetailView.as_view(), name='detail'),
    path('<int:pk>/<slug:slug>/', views.PartDetailView.as_view(), name='detail'),
]
