from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet

from .models import Post, Section, Topic


class TopicViewSet(SnippetViewSet):
    model = Topic
    menu_label = "Темы форума"
    add_to_admin_menu = True
    icon = "comment"
    list_display = ["title", "section", "author", "visible", "closed", "seo_approved"]
    list_filter = ["visible", "closed", "seo_approved", "section"]
    search_fields = ["title"]


register_snippet(TopicViewSet)


class SectionViewSet(SnippetViewSet):
    model = Section
    menu_label = "Разделы форума"
    add_to_admin_menu = True
    icon = "folder-open-inverse"
    list_display = ["title", "slug"]


class ReplyViewSet(SnippetViewSet):
    model = Post
    menu_label = "Ответы форума"
    add_to_admin_menu = True
    icon = "comment"
    list_display = ["topic", "author", "created", "approved"]
    list_filter = ["approved"]
    search_fields = ["body"]


register_snippet(SectionViewSet)
register_snippet(ReplyViewSet)
