"""Draw sprite icons inline.

iOS Safari sometimes paints an SVG <use> reference half-cut when it sits inside content that animates
in, so each icon is written out as its own small <svg> with the symbol's paths copied in.
"""
import re
from functools import lru_cache

from django import template
from django.template.loader import get_template
from django.utils.safestring import mark_safe

register = template.Library()
SYMBOL = re.compile(r'<symbol id="i-([\w-]+)" viewBox="([^"]+)">(.*?)</symbol>', re.S)


@lru_cache(maxsize=1)
def _symbols():
    source = get_template("catalog/parts/sprite.html").template.source
    return {name: (box, body) for name, box, body in SYMBOL.findall(source)}


@register.simple_tag
def inline_icon(name):
    box, body = _symbols().get(name, ("0 0 24 24", ""))
    return mark_safe(f'<svg class="icon" viewBox="{box}" aria-hidden="true">{body}</svg>')
