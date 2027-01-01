from __future__ import annotations

from collections.abc import Mapping

from textile.ast import (
    Document,
    Element,
    Fragment,
    HTMLType,
    Node,
    RawHTMLNode,
    TextNode,
    escape_text,
    escape_text_preserve_entities,
    is_raw_inline_close_html,
)
from textile.regex_strings import pnct_re_s, re, regex_snippets

DEFAULT_GLYPH_DEFINITIONS: dict[str, str] = {
    'quote_single_open': '&#8216;',
    'quote_single_close': '&#8217;',
    'quote_double_open': '&#8220;',
    'quote_double_close': '&#8221;',
    'apostrophe': '&#8217;',
    'prime': '&#8242;',
    'prime_double': '&#8243;',
    'ellipsis': '&#8230;',
    'ampersand': '&amp;',
    'emdash': '&#8212;',
    'endash': '&#8211;',
    'dimension': '&#215;',
    'trademark': '&#8482;',
    'registered': '&#174;',
    'copyright': '&#169;',
    'half': '&#189;',
    'quarter': '&#188;',
    'threequarters': '&#190;',
    'degrees': '&#176;',
    'plusminus': '&#177;',
}

SKIP_GLYPH_TAGS: frozenset[str] = frozenset({'pre', 'code', 'abbr', 'acronym'})

_CUR_RE_S = rf'(?:[{regex_snippets["cur"]}]{regex_snippets["space"]}*)?'
_ACRONYM_RE = re.compile(
    rf'\b([{regex_snippets["abr"]}][{regex_snippets["acr"]}]{{2,}})\b\(([^()\n]*)\)',
    flags=re.UNICODE,
)
# Linear-time 3+ uppercase matcher: operates strictly on AST text segments,
# so no lookahead across HTML tags or attributes is required.
_CAPS_RE = re.compile(
    rf'({regex_snippets["space"]}|^|[>(;-])([{regex_snippets["abr"]}]{{3,}})([{regex_snippets["nab"]}]*)'
    rf'(?={regex_snippets["space"]}|{pnct_re_s}|$)',
    flags=re.UNICODE,
)

_TYPOGRAPHY_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # dimension sign (must run before quotes/apostrophes)
    (
        re.compile(
            rf'([0-9]+[\])]?[\'"]? ?)[x]( ?[\[(]?)(?=[+-]?{_CUR_RE_S}[0-9]*\.?[0-9]+)',
            flags=re.IGNORECASE | re.UNICODE,
        ),
        r'\1{dimension}\2',
    ),
    # apostrophe inside words (e.g. it's)
    (
        re.compile(
            rf"({regex_snippets['wrd']}|\))'({regex_snippets['wrd']})",
            flags=re.UNICODE,
        ),
        r'\1{apostrophe}\2',
    ),
    # abbreviated decade (e.g. '88)
    (
        re.compile(
            rf"({regex_snippets['space']})'(\d+{regex_snippets['wrd']}?)\b(?![.]?[{regex_snippets['wrd']}]*?')",
            flags=re.UNICODE,
        ),
        r'\1{apostrophe}\2',
    ),
    # single opening after opening bracket
    (re.compile(r"([([{])'(?=\S)", flags=re.UNICODE), r'\1{quote_single_open}'),
    # single closing
    (
        re.compile(
            rf"(\S)'(?={regex_snippets['space']}|{pnct_re_s}|$)",
            flags=re.UNICODE,
        ),
        r'\1{quote_single_close}',
    ),
    # remaining single opening
    (re.compile(r"'", flags=re.UNICODE), '{quote_single_open}'),
    # double opening after opening bracket
    (re.compile(r'([([{])"(?=\S)', flags=re.UNICODE), r'\1{quote_double_open}'),
    # double closing
    (
        re.compile(
            rf'(\S)"(?={regex_snippets["space"]}|{pnct_re_s}|$)',
            flags=re.UNICODE,
        ),
        r'\1{quote_double_close}',
    ),
    # remaining double opening
    (re.compile(r'"'), '{quote_double_open}'),
    # ellipsis
    (re.compile(r'([^.]?)\.{3}'), r'\1{ellipsis}'),
    # em dash
    (re.compile(r'(\s?)--(\s?)'), r'\1{emdash}\2'),
    # en dash
    (re.compile(r' - '), ' {endash} '),
    # trademark, registered, copyright
    (
        re.compile(rf'(\b ?|{regex_snippets["space"]}|^)[([]TM[])]', flags=re.IGNORECASE | re.UNICODE),
        r'\1{trademark}',
    ),
    (
        re.compile(rf'(\b ?|{regex_snippets["space"]}|^)[([]R[])]', flags=re.IGNORECASE | re.UNICODE),
        r'\1{registered}',
    ),
    (
        re.compile(rf'(\b ?|{regex_snippets["space"]}|^)[([]C[])]', flags=re.IGNORECASE | re.UNICODE),
        r'\1{copyright}',
    ),
    # fractions, degrees, plus/minus
    (re.compile(r'[([]1\/2[])]'), '{half}'),
    (re.compile(r'[([]1\/4[])]'), '{quarter}'),
    (re.compile(r'[([]3\/4[])]'), '{threequarters}'),
    (re.compile(r'[([]o[])]'), '{degrees}'),
    (re.compile(r'[([]\+\/-[])]'), '{plusminus}'),
)

