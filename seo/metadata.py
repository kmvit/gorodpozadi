import json
from html import unescape

from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.safestring import mark_safe

from wagtail.images.models import SourceImageIOError

from home.models import Article, HomePage, Journal, TopicPage, TopicsIndex
from .policy import Policy, topic_eligible

def plain(text):
    return " ".join(unescape(strip_tags(str(text or ""))).split())


def jsonld(graph):
    # Escape HTML delimiters even inside user-provided strings.
    data = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)
    return mark_safe(data.replace("<", r"\u003C").replace(">", r"\u003E").replace("&", r"\u0026"))


def forum_author(user, policy, publisher):
    profile = getattr(user, "profile", None)
    if user is None or (profile and profile.is_editorial):
        return {key: publisher[key] for key in ("@type", "@id", "name", "url")}
    data = {"@type": "Person", "name": getattr(profile, "name", "") or user.username}
    if user.is_active:
        data["url"] = policy.absolute(reverse("member", args=[user.pk]))
    return data


def item_list(policy, links):
    return {"@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": position, "name": title, "url": policy.absolute(path)}
        for position, (title, path) in enumerate(links, start=1)
    ]}


def structured(policy, context, meta, page, topic, section):
    cfg = policy.settings
    url = meta["canonical"]
    root = policy.absolute("/")
    home = context["layout"].get("home")
    logo = static("img/gp.svg")
    if home and home.logo:
        try:
            logo = home.logo.get_rendition("width-220|format-webp").url
        except SourceImageIOError:
            pass
    org = {"@type": "Organization", "@id": root + "#publisher", "name": cfg.brand,
           "url": root, "logo": policy.absolute(logo)}
    website = {"@type": "WebSite", "@id": root + "#site", "url": root,
               "name": cfg.brand, "inLanguage": "ru", "publisher": org}
    entity = {"@type": "WebPage", "url": url, "name": meta["title"],
              "description": meta["description"], "inLanguage": "ru",
              "isPartOf": {"@id": website["@id"]}}
    graph = [website, entity]
    crumbs = [("Главная", root)]
    if isinstance(page, Article):
        parent = context["journal"]
        crumbs.append((parent.title, policy.absolute(parent.get_url(request=context["request"]))))
        category = context.get("primary_category")
        if category:
            crumbs.append((category.title, policy.absolute(category.get_url(request=context["request"]))))
        author_type = "Organization" if page.byline.startswith("Редакция") else "Person"
        article = {"@type": "Article", "mainEntityOfPage": url, "headline": page.title,
                   "author": {"@type": author_type, "name": page.byline}, "publisher": org,
                   "articleSection": page.get_section_display(), "image": [meta["image"]],
                   "description": meta["description"], "inLanguage": "ru"}
        for field, stamp in (("datePublished", page.first_published_at), ("dateModified", page.last_published_at)):
            if stamp:
                article[field] = stamp.isoformat(timespec="seconds")
        graph.append(article)
    elif isinstance(page, TopicPage):
        parent = page.get_parent()
        crumbs.append((parent.title, policy.absolute(parent.get_url(request=context["request"]))))
        entity["@type"] = "CollectionPage"
    elif context.get("directory"):
        entity["@type"] = "CollectionPage"
        entity["mainEntity"] = item_list(policy, (
            (block.value["title"], reverse("calculator", args=[block.block_type]))
            for block in context["directory"].tools
        ))
    elif context.get("tool_slug"):
        crumbs.append((context["directory_title"], policy.absolute("/tools/")))
        entity["mainEntity"] = {"@type": "WebApplication", "name": context["heading"],
                                "url": url, "description": meta["description"],
                                "inLanguage": "ru", "applicationCategory": "UtilitiesApplication"}
    elif topic or section:
        crumbs.append(("Форум", policy.absolute("/forum/")))
        if section:
            entity["@type"] = "CollectionPage"
        if topic:
            crumbs.append((topic.section.title, policy.absolute(reverse("forum_section", args=[topic.section.slug]))))
            if topic.body.strip():
                author = forum_author(topic.author, policy, org)
                graph.append({"@type": "DiscussionForumPosting", "url": url, "headline": topic.title,
                    "author": author, "text": topic.body, "datePublished": topic.created.isoformat(),
                    "comment": [{"@type": "Comment", "text": post.body, "url": url + f"#post-{post.pk}",
                                 "datePublished": post.created.isoformat(),
                                 "author": forum_author(post.author, policy, org)}
                                for post in context["posts"]]})
    elif isinstance(page, (TopicsIndex, Journal)) or context.get("topics") is not None and not page:
        entity["@type"] = "CollectionPage"
    if isinstance(page, (Journal, TopicPage, TopicsIndex)):
        if isinstance(page, TopicsIndex):
            items = context["items"]
        elif context.get("guide"):
            items = ([context["feature"]] if context["feature"] else []) + context["listing"]
        else:
            items = context["articles"]
        entity["mainEntity"] = item_list(policy, (
            (item.title, item.get_url(request=context["request"])) for item in items
        ))
    if not isinstance(page, HomePage):
        crumbs.append((meta["heading"], url))
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": label, "item": target}
            for i, (label, target) in enumerate(crumbs, start=1)
        ]})
    return jsonld(graph)


