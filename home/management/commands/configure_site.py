from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from wagtail.models import Site

from editorial.models import DeskSettings
from home.models import HomePage, Journal
from seo.models import SEOSettings


class Command(BaseCommand):
    help = "Bind the default site to SITE_DOMAIN and set up navigation on a clean database only"

    @transaction.atomic
    def handle(self, **options):
        if settings.DEBUG or not getattr(settings, "DOMAIN", None):
            raise CommandError("Requires production settings")
        site = Site.objects.select_for_update().get(is_default_site=True)
        home = HomePage.objects.get(pk=site.root_page_id)
        if site.hostname not in ("localhost", settings.DOMAIN):
            raise CommandError("Existing domain differs. Check Wagtail Sites before continuing.")
        site.hostname, site.port = settings.DOMAIN, 443
        site.save()
        DeskSettings.load()
        seo = SEOSettings.for_site(site)
        if seo.origin and seo.origin.rstrip("/") != settings.WAGTAILADMIN_BASE_URL:
            raise CommandError("SEO origin differs from SITE_DOMAIN")
        if not seo.origin:
            seo.origin = settings.WAGTAILADMIN_BASE_URL
            seo.save()
        if home.get_children().exists() or home.title != "Home" or home.has_unpublished_changes:
            return
        journal = home.add_child(instance=Journal(title="Журнал", slug="articles"))
        journal.save_revision().publish()
        home.title = settings.WAGTAIL_SITE_NAME
        home.tagline = "Журнал о строительстве и жизни за городом"
        home.search_description = home.tagline
        home.tools = [("tool", {"tool": k, "label": v}) for k, v in
                      [("house", "Стоимость дома"), ("compare", "Сравнение смет"), ("heat", "Отопление")]]
        links = [{"label": "Журнал", "page": journal}, {"label": "Калькуляторы", "address": "/tools/"},
                 {"label": "Форум", "address": "/forum/"}]
        home.navigation = [("item", dict(item, children=[])) for item in links]
        home.footer = [("column", {"heading": "Разделы", "links": links})]
        home.save_revision().publish()
        seo.indexing = False
        seo.save(update_fields=["indexing"])
