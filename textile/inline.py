from __future__ import annotations

import re
from urllib.parse import quote, unquote, urlparse, urlsplit, urlunsplit

from textile.ast import Element, Node, RawHTMLNode, TextNode, escape_text
from textile.attributes import parse_block_attributes

RESTRICTED_URL_SCHEMES: frozenset[str] = frozenset({'http', 'https', 'ftp', 'mailto'})
UNRESTRICTED_URL_SCHEMES: frozenset[str] = RESTRICTED_URL_SCHEMES | frozenset({
    'file',
    'tel',
    'callto',
    'sftp',
    'data',
})

# Ordered longest-first so **, __, ?? are checked before *, _
SPAN_MARKERS: tuple[tuple[str, str], ...] = (
    ('**', 'b'),
    ('*', 'strong'),
    ('__', 'i'),
    ('_', 'em'),
    ('??', 'cite'),
    ('-', 'del'),
    ('+', 'ins'),
    ('~', 'sub'),
    ('^', 'sup'),
    ('%', 'span'),
)

_PUNCT_CHARS: frozenset[str] = frozenset('.,"\'?!;:‹›«»„“”‚‘’')
_PRE_BOUNDARY_CHARS: frozenset[str] = _PUNCT_CHARS | frozenset(' \t\n\r>([{')
_TAIL_BOUNDARY_CHARS: frozenset[str] = _PUNCT_CHARS | frozenset(' \t\n\r<)]}')
_URL_TRAILING_PUNCT: frozenset[str] = frozenset('.,;:!?\'")]')

_IMAGE_ALIGN_MAP: dict[str, str] = {
    '<': 'left',
    '>': 'right',
    '=': 'center',
}

_ATTR_TOKEN_RE = re.compile(r'(?:\([^)\n]+\)|\[[^\]\n]+\]|\{[^}\n]+\})+')
_URL_RE = re.compile(r'\S+')
_HTML_COMMENT_RE = re.compile(r'<!--.*?-->', flags=re.DOTALL)
_NOTEXTILE_TAG_RE = re.compile(r'<notextile>(.*?)</notextile>', flags=re.DOTALL | re.IGNORECASE)
_PROTECTED_HTML_TAG_RE = re.compile(
    r'<(code|pre)(?P<attrs>[^>]*)>(?P<body>.*?)</\1>',
    flags=re.DOTALL | re.IGNORECASE,
)
_RAW_HTML_TAG_RE = re.compile(r'</?[a-zA-Z][a-zA-Z0-9-]*(?:\s[^<>]*?)?/?>')


_IPV6_NETLOC_RE = re.compile(
    r'^(?:(?P<user>[^:@]+)(?::(?P<password>[^:@]+))?@)?'
    r'(?P<host>\[[^\]]+\])(?::(?P<port>[0-9]+))?$'
)
_NETLOC_RE = re.compile(
    r'^(?:(?P<user>[^:@]+)(?::(?P<password>[^:@]+))?@)?'
    r'(?P<host>[^:]+)(?::(?P<port>[0-9]+))?$'
)


def encode_url(url: str) -> str:
    """Percent-encode URL path/userinfo components per RFC 3986, preserving IPv6 netlocs."""
    parsed = urlsplit(url)
    user = ''
    password = ''
    host = ''
    port = ''
    if parsed.netloc:
        match = _IPV6_NETLOC_RE.match(parsed.netloc) or _NETLOC_RE.match(parsed.netloc)
        if match:
            user = quote(match.group('user') or '')
            password = quote(match.group('password') or '')
            host = match.group('host') or ''
            port = match.group('port') or ''

    path = '/'.join(quote(unquote(part), b'') for part in parsed.path.split('/'))
    netloc = ''
    if user:
        netloc = f'{user}:{password}@' if password else f'{user}@'
    netloc = f'{netloc}{host}'
    if port:
        netloc = f'{netloc}:{port}'
    return urlunsplit((parsed.scheme, netloc, path, parsed.query, parsed.fragment))


def human_readable_url(url: str) -> str:
    """Return a displayable URL with the leading scheme stripped."""
    if '://' in url:
        return url.split('://', 1)[1]
    if ':' in url:
        return url.split(':', 1)[1]
    return url


def is_safe_url(url: str, *, restricted: bool = False) -> bool:
    """Return True if *url* is relative or uses an allowed URL scheme."""
    parsed = urlparse(url.strip())
    if not parsed.scheme:
        return True
    allowed = RESTRICTED_URL_SCHEMES if restricted else UNRESTRICTED_URL_SCHEMES
    return parsed.scheme.lower() in allowed


