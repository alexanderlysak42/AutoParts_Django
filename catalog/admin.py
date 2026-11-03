from django.contrib import admin

from catalog.models import Part
from core.admin import ModelAdmin


@admin.register(Part)
class PartAdmin(ModelAdmin):
    list_display = ('sku', 'name', 'manufacturer', 'retail_price', 'is_active')
    list_filter = ('is_active', 'manufacturer')
    search_fields = ('sku', 'sku_normalized', 'name', 'manufacturer')
    readonly_fields = ('sku_normalized',)
