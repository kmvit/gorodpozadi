import json
from decimal import Decimal

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from wagtail.models import Site

from .guides import GUIDES
from .models import ToolsSettings
from .tools import CATALOG


class ToolsTests(TestCase):
    def setUp(self):
        self.site = Site.objects.get(is_default_site=True)
        self.settings = ToolsSettings.for_site(self.site)

    def test_directory_and_metadata(self):
        response = self.client.get("/tools/")
        self.assertContains(response, 'class="tool-tile"', count=10)
        sitemap = self.client.get("/sitemap.xml")
        for path in ["/tools/"] + [f"/tools/{key}/" for key in CATALOG]:
            self.assertContains(sitemap, f"http://testserver{path}</loc>")
            html = BeautifulSoup(self.client.get(path).content, "html.parser")
            self.assertEqual(html.select_one("link[rel=canonical]")["href"], f"http://testserver{path}")
            graph = json.loads(html.select_one('script[type="application/ld+json"]').string)["@graph"]
            self.assertIn("BreadcrumbList", [obj["@type"] for obj in graph])
        self.assertEqual(self.client.get("/tools/unknown/").status_code,404)

    def test_public_guides_and_snippets(self):
        titles, descriptions = set(), set()
        for slug in CATALOG:
            with self.subTest(slug=slug):
                response = self.client.get(f"/tools/{slug}/")
                doc = BeautifulSoup(response.content, "html.parser")
                guide = GUIDES[slug]
                title = doc.title.get_text(strip=True)
                description = doc.select_one('meta[name="description"]')["content"]
                self.assertIn(guide.title, title)
                self.assertEqual(description, guide.description)
                self.assertIn(guide.example, doc.select_one(".tool-guide").get_text())
                self.assertIn(guide.question, doc.select_one(".tool-guide").get_text())
                titles.add(title)
                descriptions.add(description)
        self.assertEqual(len(titles), len(CATALOG))
        self.assertEqual(len(descriptions), len(CATALOG))

    def test_settings(self):
        self.settings.full_clean()
        self.settings.tools.stream_block.clean(self.settings.tools)
        self.client.force_login(get_user_model().objects.create_superuser(username="tools-editor"))
        edit = reverse("wagtailsettings:edit",args=["estimates","toolssettings",self.site.pk])
        self.assertContains(self.client.get(edit), 'id="tools')
        item = next(block.value for block in self.settings.tools if block.block_type=="fence")
        item["length"] = 10
        item["title"] = "Секции забора"
        item["intro"] = "Расчёт для дачного участка"
        self.settings.save()
        self.assertContains(self.client.get("/tools/"), "Секции забора")
        response = self.client.get("/tools/fence/")
        self.assertEqual(response.context["rows"][0][1], 4)
        doc = BeautifulSoup(response.content, "html.parser")
        self.assertIn(item["title"], doc.title.text)
        self.assertEqual(doc.select_one('meta[name="description"]')["content"], item["intro"])

    def test_examples(self):
        examples = dict(heat=84000,compare=200000,blocks=217035,concrete=220500,
                        fence=57600,roof=100800,insulation=100800,lumber=41580,upkeep=177600)
        for key, expected in examples.items():
            url = f"/tools/{key}/"
            with self.subTest(key=key):
                tool = self.client.get(url)
                self.assertEqual(tool.context["rows"][-1][1],expected)
                data = {field[0]:field[2] for field in CATALOG[key].fields}
                if key=="concrete":
                    data["kind"]="strip"
                response=self.client.post(url,data)
                self.assertEqual(response.context["rows"][-1][1],expected)
                self.assertFalse(response.context["form"].errors)

    def test_quantities(self):
        def run(key, **changes):
            data = {field[0]:field[2] for field in CATALOG[key].fields}
            return self.client.post(f"/tools/{key}/", dict(data, **changes)).context
        self.assertEqual(run("fence",length="30.1")["rows"][1][1],14)
        self.assertEqual(run("roof",length="11.1",slope="6.1",reserve=0)["rows"][1][1],66)
        self.assertEqual(run("lumber",pieces=1,reserve=1)["rows"][2][1],Decimal("0.09"))
        self.assertEqual(run("insulation",depth=151)["rows"][0][1],4)
        for key, field, value in [("heat","other",5000), ("blocks","openings",120),
                                   ("fence","span",0), ("insulation","pack",0), ("roof","reserve",-2)]:
            result=run(key,**{field:value})
            self.assertIn(field,result["form"].errors)
            self.assertFalse(result["rows"])

    def test_comparison(self):
        base = {"a":6000000, "b":800000, "c":6500000, "d":100000}
        response = self.client.post("/tools/compare/",{**base,"b0":"extra","b0_price":300000})
        self.assertEqual(response.context["results"]["Разница"],100000)
        self.assertContains(response,"дешевле предложение А")
        response = self.client.post("/tools/compare/",{**base,"b0":"unknown","b0_price":300000})
        self.assertContains(response,"известные суммы")
        self.assertNotContains(response,"дешевле предложение")
        self.assertEqual(response.context["results"]["Разница"],200000)
        self.assertContains(self.client.post("/tools/compare/",{**base,"b0":"extra"}),"Укажите доплату.")
