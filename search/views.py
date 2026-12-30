from django.shortcuts import get_object_or_404, render
from wagtail.models import Site

from home.journal import journal_context
from home.models import Journal
from seo.pagination import first_page_redirect


def search(request):
    site = Site.find_for_request(request)
    journal = get_object_or_404(Journal.objects.child_of(site.root_page).live().public())
    if redirect := first_page_redirect(request):
        return redirect
    return render(request, "search/search.html", journal_context(journal, request))
