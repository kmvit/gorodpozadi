from .tools import CATALOG


def related_tools(settings, article):
    found = []
    for block in settings.tools:
        chosen = block.value.get("related")
        if chosen:
            match = any(page and page.pk == article.pk for page in chosen)
        else:
            match = article.slug in CATALOG[block.block_type].articles
        if match:
            found.append((block.block_type, block.value["title"]))
    return found
