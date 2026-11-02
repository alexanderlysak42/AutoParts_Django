from django.contrib import admin
from unfold.admin import ModelAdmin

from .models import Customer


@admin.register(Customer)
class CustomerAdmin(ModelAdmin):
    list_display = ('__str__', 'type', 'edrpou', 'contact_person')
    list_filter = ('type',)
    search_fields = ('company_name', 'edrpou', 'user__email')
    autocomplete_fields = ('user',)
