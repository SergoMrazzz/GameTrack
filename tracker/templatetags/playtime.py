from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def hours(minutes):
    return format(Decimal(minutes or 0) / 60, ".1f").removesuffix(".0")

@register.filter
def grouped_minutes(minutes):
    return f"{int(minutes or 0):,}".replace(",", "\u00a0")
