# reservations/templatetags/staff_extras.py
from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def peso(value):
    """6000 -> ₱6,000   |   1234.5 -> ₱1,234.50"""
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return ""
    text = f"{amount:,.2f}"
    if text.endswith(".00"):
        text = text[:-3]
    return f"₱{text}"
