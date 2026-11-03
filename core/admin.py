from unfold.admin import ModelAdmin as UnfoldModelAdmin


class ModelAdmin(UnfoldModelAdmin):
    list_per_page = 25
    list_max_show_all = 100
