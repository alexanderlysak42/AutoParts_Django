from django.contrib import admin

from .models import Customer


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'type', 'edrpou', 'contact_person')
    list_filter = ('type',)
    search_fields = ('company_name', 'edrpou', 'user__email')
    autocomplete_fields = ('user',)
