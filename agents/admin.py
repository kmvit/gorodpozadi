from django.contrib import admin
from .models import Agent, Draft

admin.site.register(Agent)


@admin.register(Draft)
class DraftAdmin(admin.ModelAdmin):
    list_display = ("topic", "agent", "created", "rejected", "reviewed")
    list_filter = ("agent", "rejected")
    readonly_fields = ("post",)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj and (obj.run_id or obj.post_id))
