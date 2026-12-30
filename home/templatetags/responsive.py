from django import template
from wagtail.images.models import Filter, ResponsiveImage
from wagtail.images.shortcuts import get_renditions_or_not_found

register = template.Library()


@register.simple_tag
def responsive(image, widths, sizes, **attrs):
    """Keep one WebP candidate per width, including smaller originals."""
    if not image:
        return ""
    candidates = sorted({min(int(w), image.width) for w in widths.split(",")})
    filters = [Filter(spec=f"width-{w}|format-webp") for w in candidates]
    renditions = get_renditions_or_not_found(image, filters)
    if len(renditions) > 1:
        attrs["sizes"] = sizes
    attrs.setdefault("decoding", "async")
    return ResponsiveImage(renditions, attrs).__html__()
