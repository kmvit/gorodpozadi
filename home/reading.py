from math import ceil

from bs4 import BeautifulSoup
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

from .views import Calculator, TOOLS, calculate


def reading_context(page, request):
    # Work on rendered, escaped template output so legacy RichText headings also
    # participate in the same index as StreamField sections.
    html = render_to_string("home/article/content.html", {"page": page}, request=request)
    fragment = BeautifulSoup(html, "html.parser")
    toc = []
    for heading in fragment.find_all("h2"):
        title = heading.get_text(" ", strip=True)
        if title:
            anchor = f"chapter-{len(toc) + 1}"
            heading["id"] = anchor
            toc.append((anchor, title))
    text = page.lead + " " + fragment.get_text(" ", strip=True)
    context = {
        "reading_html": mark_safe(str(fragment)),
        "minutes": max(1, ceil(len(text.split()) / 200)),
        "toc": toc if page.show_toc else [],
        "journal": page.get_parent(),
    }
    if page.calculator:
        block = page.calculator[0]
        slug = block.block_type
        labels = TOOLS[slug][1]
        form = Calculator(labels, request.GET if "calc-a" in request.GET else None,
                          prefix="calc", initial=block.value)
        context.update(calc_title=block.value["title"], calc_form=form,
                       results=calculate(form, slug))
    return context
