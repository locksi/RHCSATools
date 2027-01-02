import re

from django import template
from django.utils.html import conditional_escape, format_html, format_html_join
from django.utils.safestring import mark_safe

register = template.Library()


def _inline(text):
    """`code` and **strong**. Everything is escaped first, so content can never add markup."""
    html = str(conditional_escape(text))
    html = re.sub(r"`([^`]+)`", r"<code>\1</code>", html)
    return mark_safe(re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", html))  # noqa: S308


@register.filter
def inline(text):
    return _inline(text or "")


@register.filter
def prose(text):
    """Paragraphs separated by blank lines; a paragraph of '- ' lines is a list."""
    blocks = []
    for block in re.split(r"\n\s*\n", (text or "").strip()):
        lines = block.strip().split("\n")
        if all(line.startswith(("- ", "  ")) for line in lines) and lines[0].startswith("- "):
            items = re.split(r"\n- ", block.strip()[2:])
            blocks.append(format_html("<ul>{}</ul>", format_html_join(
                "", "<li>{}</li>", ((_inline(" ".join(i.split())),) for i in items))))
        else:
            blocks.append(format_html("<p>{}</p>", _inline(" ".join(block.split()))))
    return mark_safe("".join(blocks))  # noqa: S308


@register.filter
def tokens(breakdown):
    """The command cut into [text, number or None] pieces; a numbered piece has an explanation."""
    command, at, pieces = breakdown["command"], 0, []
    for number, (token, *_) in enumerate(breakdown["parts"], 1):
        start = command.index(token, at)
        if start > at:
            pieces.append((command[at:start], None))
        pieces.append((token, number))
        at = start + len(token)
    if at < len(command):
        pieces.append((command[at:], None))
    return pieces


@register.filter
def man(page):
    """crontab(5) as the learner types it: man 5 crontab. A file path stays as it is."""
    found = re.fullmatch(r"(.+)\((\w+)\)", page)
    return f"man {found[2]} {found[1]}" if found else page
