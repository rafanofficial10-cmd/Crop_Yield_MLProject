from django.contrib import admin

from .models import PredictionRecord


@admin.register(PredictionRecord)
class PredictionRecordAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "year",
        "district_label",
        "crop_label",
        "area",
        "predicted_productivity",
        "created_at",
    )
    list_filter = ("year", "district_label", "crop_label")
    search_fields = ("user__username", "district_label", "crop_label")
    readonly_fields = ("created_at",)
