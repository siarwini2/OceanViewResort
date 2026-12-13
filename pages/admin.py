from django.contrib import admin

from .models import RateRequest


@admin.register(RateRequest)
class RateRequestAdmin(admin.ModelAdmin):
    list_display = ("id", "guest", "rates", "status", "reviewed_by", "created_at")
    list_filter = ("status",)
    readonly_fields = ("guest", "rates", "details", "reviewed_by", "reviewed_at", "created_at")
    exclude = ()

    def has_add_permission(self, request):
        return False
