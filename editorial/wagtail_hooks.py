from django.urls import path, reverse
from wagtail import hooks
from wagtail.admin import messages
from wagtail.admin.menu import MenuItem
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet

from home.models import Article
from .articles import audit
from .models import Keyword, Plan
from .worker import allowed


class PlanAdmin(SnippetViewSet):
    model = Plan
    icon = "doc-full"
    list_display = ["title", "target", "section", "revision_needed", "track"]
    list_filter = ["revision_needed", "track", "section"]
    search_fields = ["title", "focus"]


class KeywordAdmin(SnippetViewSet):
    model = Keyword
    icon = "search"
    list_display = ["phrase", "volume", "cluster", "region", "measured", "manual"]
    list_filter = ["manual", "region"]
    search_fields = ["phrase", "cluster"]


register_snippet(PlanAdmin)
register_snippet(KeywordAdmin)


class EditorialMenu(MenuItem):
    def is_shown(self, request):
        return allowed(request.user)


@hooks.register("register_admin_menu_item")
def menu():
    return EditorialMenu("Редакция", reverse("editorial"), icon_name="edit", order=205)


@hooks.register("register_admin_urls")
def urls():
    from .views import desk
    from .devices import devices
    return [
        path("editorial/", desk, name="editorial"),
        path("editorial/devices/", devices, name="editorial_devices"),
        path("editorial/<int:pk>/", desk, name="editorial_plan"),
    ]


@hooks.register("before_publish_page")
def check_before_publish(request, page):
    if isinstance(page, Article):
        plan = Plan.objects.filter(article=page).first()
        issues = audit(page, plan.focus if plan else "")
        if issues:
            messages.warning(request, "SEO · " + " ".join(issues))
