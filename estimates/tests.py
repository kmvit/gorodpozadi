import io
import json

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook
from wagtail.models import Site

from .models import Estimate, EstimateSettings
from .pricing import calculate, catalog


class EstimatesTests(TestCase):
    def setUp(self):
        self.site = Site.objects.get(is_default_site=True)
        self.cfg = EstimateSettings.for_site(self.site)
        self.options = catalog(self.cfg)
        self.state = {key: choices[0]["code"] for key, choices in self.options.items()}
        self.state.update(area=100, edits={}, extras=[])
        self.reader = get_user_model().objects.create_user(username="reader")

    def submit(self, action, *, amounts=None):
        if amounts is None:
            amounts = [r["amount"] for r in calculate(self.options, self.state)["rows"]]
        return self.client.post(reverse("estimate_action", args=[action]), json.dumps({
            "state":self.state, "amounts":amounts, "name":"Дом для семьи",
        }),content_type="application/json")

    def test_calculate(self):
        q = calculate(self.options, self.state)
        self.assertEqual(q["total"],6800000)
        self.assertEqual(q["unit"],68000)
        self.state.update(region="south",floor="two",finish="off",edits={"roof":700000},
                          extras=[{"name":"Забор","amount":120000}])
        q = calculate(self.options,self.state)
        self.assertEqual(q["total"],round(4900000*.92*.95)+700000+276000+120000)
        self.assertTrue(q["rows"][2]["manual"])
        with self.assertRaises(ValueError):
            calculate(self.options,dict(self.state,wall="missing"))

    def test_export(self):
        self.state["extras"] = [{"name":"=1+1", "amount":200}]
        response = self.submit("xlsx")
        sheet = load_workbook(io.BytesIO(response.content)).active
        self.assertEqual(sheet["A12"].data_type,"s")
        self.assertEqual(sheet["D13"].value,"=SUM(D6:D12)")
        self.assertEqual(sheet["D14"].value,"=ROUND(D13/100,0)")
        self.assertTrue(self.submit("pdf").content.startswith(b"%PDF"))
        self.assertEqual(self.submit("save").status_code,403)
        self.assertEqual(self.submit("pdf",amounts=[1]).status_code,400)
        self.state["area"]=-1
        self.assertEqual(self.submit("xlsx",amounts=[]).status_code,400)

    def test_saved_snapshots(self):
        self.client.force_login(self.reader)
        self.assertEqual(self.submit("save").status_code,200)
        self.state["area"]=120
        self.assertEqual(self.submit("save").status_code,200)
        first,second=Estimate.objects.order_by("pk")
        self.cfg.catalog[0].value["price"]=9999
        self.cfg.save()
        self.assertEqual(self.submit("save").status_code,400)
        url=reverse("estimate_compare")
        args={"id":[first.pk,second.pk]}
        response=self.client.get(url,args)
        self.assertEqual(response.context["choices"][1].difference,1360000)
        self.assertContains(response,"6\xa0800\xa0000")
        self.assertContains(response,"Металлочерепица")
        self.assertContains(self.client.get("/account/"),"Дом для семьи")
        self.client.force_login(get_user_model().objects.create_user(username="other"))
        self.assertEqual(self.client.get(url,args).status_code,404)
        self.assertEqual(self.client.get(reverse("estimate_detail",args=[first.pk])).status_code,404)
        self.assertEqual(self.client.get(reverse("estimate_export",args=[first.pk,"pdf"])).status_code,404)

    def test_settings(self):
        self.client.force_login(get_user_model().objects.create_superuser("editor"))
        response=self.client.get(reverse("wagtailsettings:edit",args=["estimates","estimatesettings",self.site.pk]))
        self.assertContains(response,'id="catalog')
        self.cfg.catalog.stream_block.clean(self.cfg.catalog)
        self.cfg.full_clean()
        self.cfg.catalog[1].value["code"]=self.cfg.catalog[0].value["code"]
        with self.assertRaises(ValidationError):
            self.cfg.full_clean()