_LEADING_APOSTROPHE_RE = re.compile(
    rf"^'(?={regex_snippets['wrd']})",
    flags=re.UNICODE,
)
_LEADING_CLOSE_SINGLE_RE = re.compile(
    rf"^'(?={regex_snippets['space']}|{pnct_re_s}|$)",
    flags=re.UNICODE,
)
_LEADING_CLOSE_DOUBLE_RE = re.compile(
    rf'^"(?={regex_snippets["space"]}|{pnct_re_s}|$)',
    flags=re.UNICODE,
)


class GlyphTransformer:
    """AST pass that applies Textile typographic glyphs, acronyms, and caps spans."""

    def __init__(
        self,
        *,
        html_type: HTMLType = 'xhtml',
        restricted: bool = False,
        glyph_definitions: Mapping[str, str] | None = None,
    ) -> None:
        self.html_type = html_type
        self.restricted = restricted
        defs = dict(DEFAULT_GLYPH_DEFINITIONS)
        if glyph_definitions:
            defs.update(glyph_definitions)
        self.glyph_definitions = defs
        self._replacers: list[tuple[re.Pattern[str], str]] = [
            (pattern, template.format(**defs))
            for pattern, template in _TYPOGRAPHY_PATTERNS
        ]

    def transform(self, node: Node) -> Node:
        """Return a transformed AST with typographic glyphs applied to eligible text nodes."""
        match node:
            case Document(children=children, separators=separators):
                return Document(
                    children=self._transform_children(children),
                    separators=separators,
                )

            case Fragment(children=children):
                return Fragment(children=self._transform_children(children))

            case Element(tag=tag, attributes=attributes, children=children):
                if tag in SKIP_GLYPH_TAGS:
                    return node
                return Element(
                    tag=tag,
                    attributes=dict(attributes),
                    children=self._transform_children(children),
                )

            case TextNode():
                transformed = self._transform_text(node.text, preceded_by_inline=False)
                if len(transformed) == 1:
                    return transformed[0]
                return Element(tag='span', children=transformed)

            case _:
                return node

    def _transform_children(self, children: list[Node]) -> list[Node]:
        result: list[Node] = []
        prev_was_inline_elem = False

        for child in children:
            if isinstance(child, TextNode):
                result.extend(
                    self._transform_text(child.text, preceded_by_inline=prev_was_inline_elem)
                )
                prev_was_inline_elem = False
            elif isinstance(child, Element):
                result.append(self.transform(child))
                prev_was_inline_elem = child.tag != 'br'
            elif isinstance(child, Fragment):
                result.append(self.transform(child))
                prev_was_inline_elem = False
            else:
                result.append(child)
                assert isinstance(child, RawHTMLNode)
                prev_was_inline_elem = is_raw_inline_close_html(child.html)

        return result

    def _apply_typography(self, text: str, *, preceded_by_inline: bool) -> str:
        out = text
        if preceded_by_inline:
            out = _LEADING_APOSTROPHE_RE.sub(self.glyph_definitions['apostrophe'], out)
            out = _LEADING_CLOSE_SINGLE_RE.sub(self.glyph_definitions['quote_single_close'], out)
            out = _LEADING_CLOSE_DOUBLE_RE.sub(self.glyph_definitions['quote_double_close'], out)
        for pattern, replacement in self._replacers:
            out = pattern.sub(replacement, out)
        return out

    def _transform_text(self, text: str, *, preceded_by_inline: bool) -> list[Node]:
        nodes: list[Node] = []
        abbr_tag = 'abbr' if self.html_type == 'html5' else 'acronym'
        pos = 0
        first_piece = True

        for match in _ACRONYM_RE.finditer(text):
            if match.start() > pos:
                nodes.extend(
                    self._transform_plain_segment(
                        text[pos : match.start()],
                        preceded_by_inline=preceded_by_inline and first_piece,
                    )
                )
                first_piece = False

            acronym, raw_title = match.groups()
            styled_title = self._apply_typography(raw_title, preceded_by_inline=False)
            nodes.append(
                Element(
                    tag=abbr_tag,
                    attributes={'title': styled_title},
                    children=[
                        Element(
                            tag='span',
                            attributes={'class': 'caps'},
                            children=[TextNode(acronym)],
                        )
                    ],
                )
            )
            pos = match.end()
            first_piece = False

        if pos < len(text):
            nodes.extend(
                self._transform_plain_segment(
                    text[pos:],
                    preceded_by_inline=preceded_by_inline and first_piece,
                )
            )

        return nodes

    def _transform_plain_segment(self, segment: str, *, preceded_by_inline: bool) -> list[Node]:
        escaped = (
            escape_text(segment)
            if self.restricted
            else escape_text_preserve_entities(segment)
        )
        styled = self._apply_typography(escaped, preceded_by_inline=preceded_by_inline)

        nodes: list[Node] = []
        pos = 0
        for match in _CAPS_RE.finditer(styled):
            prefix, caps_word, suffix = match.groups()
            before = styled[pos : match.start()] + prefix
            if before:
                nodes.append(RawHTMLNode(before))
            nodes.append(
                Element(
                    tag='span',
                    attributes={'class': 'caps'},
                    children=[TextNode(caps_word)],
                )
            )
            if suffix:
                nodes.append(RawHTMLNode(suffix))
            pos = match.end()

        if pos == 0 and styled == escape_text(segment):
            return [TextNode(segment)]

        tail = styled[pos:]
        if tail:
            nodes.append(RawHTMLNode(tail))
        return nodes
