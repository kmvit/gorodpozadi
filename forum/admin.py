from django.contrib import admin
from .models import Post, Section, Topic

admin.site.register(Section)


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    list_display = ("title", "section", "visible", "closed")
    list_filter = ("section", "visible", "closed")
    raw_id_fields = ("page",)


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("topic", "author", "created", "approved")
    list_filter = ("approved",)
