from itertools import islice
from xml.etree import ElementTree as ET

from django.http import Http404, HttpResponse
from django.urls import reverse
from django.views.decorators.http import require_safe
from wagtail.models import Page

from forum.models import Section, Topic
from home.models import Article, TopicPage, TopicsIndex, Journal, topic_cards
from estimates.tools import CATALOG
from .policy import Policy, topic_eligible

LIMIT = 10000
NS = "http://www.sitemaps.org/schemas/sitemap/0.9"


@require_safe
def robots(request):
    policy = Policy(request)
    cfg = policy.settings
    lines = ["User-agent: *", "Disallow: /admin/", "Disallow: /django-admin/"]
    lines.extend(f"Disallow: {line.strip()}" for line in cfg.disallow.splitlines() if line.strip())
    if cfg.indexing and cfg.sitemap:
        lines.extend(["", "Sitemap: " + policy.absolute(reverse("sitemap"))])
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


def entries(request, policy):
    root = policy.site.root_page
    categories = {p.pk for p in topic_cards(root)}
    pages = Page.objects.descendant_of(root, inclusive=True).live().public()
    has_articles = Article.objects.descendant_of(root).live().public().exists()
    for page in pages.order_by("path").specific().iterator(chunk_size=500):
        if isinstance(page, TopicPage) and page.pk not in categories:
            continue
        if isinstance(page, TopicsIndex) and not categories:
            continue
        if isinstance(page, Journal) and not has_articles:
            continue
        parts = page.get_url_parts(request=request)
        if parts and parts[2] and parts[0] == policy.site.pk and policy.included(parts[2], page):
            yield policy.absolute(parts[2]), page.last_published_at

    if policy.included("/tools/"):
        yield policy.absolute("/tools/"), None
    for slug in CATALOG:
        path = reverse("calculator", args=[slug])
        if policy.included(path):
            yield policy.absolute(path), None
    if not policy.settings.forum:
        return
    sections = Section.objects.filter(topic__visible=True).distinct().order_by("pk")
    if sections and policy.included("/forum/"):
        yield policy.absolute("/forum/"), None
    for section in sections:
        path = reverse("forum_section", args=[section.slug])
        if policy.included(path, section):
            yield policy.absolute(path), None
    for topic in Topic.public_list().filter(seo_approved=True, closed=False).order_by("pk").iterator():
        path = reverse("discussion", args=[topic.pk])
        if topic_eligible(topic) and policy.included(path, topic):
            yield policy.absolute(path), None


@require_safe
def sitemap(request, part=None):
    policy = Policy(request)
    if not policy.settings.sitemap:
        raise Http404
    records = entries(request, policy) if policy.settings.indexing else iter(())
    if part is not None:
        if not 1 <= part <= 50000:
            raise Http404
        rows = list(islice(records, (part - 1) * LIMIT, part * LIMIT))
        if not rows:
            raise Http404
    else:
        rows = list(islice(records, LIMIT + 1))
    if len(rows) > LIMIT:
        index = ET.Element("sitemapindex", xmlns=NS)
        count = len(rows) + sum(1 for _ in records)
        for number in range(1, (count + LIMIT - 1) // LIMIT + 1):
            node = ET.SubElement(index, "sitemap")
            ET.SubElement(node, "loc").text = policy.absolute(reverse("sitemap_part", args=[number]))
        root = index
    else:
        root = ET.Element("urlset", xmlns=NS)
        for loc, modified in rows:
            node = ET.SubElement(root, "url")
            ET.SubElement(node, "loc").text = loc
            if modified:
                ET.SubElement(node, "lastmod").text = modified.isoformat(timespec="seconds")
    return HttpResponse(ET.tostring(root, encoding="utf-8", xml_declaration=True),
                        content_type="application/xml; charset=utf-8")
