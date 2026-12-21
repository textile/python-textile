from __future__ import annotations

import re

_HALIGN_MAP: dict[str, str] = {
    '<': 'left',
    '=': 'center',
    '>': 'right',
    '<>': 'justify',
}

_VALIGN_MAP: dict[str, str] = {
    '^': 'top',
    '-': 'middle',
    '~': 'bottom',
}

_SAFE_ID_CLASS_RE = re.compile(r'^[-a-zA-Z 0-9_/\[\].:#]+$')
_SAFE_CLASS_RE = re.compile(r'^[-a-zA-Z 0-9_./\[\]]*$')
_SAFE_ID_RE = re.compile(r'^#[-a-zA-Z0-9_.:]*$')
_LANG_UNRESTRICTED_RE = re.compile(r'^[a-zA-Z0-9_-]+$')
_LANG_RESTRICTED_RE = re.compile(r'^[a-zA-Z]{2}(?:[-_][a-zA-Z]{2})?$')


def parse_block_attributes(
    raw_atts: str,
    *,
    element: str | None = None,
    restricted: bool = False,
    include_id: bool = True,
) -> dict[str, str]:
    """Parse Textile attributes (alignment, padding, class/id, style, lang, table spans).

    Scans the attribute string in a single linear pass to guarantee O(n) runtime.
    In restricted mode, user-supplied inline CSS ``{...}`` is dropped and ``[lang]``
    must match a strict language code pattern.
    """
    if not raw_atts:
        return {}

    styles: list[str] = []
    css_class = ''
    elem_id = ''
    lang = ''
    colspan = ''
    rowspan = ''
    span = ''
    width = ''
    pad_left = 0
    pad_right = 0
    halign = ''
    valign = ''

    i = 0
    n = len(raw_atts)
    while i < n:
        ch = raw_atts[i]

        if ch == '{':
            end = raw_atts.find('}', i + 1)
            if end != -1:
                if not restricted:
                    for part in raw_atts[i + 1 : end].split(';'):
                        cleaned_part = part.strip()
                        if cleaned_part:
                            styles.append(cleaned_part)
                i = end + 1
                continue

        if ch == '[':
            end = raw_atts.find(']', i + 1)
            if end != -1:
                candidate = raw_atts[i + 1 : end]
                lang_re = _LANG_RESTRICTED_RE if restricted else _LANG_UNRESTRICTED_RE
                if lang_re.match(candidate):
                    lang = candidate
                i = end + 1
                continue

        if ch == '(':
            end = raw_atts.find(')', i + 1)
            if end > i + 1 and '(' not in raw_atts[i + 1 : end]:
                inner = raw_atts[i + 1 : end]
                if _SAFE_ID_CLASS_RE.match(inner):
                    if '#' in inner:
                        cls_part, hash_part = inner.split('#', 1)
                        if _SAFE_CLASS_RE.match(cls_part):
                            css_class = cls_part
                        if include_id and _SAFE_ID_RE.match(f'#{hash_part}'):
                            elem_id = hash_part
                    elif _SAFE_CLASS_RE.match(inner):
                        css_class = inner
                i = end + 1
                continue
            pad_left += 1
            i += 1
            continue

        if ch == ')':
            pad_right += 1
            i += 1
            continue

        if ch == '\\' and element in ('td', 'th', 'col'):
            j = i + 1
            while j < n and raw_atts[j].isdigit():
                j += 1
            if j > i + 1:
                digits = raw_atts[i + 1 : j]
                if element == 'col':
                    span = digits
                else:
                    colspan = digits
                i = j
                continue

        if ch == '/' and element in ('td', 'th'):
            j = i + 1
            while j < n and raw_atts[j].isdigit():
                j += 1
            if j > i + 1:
                rowspan = raw_atts[i + 1 : j]
                i = j
                continue

        if ch.isdigit() and element == 'col':
            j = i
            while j < n and raw_atts[j].isdigit():
                j += 1
            width = raw_atts[i:j]
            i = j
            continue

        if raw_atts[i : i + 2] == '<>':
            halign = _HALIGN_MAP['<>']
            i += 2
            continue

        if ch in _HALIGN_MAP:
            halign = _HALIGN_MAP[ch]
            i += 1
            continue

        if ch in _VALIGN_MAP and element in ('td', 'th', 'tr'):
            valign = _VALIGN_MAP[ch]
            i += 1
            continue

        i += 1

    if valign:
        styles.append(f'vertical-align:{valign}')
    if pad_left:
        styles.append(f'padding-left:{pad_left}em')
    if pad_right:
        styles.append(f'padding-right:{pad_right}em')
    if halign:
        styles.append(f'text-align:{halign}')

    result: dict[str, str] = {}
    if styles:
        result['style'] = f'{"; ".join(styles)};'
    if css_class:
        result['class'] = css_class
    if elem_id:
        result['id'] = elem_id
    if lang:
        result['lang'] = lang
    if colspan:
        result['colspan'] = colspan
    if rowspan:
        result['rowspan'] = rowspan
    if span:
        result['span'] = span
    if width:
        result['width'] = width
    return result