def _strip_url_trailing_punct(url: str) -> tuple[str, str]:
    """Split trailing sentence punctuation off an unbracketed URL while keeping balanced parens."""
    trailing = ''
    while url and url[-1] in _URL_TRAILING_PUNCT:
        if url[-1] == ')' and url.count('(') >= url.count(')'):
            break
        trailing = url[-1] + trailing
        url = url[:-1]
    return url, trailing


def _consume_inline_attrs(text: str, pos: int, *, restricted: bool) -> tuple[dict[str, str], int]:
    """Consume contiguous Textile inline attribute groups ``(...)``, ``[...]``, ``{...}``."""
    match = _ATTR_TOKEN_RE.match(text, pos)
    if not match:
        return {}, pos
    raw = match.group(0)
    return parse_block_attributes(raw, restricted=restricted), match.end()


class InlineParser:
    """Linear-time, AST-producing inline Textile parser."""

    def __init__(
        self,
        *,
        restricted: bool = False,
        rel: str = '',
        max_span_depth: int = 5,
        url_refs: dict[str, str] | None = None,
    ) -> None:
        self.restricted = restricted
        self.rel = rel
        self.max_span_depth = max_span_depth
        self.url_refs: dict[str, str] = url_refs if url_refs is not None else {}

    def parse(self, text: str) -> list[Node]:
        """Parse inline Textile markup across lines, converting single newlines to ``<br />``."""
        lines = text.split('\n')
        nodes: list[Node] = []
        for idx, line in enumerate(lines):
            if idx > 0:
                nodes.append(Element(tag='br'))
                nodes.append(RawHTMLNode('\n'))
            if line:
                nodes.extend(self._parse_segment(line, depth=0))
        return nodes

    def _parse_segment(self, text: str, *, depth: int) -> list[Node]:
        """Scan a single text segment in O(n) time and return AST child nodes."""
        nodes: list[Node] = []
        buf: list[str] = []
        dead: set[tuple[str, bool]] = set()
        i = 0
        n = len(text)

        def flush() -> None:
            if buf:
                nodes.append(TextNode(''.join(buf)))
                buf.clear()

        while i < n:
            ch = text[i]

            # 0. Unrestricted raw HTML comments, protected tags, and inline HTML tags
            if ch == '<' and not self.restricted:
                if text[i : i + 4] == '<!--':
                    c_match = _HTML_COMMENT_RE.match(text, i)
                    if c_match:
                        flush()
                        nodes.append(RawHTMLNode(c_match.group(0)))
                        i = c_match.end()
                        continue

                nt_match = _NOTEXTILE_TAG_RE.match(text, i)
                if nt_match:
                    flush()
                    nodes.append(RawHTMLNode(nt_match.group(1)))
                    i = nt_match.end()
                    continue

                prot_match = _PROTECTED_HTML_TAG_RE.match(text, i)
                if prot_match:
                    flush()
                    tag_name = prot_match.group(1)
                    tag_attrs = prot_match.group('attrs')
                    tag_body = escape_text(prot_match.group('body'))
                    nodes.append(RawHTMLNode(f'<{tag_name}{tag_attrs}>{tag_body}</{tag_name}>'))
                    i = prot_match.end()
                    continue

                raw_tag_match = _RAW_HTML_TAG_RE.match(text, i)
                if raw_tag_match:
                    flush()
                    nodes.append(RawHTMLNode(raw_tag_match.group(0)))
                    i = raw_tag_match.end()
                    continue

            # 1. Inline no-textile: ==...==
            if ch == '=' and text[i : i + 2] == '==' and ('notextile', False) not in dead:
                end = text.find('==', i + 2)
                if end != -1:
                    flush()
                    raw = text[i + 2 : end]
                    nodes.append(
                        RawHTMLNode(escape_text(raw)) if self.restricted else RawHTMLNode(raw)
                    )
                    i = end + 2
                    continue
                dead.add(('notextile', False))

            # 2. Inline code: @...@
            if ch == '@' and ('code', False) not in dead and self._is_open_boundary(text, i):
                parsed = self._try_inline_code(text, i)
                if parsed is not None:
                    node, next_i = parsed
                    flush()
                    nodes.append(node)
                    i = next_i
                    continue
                dead.add(('code', False))

            # 3. Bracketed link ["text":url] or bracketed span [*text*]
            if ch == '[':
                if text[i + 1 : i + 2] == '"' and ('link', True) not in dead:
                    parsed = self._try_link(text, i + 1, bracketed=True, depth=depth)
                    if parsed is not None:
                        node, next_i = parsed
                        flush()
                        nodes.append(node)
                        i = next_i
                        continue
                    dead.add(('link', True))

                if depth < self.max_span_depth:
                    parsed_span = self._try_span(text, i + 1, bracketed=True, depth=depth, dead=dead)
                    if parsed_span is not None:
                        node, next_i = parsed_span
                        flush()
                        nodes.append(node)
                        i = next_i
                        continue

            # 4. Unbracketed link: "text":url
            if ch == '"' and ('link', False) not in dead and self._is_open_boundary(text, i):
                parsed = self._try_link(text, i, bracketed=False, depth=depth)
                if parsed is not None:
                    node, next_i = parsed
                    flush()
                    nodes.append(node)
                    i = next_i
                    continue
                if '":' not in text[i + 1 :]:
                    dead.add(('link', False))

            # 5. Image: !url(alt)! or !url!:href
            if ch == '!' and ('image', False) not in dead and self._is_open_boundary(text, i):
                parsed = self._try_image(text, i)
                if parsed is not None:
                    node, next_i = parsed
                    flush()
                    nodes.append(node)
                    i = next_i
                    continue
                dead.add(('image', False))

            # 6. Unbracketed inline spans (*strong*, _em_, ??cite??, etc.)
            if depth < self.max_span_depth and self._is_open_boundary(text, i):
                parsed_span = self._try_span(text, i, bracketed=False, depth=depth, dead=dead)
                if parsed_span is not None:
                    node, next_i = parsed_span
                    flush()
                    nodes.append(node)
                    i = next_i
                    continue

            buf.append(ch)
            i += 1

        flush()
        return nodes

    @staticmethod
    def _is_open_boundary(text: str, pos: int) -> bool:
        return pos == 0 or text[pos - 1] in _PRE_BOUNDARY_CHARS

    @staticmethod
    def _is_close_boundary(text: str, end_pos: int) -> bool:
        return end_pos >= len(text) or text[end_pos] in _TAIL_BOUNDARY_CHARS

    def _try_inline_code(self, text: str, pos: int) -> tuple[Element, int] | None:
        attrs, content_start = _consume_inline_attrs(text, pos + 1, restricted=self.restricted)
        search_from = content_start
        while True:
            close = text.find('@', search_from)
            if close == -1:
                return None
            if close > content_start and self._is_close_boundary(text, close + 1):
                code_text = text[content_start:close]
                return Element(tag='code', attributes=attrs, children=[TextNode(code_text)]), close + 1
            search_from = close + 1

    def _try_link(
        self,
        text: str,
        quote_pos: int,
        *,
        bracketed: bool,
        depth: int,
    ) -> tuple[Element, int] | None:
        attrs, label_start = _consume_inline_attrs(text, quote_pos + 1, restricted=self.restricted)
        close_marker = text.find('"', label_start)
        if (
            close_marker == -1
            or close_marker == label_start
            or text[close_marker + 1 : close_marker + 2] != ':'
        ):
            return None

        label = text[label_start:close_marker]
        url_start = close_marker + 2

        # Extract optional trailing (title) from the link label
        title = ''
        if label.endswith(')') and '(' in label[1:]:
            open_paren = label.rfind('(')
            candidate_title = label[open_paren + 1 : -1]
            if candidate_title:
                title = candidate_title
                label = label[:open_paren].rstrip()

        if bracketed:
            close_bracket = text.find(']', url_start)
            if close_bracket == -1 or close_bracket == url_start:
                return None
            raw_url = text[url_start:close_bracket]
            next_pos = close_bracket + 1
        else:
            url_match = _URL_RE.match(text, url_start)
            if not url_match:
                return None
            raw_url, trailing = _strip_url_trailing_punct(url_match.group(0))
            if not raw_url:
                return None
            next_pos = url_match.end() - len(trailing)

        is_ref = raw_url in self.url_refs
        resolved_url = self.url_refs.get(raw_url, raw_url)
        if not is_safe_url(resolved_url, restricted=self.restricted):
            return None

        encoded_url = resolved_url if is_ref else encode_url(resolved_url)
        link_attrs: dict[str, str] = dict(attrs)
        link_attrs['href'] = encoded_url
        if title:
            link_attrs['title'] = title
        if self.rel:
            link_attrs['rel'] = self.rel

        if label == '$':
            children: list[Node] = [TextNode(human_readable_url(resolved_url))]
        else:
            children = self._parse_segment(label, depth=depth + 1)
        return Element(tag='a', attributes=link_attrs, children=children), next_pos

    def _try_image(self, text: str, pos: int) -> tuple[Element, int] | None:
        close = text.find('!', pos + 1)
        if close == -1 or close == pos + 1:
            return None

        inner_pos = pos + 1
        align = ''
        if text[inner_pos] in _IMAGE_ALIGN_MAP:
            align = _IMAGE_ALIGN_MAP[text[inner_pos]]
            inner_pos += 1

        attrs, src_start = _consume_inline_attrs(text, inner_pos, restricted=self.restricted)
        raw_body = text[src_start:close]
        if not raw_body or raw_body[0].isspace():
            return None

        alt = ''
        src = raw_body
        if raw_body.endswith(')') and '(' in raw_body[1:]:
            open_paren = raw_body.rfind('(')
            alt = raw_body[open_paren + 1 : -1]
            src = raw_body[:open_paren]

        src = self.url_refs.get(src, src)
        if not is_safe_url(src, restricted=self.restricted):
            return None

        img_attrs: dict[str, str] = {}
        if align:
            img_attrs['align'] = align
        img_attrs.update(attrs)
        img_attrs['alt'] = alt
        img_attrs['src'] = src
        if alt:
            img_attrs['title'] = alt

        img_node = Element(tag='img', attributes=img_attrs)
        next_pos = close + 1

        # Optional image link suffix: !img.png!:https://example.com
        if text[next_pos : next_pos + 1] == ':':
            url_match = _URL_RE.match(text, next_pos + 1)
            if url_match:
                raw_href, trailing = _strip_url_trailing_punct(url_match.group(0))
                href = self.url_refs.get(raw_href, raw_href)
                if raw_href and is_safe_url(href, restricted=self.restricted):
                    link_attrs: dict[str, str] = {'href': href}
                    if self.rel:
                        link_attrs['rel'] = self.rel
                    return (
                        Element(tag='a', attributes=link_attrs, children=[img_node]),
                        url_match.end() - len(trailing),
                    )

        return img_node, next_pos

    def _try_span(
        self,
        text: str,
        pos: int,
        *,
        bracketed: bool,
        depth: int,
        dead: set[tuple[str, bool]],
    ) -> tuple[Element, int] | None:
        for marker, html_tag in SPAN_MARKERS:
            mlen = len(marker)
            if text[pos : pos + mlen] != marker:
                continue

            # Prevent single-char * or _ from matching ** or __
            if mlen == 1 and text[pos + 1 : pos + 2] == marker:
                continue

            key = (marker, bracketed)
            if key in dead:
                return None

            after_open = pos + mlen
            attrs, content_start = _consume_inline_attrs(text, after_open, restricted=self.restricted)

            # Optional inline cite URL: ??:https://example.com quote??
            cite = ''
            if text[content_start : content_start + 1] == ':':
                space_idx = text.find(' ', content_start + 1)
                if space_idx != -1 and space_idx > content_start + 1:
                    cite = text[content_start + 1 : space_idx]
                    content_start = space_idx + 1

            # Content must exist and not begin with whitespace or the same marker
            if content_start >= len(text) or text[content_start].isspace():
                return None

            close = self._find_span_closer(text, content_start, marker, bracketed=bracketed)
            if close == -1:
                dead.add(key)
                return None

            content = text[content_start:close]
            next_pos = close + mlen + (1 if bracketed else 0)

            span_attrs: dict[str, str] = dict(attrs)
            if cite:
                span_attrs['cite'] = cite

            children = self._parse_segment(content, depth=depth + 1)
            return Element(tag=html_tag, attributes=span_attrs, children=children), next_pos

        return None

    def _find_span_closer(
        self,
        text: str,
        start: int,
        marker: str,
        *,
        bracketed: bool,
    ) -> int:
        mlen = len(marker)
        search_from = start
        while True:
            idx = text.find(marker, search_from)
            if idx == -1:
                return -1

            # Ensure single-char closer is not part of a doubled marker
            if mlen == 1 and text[idx + 1 : idx + 2] == marker:
                search_from = idx + 2
                continue

            # Content before closer must be non-empty and not end with whitespace
            if idx > start and not text[idx - 1].isspace():
                after_close = idx + mlen
                if bracketed:
                    if text[after_close : after_close + 1] == ']':
                        return idx
                elif self._is_close_boundary(text, after_close):
                    return idx

            search_from = idx + 1