def metadata(context):
    request = context["request"]
    page, topic, section = (context.get(key) for key in ("page", "topic", "active"))
    route = getattr(request.resolver_match, "url_name", None)
    if getattr(request, "is_preview", False) or getattr(request, "in_preview_panel", False):
        return {"robots": "noindex,nofollow"}
    if page and (not page.live or page.get_view_restrictions().exists()):
        return {"robots": "noindex,nofollow"}
    if not page:
        required = {"tools": "heading", "calculator": "heading", "forum": "topics", "discussion": "topic", "forum_section": "active"}
        if route not in required or required[route] not in context:
            return {"robots": "noindex,nofollow"}
    policy = Policy(request)
    cfg = policy.settings
    path = request.path
    obj = page or topic or section
    overrides = policy.routes.get(path, {})

    def field(name):
        return getattr(obj, name, None) or overrides.get(name)

    blocked = policy.blocked(path, obj)
    number = 1
    if page:
        heading = page.title
        if isinstance(page, HomePage):
            heading = "Строительство и жизнь за городом"
        if isinstance(page, (Journal, TopicPage, TopicsIndex)):
            blocked |= not bool(context.get("items" if isinstance(page, TopicsIndex) else "articles"))
        if isinstance(page, Journal):
            filtered = any(request.GET.get(key) for key in ("section", "category", "query", "order"))
            blocked |= filtered
            if not filtered:
                number = context["articles"].number
        elif isinstance(page, TopicPage) and request.GET.get("order"):
            blocked = True
        description = (getattr(page, "lead", "") or getattr(page, "intro", "") or
                       getattr(page, "body", "") or context.get("reading_html"))
        if isinstance(page, Journal):
            description = "Статьи о выборе участка, строительстве, ремонте и жизни за городом."
        elif isinstance(page, TopicsIndex):
            description = "Рубрики журнала и подборки материалов о загородном доме."
    elif topic:
        heading = topic.title
        description = topic.body or f"Обсуждение в разделе «{topic.section.title}»."
        blocked |= not topic_eligible(topic)
    elif route in ("calculator","tools"):
        heading = context["heading"]
        description = context["tool_description"]
    else:
        heading = section.title if section else getattr(context["layout"].get("home"), "board_title", "Форум")
        description = (section.description or f"Вопросы и обсуждения в разделе «{heading}».") if section else getattr(context["layout"].get("home"), "board_intro", "")
        blocked |= not bool(context["topics"])
    canonical = policy.canonical(path, obj)
    if route in ("forum", "discussion", "forum_section"):
        blocked |= bool(request.GET.get("q") or request.GET.get("tab") or request.GET.get("quote"))
        number = context["posts" if topic else "topics"].number

    title = field("seo_title")
    if not title:
        title = context.get("tool_title") or heading
        if isinstance(page, HomePage):
            title = "Строительство частного дома и жизнь за городом"
        elif isinstance(page, TopicPage):
            title += " — статьи и советы"
        elif section:
            title += " — вопросы и ответы на форуме"
    if number > 1:
        title += f" · Страница {number}"
        if not field("canonical"):
            canonical += f"?page={number}"
    if cfg.suffix and title != cfg.brand:
        title += " · " + cfg.brand
    description = field("search_description") or plain(description)[:200] or cfg.description
    img = field("og_image") or getattr(page, "wide_cover", None) or getattr(page, "cover", None) or context.get("tool_image") or cfg.image
    image_path = static(context.get("tool_art", "img/house.webp"))
    if img and (cfg.social or cfg.schema):
        try:
            image_path = img.get_rendition("fill-1200x630|format-webp").url
        except SourceImageIOError:
            pass
    data = {
        "title": title, "description": description, "heading": heading,
        "robots": "noindex,follow" if blocked else "index,follow",
        "canonical": canonical, "brand": cfg.brand, "social": cfg.social,
        "og_type": "article" if isinstance(page, Article) else "website",
        "og_title": field("og_title") or title, "og_description": field("og_description") or description,
        "image": policy.absolute(image_path),
    }
    if isinstance(page, HomePage):
        data.update(yandex=cfg.yandex, google=cfg.google)
    if cfg.schema and not blocked:
        data["graph"] = structured(policy, context, data, page, topic, section)
    if cfg.metrica and cfg.counter and not blocked and not request.user.is_staff and request.method == "GET":
        data.update(counter=cfg.counter, goals=cfg.goals)
    return data
