from decimal import Decimal

from django import template
from django.utils.formats import number_format

register = template.Library()


@register.filter
def quantity(value):
    """Use up to six decimals for quantities and retain very small positive volumes."""
    precision = 6
    value = Decimal(value)
    if 0 < value < Decimal("0.000001"):
        return "< 0,000001"
    rounded = round(value, precision).normalize()
    return number_format(rounded, decimal_pos=max(0, -rounded.as_tuple().exponent), force_grouping=True)
