from __future__ import annotations

import re
from dataclasses import dataclass

from textile.ast import (
    Document,
    Element,
    HTMLRenderer,
    HTMLType,
    Node,
    RawHTMLNode,
    TextNode,
)

FULL_BLOCK_TAGS: tuple[str, ...] = (
    'p',
    'bq',
    'bc',
    'h1',
    'h2',
    'h3',
    'h4',
    'h5',
    'h6',
    'pre',
    'notextile',
    '###',
)

LITE_BLOCK_TAGS: tuple[str, ...] = ('bq', 'bc')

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

# Non-backtracking, linear-time block header regexes (safe against ReDoS).
# Alignment tokens never use nested quantifiers.
_ALIGN_TOKEN = r'(?:<>|<|>|=|\^|-|~|[()](?! ))'
_ATTR_BLOCK = r'(?:\([^)\n]+\)|\[[^\]\n]+\]|\{[^}\n]+\})'


def _compile_block_re(tags: tuple[str, ...]) -> re.Pattern[str]:
    tag_alt = '|'.join(re.escape(t) for t in tags)
    return re.compile(
        rf'^(?P<tag>{tag_alt})'
        rf'(?P<atts>(?:{_ALIGN_TOKEN}|{_ATTR_BLOCK})*)'
        rf'\.(?P<ext>\.?)'
        rf'(?::(?P<cite>\S+))?'
        rf' (?P<content>.*)$',
        flags=re.DOTALL,
    )


_FULL_BLOCK_RE = _compile_block_re(FULL_BLOCK_TAGS)
_LITE_BLOCK_RE = _compile_block_re(LITE_BLOCK_TAGS)

_SAFE_ID_CLASS_RE = re.compile(r'^[-a-zA-Z 0-9_/\[\].:#]+$')
_SAFE_CLASS_RE = re.compile(r'^[-a-zA-Z 0-9_./\[\]]*$')
_SAFE_ID_RE = re.compile(r'^#[-a-zA-Z0-9_.:]*$')
_LANG_UNRESTRICTED_RE = re.compile(r'^[a-zA-Z0-9_-]+$')
_LANG_RESTRICTED_RE = re.compile(r'^[a-zA-Z]{2}(?:[-_][a-zA-Z]{2})?$')


def normalize_newlines(text: str) -> str:
    """Normalize line endings to LF and strip leading/trailing blank lines."""
    out = text.replace('\r\n', '\n').replace('\r', '\n')
    out = re.sub(r'^[ \t]+$', '', out, flags=re.MULTILINE)
    return out.strip('\n')


