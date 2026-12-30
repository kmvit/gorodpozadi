from django import template
from seo.metadata import metadata
from seo.pagination import page_link

register = template.Library()
register.simple_tag(page_link)
register.simple_tag(metadata, takes_context=True, name="seo_metadata")
