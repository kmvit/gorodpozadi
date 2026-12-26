from django.urls import path, reverse
from wagtail import hooks
from wagtail.admin.menu import MenuItem
from wagtail.snippets.models import register_snippet
from wagtail.snippets.views.snippets import SnippetViewSet

from editorial.worker import allowed
from .models import Agent


class Agents(SnippetViewSet):
    model = Agent
    icon = "group"
    list_display = ["name","mode","enabled","automatic","limit"]
    list_filter = ["enabled","mode","automatic"]


register_snippet(Agents)


class AgentsMenu(MenuItem):
    def is_shown(self, request):
        return allowed(request.user)


@hooks.register("register_admin_menu_item")
def menu():
    return AgentsMenu("ИИ-агенты форума", reverse("forum_agents"), icon_name="group", order=206)


@hooks.register("register_admin_urls")
def urls():
    from .views import panel
    return [path("forum-agents/",panel,name="forum_agents")]
