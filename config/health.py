from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


@never_cache
@require_safe
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM wagtailcore_site LIMIT 1")
            if not cursor.fetchone():
                raise RuntimeError
        cache.set("healthcheck", 1, 30)
        if cache.get("healthcheck") != 1:
            raise RuntimeError
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok", "revision": getattr(settings, "RELEASE_SHA", "local")})