def parse_block_attributes(
    raw_atts: str,
    *,
    restricted: bool = False,
    include_id: bool = True,
) -> dict[str, str]:
    """Parse Textile block attributes (alignment, padding, class/id, style, lang).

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
                    raw_style = raw_atts[i + 1 : end].strip().rstrip(';')
                    if raw_style:
                        styles.append(raw_style)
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
            if end != -1 and '(' not in raw_atts[i + 1 : end]:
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

        if raw_atts[i : i + 2] == '<>':
            halign = _HALIGN_MAP['<>']
            i += 2
            continue

        if ch in _HALIGN_MAP:
            halign = _HALIGN_MAP[ch]
            i += 1
            continue

        if ch in _VALIGN_MAP:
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
    return result


@dataclass(slots=True)
class _ActiveExtendedBlock:
    """Tracks an open extended block (e.g. ``p..``, ``bq..``, ``bc..``, ``pre..``)."""

    tag: str
    attributes: dict[str, str]
    cite: str
    chunks: list[str]


class TextileParser:
    """AST-based Textile parser."""

    def __init__(
        self,
        *,
        restricted: bool = False,
        lite: bool = False,
        head_offset: int = 0,
        html_type: HTMLType = 'xhtml',
    ) -> None:
        self.restricted = restricted
        self.lite = lite
        self.head_offset = head_offset
        self.html_type = html_type
        self.renderer = HTMLRenderer(html_type=html_type)

    def parse(self, text: str) -> str:
        """Parse Textile source and render the resulting AST to HTML."""
        return self.renderer.render(self.parse_to_ast(text))

    def parse_to_ast(self, text: str) -> Document:
        """Parse Textile source into a structured :class:`Document` AST."""
        normalized = normalize_newlines(text)
        if not normalized:
            return Document()

        raw_blocks = re.split(r'\n{2,}', normalized)
        block_re = _LITE_BLOCK_RE if self.lite else _FULL_BLOCK_RE

        nodes: list[Node] = []
        active_ext: _ActiveExtendedBlock | None = None

        for chunk in raw_blocks:
            match = block_re.match(chunk)
            if match:
                if active_ext is not None:
                    nodes.extend(self._finalize_extended(active_ext))
                    active_ext = None

                tag = match.group('tag')
                raw_atts = match.group('atts')
                ext = match.group('ext')
                cite = match.group('cite') or ''
                content = match.group('content')
                attributes = parse_block_attributes(raw_atts, restricted=self.restricted)

                if ext:
                    active_ext = _ActiveExtendedBlock(
                        tag=tag,
                        attributes=attributes,
                        cite=cite,
                        chunks=[content],
                    )
                else:
                    node = self._build_block(tag, attributes, cite, content)
                    if node is not None:
                        nodes.append(node)
            elif active_ext is not None:
                active_ext.chunks.append(chunk)
            elif chunk.startswith(' '):
                if self.restricted:
                    nodes.append(TextNode(chunk))
                else:
                    nodes.append(RawHTMLNode(chunk))
            else:
                nodes.append(
                    Element(
                        tag='p',
                        children=self.parse_inline(chunk),
                    )
                )

        if active_ext is not None:
            nodes.extend(self._finalize_extended(active_ext))

        return Document(children=nodes)

    def parse_inline(self, text: str) -> list[Node]:
        """Convert inline text into AST nodes, turning single newlines into ``<br />``."""
        lines = text.split('\n')
        children: list[Node] = []
        for idx, line in enumerate(lines):
            if idx > 0:
                children.append(Element(tag='br'))
                children.append(RawHTMLNode('\n'))
            if line:
                children.append(TextNode(line))
        return children

    def _resolve_heading_tag(self, tag: str) -> str:
        level = min(int(tag[1]) + self.head_offset, 6)
        return f'h{max(level, 1)}'

    def _build_block(
        self,
        tag: str,
        attributes: dict[str, str],
        cite: str,
        content: str,
    ) -> Node | None:
        match tag:
            case '###':
                return None

            case 'notextile':
                return TextNode(content) if self.restricted else RawHTMLNode(content)

            case 'pre':
                return Element(
                    tag='pre',
                    attributes=dict(attributes),
                    children=[TextNode(content)],
                )

            case 'bc':
                return Element(
                    tag='pre',
                    attributes=dict(attributes),
                    children=[
                        Element(
                            tag='code',
                            attributes=dict(attributes),
                            children=[TextNode(content)],
                        )
                    ],
                )

            case 'bq':
                outer_attrs: dict[str, str] = {}
                if cite:
                    outer_attrs['cite'] = cite
                outer_attrs.update(attributes)
                return Element(
                    tag='blockquote',
                    attributes=outer_attrs,
                    children=[
                        Element(
                            tag='p',
                            attributes=dict(attributes),
                            children=self.parse_inline(content),
                        )
                    ],
                )

            case 'h1' | 'h2' | 'h3' | 'h4' | 'h5' | 'h6':
                return Element(
                    tag=self._resolve_heading_tag(tag),
                    attributes=dict(attributes),
                    children=self.parse_inline(content),
                )

            case _:
                return Element(
                    tag=tag,
                    attributes=dict(attributes),
                    children=self.parse_inline(content),
                )

    def _finalize_extended(self, active: _ActiveExtendedBlock) -> list[Node]:
        match active.tag:
            case '###':
                return []

            case 'notextile':
                joined = '\n\n'.join(active.chunks)
                return [TextNode(joined) if self.restricted else RawHTMLNode(joined)]

            case 'pre' | 'bc':
                joined = '\n\n'.join(active.chunks)
                node = self._build_block(active.tag, active.attributes, active.cite, joined)
                assert node is not None
                return [node]

            case 'bq':
                outer_attrs: dict[str, str] = {}
                if active.cite:
                    outer_attrs['cite'] = active.cite
                outer_attrs.update(active.attributes)
                paragraphs: list[Node] = [
                    Element(
                        tag='p',
                        attributes=dict(active.attributes),
                        children=self.parse_inline(chunk),
                    )
                    for chunk in active.chunks
                ]
                return [
                    Element(
                        tag='blockquote',
                        attributes=outer_attrs,
                        children=paragraphs,
                    )
                ]

            case 'p':
                return [
                    Element(
                        tag='p',
                        attributes=dict(active.attributes),
                        children=self.parse_inline(chunk),
                    )
                    for chunk in active.chunks
                ]

            case _:
                children: list[Node] = []
                for idx, chunk in enumerate(active.chunks):
                    if idx > 0:
                        children.append(RawHTMLNode('\n\n'))
                    children.extend(self.parse_inline(chunk))
                resolved_tag = (
                    self._resolve_heading_tag(active.tag)
                    if active.tag.startswith('h') and len(active.tag) == 2
                    else active.tag
                )
                return [
                    Element(
                        tag=resolved_tag,
                        attributes=dict(active.attributes),
                        children=children,
                    )
                ]
