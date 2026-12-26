from urllib.parse import urljoin

from django.utils.encoding import iri_to_uri
from wagtail.models import Site

from .models import SEOSettings


class Policy:
    def __init__(self, request):
        self.site = Site.find_for_request(request)
        self.settings = SEOSettings.for_request(request)
        self.origin = self.settings.origin.rstrip("/") or request.build_absolute_uri("/").rstrip("/")
        self.routes = {block.value["path"]: block.value for block in self.settings.routes}

    def absolute(self, path):
        return iri_to_uri(urljoin(self.origin + "/", path))

    def blocked(self, path, obj=None):
        if not self.settings.indexing or getattr(obj, "noindex", False):
            return True
        if path.startswith("/forum/") and not self.settings.forum:
            return True
        if path.startswith("/tools/") and not self.settings.tools:
            return True
        return bool(self.routes.get(path, {}).get("noindex"))

    def canonical(self, path, obj=None):
        value = getattr(obj, "canonical", "") or self.routes.get(path, {}).get("canonical")
        return self.absolute(value or path)

    def included(self, path, obj=None):
        return (not self.blocked(path, obj)
                and getattr(obj, "in_sitemap", True)
                and self.routes.get(path, {}).get("in_sitemap", True)
                and self.canonical(path, obj) == self.absolute(path))


def topic_eligible(topic):
    return (topic.visible and topic.seo_approved and not topic.closed and not topic.section.noindex
            and bool(topic.body.strip() or topic.replies))
