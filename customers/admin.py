from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Customer


@admin.register(Customer)
class CustomerAdmin(ModelAdmin):
    list_display = ('__str__', 'type', 'edrpou', 'phone', 'price_group', 'credit_limit')
    list_filter = ('type', 'price_group')
    list_select_related = ('user', 'price_group')
    search_fields = ('company_name', 'edrpou', 'phone', 'user__email', 'user__last_name')
    autocomplete_fields = ('user', 'price_group')
