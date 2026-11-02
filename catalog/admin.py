from django.contrib import admin
from unfold.admin import ModelAdmin

from catalog.models import Part


@admin.register(Part)
class PartAdmin(ModelAdmin):
    list_display = ('sku', 'name', 'manufacturer', 'retail_price', 'is_active')
    list_filter = ('is_active', 'manufacturer')
    search_fields = ('sku', 'sku_normalized', 'name', 'manufacturer')
    readonly_fields = ('sku_normalized',)
