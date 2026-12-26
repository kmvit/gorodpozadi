from .health import health
from editorial.transfer import endpoint
from estimates import views as estimates
from seo import views as seo
from django.contrib.auth.views import LoginView, LogoutView
from forum import views as forum
from home.views import calculator, tools
from django.conf import settings
from django.urls import include, path
from django.contrib import admin

from wagtail.admin import urls as wagtailadmin_urls
from wagtail import urls as wagtail_urls
from wagtail.documents import urls as wagtaildocs_urls

from search import views as search_views

urlpatterns = [
    path("healthz/", health, name="health"),
    path("api/editorial/v1/<slug:action>/", endpoint, name="editorial_api"),
    path("tools/house/<slug:action>/", estimates.process, name="estimate_action"),
    path("account/estimates/compare/", estimates.saved, name="estimate_compare"),
    path("account/estimates/<int:pk>/", estimates.saved, name="estimate_detail"),
    path("account/estimates/<int:pk>/<slug:fmt>/", estimates.saved, name="estimate_export"),
    path("robots.txt", seo.robots, name="robots"),
    path("sitemap.xml", seo.sitemap, name="sitemap"),
    path("sitemap-<int:part>.xml", seo.sitemap, name="sitemap_part"),
    path("", include("accounts.urls")),
    path("forum/posts/<int:pk>/", forum.post_link, name="post_link"),
    path("login/", LoginView.as_view(template_name="login.html")),
    path("logout/", LogoutView.as_view()),
    path("tools/", tools, name="tools"),
    path("tools/<slug:slug>/", calculator, name="calculator"),
    path("forum/", forum.listing, name="forum"),
    path("forum/topics/new/", forum.create_topic, name="new_topic"),
    path("forum/<slug:section>/", forum.listing, name="forum_section"),
    path("forum/topics/<int:pk>/", forum.discussion, name="discussion"),
    path("forum/topics/<int:pk>/reply/", forum.reply, name="reply"),
    path("django-admin/", admin.site.urls),
    path("admin/", include(wagtailadmin_urls)),
    path("documents/", include(wagtaildocs_urls)),
    path("search/", search_views.search, name="search"),
]


if settings.DEBUG:
    from django.conf.urls.static import static
    from django.contrib.staticfiles.urls import staticfiles_urlpatterns

    # Serve static and media files from development server
    urlpatterns += staticfiles_urlpatterns()
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

urlpatterns = urlpatterns + [
    # For anything not caught by a more specific rule above, hand over to
    # Wagtail's page serving mechanism. This should be the last pattern in
    # the list:
    path("", include(wagtail_urls)),
    # Alternatively, if you want Wagtail pages to be served from a subpath
    # of your site, rather than the site root:
    #    path("pages/", include(wagtail_urls)),
]
