import json
from io import StringIO
from unittest.mock import patch

from bs4 import BeautifulSoup
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from wagtail.models import Site

from home.models import InfoPage
from seo.models import SEOSettings


class InfoTests(TestCase):
    def test_publish(self):
        site = Site.objects.get(is_default_site=True)
        site.hostname = "gorodpozadi.ru"
        site.save()
        config = SEOSettings.for_site(site)
        config.origin = "https://gorodpozadi.ru"
        config.counter = "116392365"
        config.save()
        root = site.root_page.specific
        rules = root.add_child(instance=InfoPage(slug="rules", title="Правила", body="<p>1</p>"))
        rules.save_revision().publish()
        rules.body = "<p>2</p>"
        draft = rules.save_revision()
        from home.management.commands.publish_info import BASE
        base = dict.fromkeys(BASE)
        base["rules"] = draft.pk

        def run(*args):
            data = json.dumps(dict(email="e@example.org", owner="Автор", dative="Автору"))
            with patch("sys.stdin", StringIO(data)), patch.dict(BASE, base):
                call_command("publish_info", *args, stdout=StringIO())

        run()
        self.assertEqual(InfoPage.objects.live().count(), 1)
        config.refresh_from_db()
        self.assertFalse(config.metrica)
        run("--publish")
        self.assertEqual(InfoPage.objects.live().count(), 10)
        self.assertEqual(InfoPage.objects.live().filter(noindex=False).count(), 5)
        for path in ("/", "/about/", "/privacy/", "/cookies/"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200)
            doc = BeautifulSoup(response.content, "html.parser")
            self.assertEqual(len(doc.select('footer a[href="/cookies/"]')), 1)
            self.assertEqual(bool(doc.select('script[data-counter="116392365"][data-goals="yes"]')),
                             path in ("/", "/about/"))
            self.assertEqual(bool(doc.select("#analytics-status")), path == "/cookies/")
        with self.assertRaises(CommandError):
            run("--publish")
