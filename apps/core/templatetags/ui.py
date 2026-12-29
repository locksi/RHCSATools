from django import template
from django.templatetags.static import static
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def icon(name, css_class=""):
    """A decorative icon from the local Lucide sprite."""
    return format_html(
        '<svg class="icon {}" aria-hidden="true" focusable="false"><use href="{}#{}"></use></svg>',
        css_class, static("vendor/icons.svg"), name,
    )


@register.filter
def duration(seconds):
    """Recorded study time, e.g. 0 min, 42 min, 2 h 5 min."""
    minutes = int(seconds or 0) // 60
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"
