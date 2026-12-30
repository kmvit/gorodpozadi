from django import template
from wagtail.models import Page, Site
from home.models import HomePage, InfoPage, TopicPage
from estimates.tools import CATALOG

register = template.Library()


@register.simple_tag(takes_context=True)
def portal(context):
    request = context["request"]
    home = context.get("page")
    if not isinstance(home, HomePage):
        site = Site.find_for_request(request)
        home = HomePage.objects.filter(pk=site.root_page_id).first() if site else None
    if not home:
        return {}

    # Resolve all page links in one batch, including nested ListBlock items.
    menu = [item["value"] for item in home.navigation.get_prep_value()]
    footer = [item["value"] for item in home.footer.get_prep_value()]
    links = menu + [child["value"] for item in menu for child in item.get("children", [])]
    links += [child["value"] for column in footer for child in column["links"]]
    ids = {link["page"] for link in links if link.get("page")}
    pages = Page.objects.live().public().select_related("content_type").in_bulk(ids)
    cards = context["link_categories"] if "link_categories" in context else home.categories
    categories = {topic.pk for topic in cards}
    urls = {
        pk: page.get_url(request=request) for pk, page in pages.items()
        if page.content_type.model != TopicPage._meta.model_name or pk in categories
    }
    tools = {"/tools/", *(f"/tools/{slug}/" for slug in CATALOG)}

    def resolve(link):
        target = link.get("page")
        url = urls.get(target) if target else link.get("address")
        if url == "/#tools":
            url = "/tools/"
        if not url:
            return None
        if url.startswith("/tools/") and url not in tools:
            return None
        return {"label": link["label"], "url": url}

    def group(items):
        return [result for link in items if (result := resolve(link["value"]))]

    navigation, columns = [], []
    for item in menu:
        if parent := resolve(item):
            parent["children"] = group(item.get("children", []))
            navigation.append(parent)
    for column in footer:
        if children := group(column["links"]):
            columns.append({"heading": column["heading"], "links": children})
    labels = {
        "about": "О проекте", "editorial": "Редакция", "authors": "Авторы",
        "editorial-policy": "Редакционная политика", "contacts": "Контакты",
        "terms": "Условия использования", "privacy": "Конфиденциальность",
        "cookies": "Cookie и аналитика", "consent": "Согласие при регистрации",
    }
    published = set(InfoPage.objects.child_of(home).live().public().filter(
        slug__in=labels).values_list("slug", flat=True))
    existing = {link["url"] for column in columns for link in column["links"]}
    documents = [{"url": f"/{slug}/", "label": label} for slug, label in labels.items()
                 if slug in published and f"/{slug}/" not in existing]
    return {"home": home, "navigation": navigation, "columns": columns, "documents": documents}


@register.simple_tag
def registration_documents(home):
    from home.models import InfoPage

    if not home:
        return []
    return InfoPage.objects.child_of(home).live().public().filter(slug__in=["privacy", "terms"])
