from django.contrib import admin

from catalog.models import Part


@admin.register(Part)
class PartAdmin(admin.ModelAdmin):
    list_display = ('sku', 'name', 'price')
    search_fields = ('sku', 'name')
