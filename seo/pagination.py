from django.http import HttpResponsePermanentRedirect


def page_link(request, number):
    params = request.GET.copy()
    if number == 1:
        params.pop("page", None)
    else:
        params["page"] = number
    return "?" + params.urlencode() if params else request.get_full_path().partition("?")[0]


def first_page_redirect(request):
    if request.method in ("GET", "HEAD") and request.GET.get("page") == "1":
        return HttpResponsePermanentRedirect(page_link(request, 1))
