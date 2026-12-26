from django import template
from seo.metadata import metadata

register = template.Library()
register.simple_tag(metadata, takes_context=True, name="seo_metadata")
