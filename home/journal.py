import re
from html import unescape

from django.core.paginator import InvalidPage, Paginator
from django.http import Http404
from django.utils.html import strip_tags

from .models import Article, topic_cards


def normalize(text):
    return " ".join(re.findall(r"\w+", text.casefold().replace("ё", "е")))


def journal_context(journal, request):
    categories = topic_cards(journal.get_parent())
    articles = Article.objects.child_of(journal).live().public().select_related("cover", "wide_cover")
    by_slug = {category.slug: category for category in categories}
    selected = by_slug.get(request.GET.get("category"))
    legacy = request.GET.get("section")
    heading = ""
    if selected:
        articles = articles.filter(id__in=[row["value"] for row in selected.picks.raw_data])
        heading = selected.title
    elif legacy in dict(Article.SECTIONS):
        articles = articles.filter(section=legacy)
        heading = dict(Article.SECTIONS)[legacy]

    query = request.GET.get("query", "").strip()[:120]
    order = request.GET.get("order", "new")
    sorting = {
        "new": ("-first_published_at", "-id"),
        "editor": ("-priority", "-first_published_at", "-id"),
        "title": ("title", "id"),
    }
    if order not in sorting:
        order = "new"
    articles = articles.order_by(*sorting[order])
    terms = normalize(query)
    if terms:
        # A category can contain relevant guides that never mention its name.
        match = next((cat for cat in categories if normalize(cat.title) == terms), None)
        if match:
            articles = articles.filter(id__in=[row["value"] for row in match.picks.raw_data])
        else:
            articles = articles.autocomplete(terms, operator="and", order_by_relevance=False)
    elif query:
        articles = articles.none()

    paginator = Paginator(articles, journal.per_page)
    try:
        results = paginator.page(request.GET.get("page", "1"))
    except InvalidPage:
        raise Http404("В журнале нет такой страницы.")

    memberships = {}
    for category in categories:
        for row in category.picks.raw_data:
            memberships.setdefault(row["value"], []).append(category)
    for item in results:
        options = memberships.get(item.pk, [])
        item.rubric = selected or next((cat for cat in options if cat.slug == item.section),
                                       options[0] if options else None)
        if journal.show_excerpt:
            excerpt = item.lead or item.search_description or item.body
            item.excerpt = " ".join(unescape(strip_tags(excerpt)).split())
    return {
        "journal": journal, "link_categories": categories, "selected_category": selected,
        "filter_heading": heading, "query": query, "order": order, "articles": results,
        "page_numbers": paginator.get_elided_page_range(results.number, on_each_side=1, on_ends=1),
    }
