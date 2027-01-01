from __future__ import annotations

import re
from urllib.parse import quote, unquote, urlparse, urlsplit, urlunsplit

from textile.ast import Element, HTMLType, Node, RawHTMLNode, TextNode, escape_text
from textile.attributes import parse_block_attributes
from textile.utils import getimagesize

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
_TAIL_BOUNDARY_CHARS: frozenset[str] = _PUNCT_CHARS | frozenset(' \t\n\r<[)]}')
_URL_TRAILING_PUNCT: frozenset[str] = frozenset('.,;:!?\'")]')
_CLOSING_HTML_TAG_SUFFIX_RE = re.compile(r'^(?P<url>.*)(?P<tag></[a-zA-Z]+)$')
_IPV6_HOST_RE = re.compile(r'^[a-zA-Z][a-zA-Z0-9+.-]*://(?:[^@/\s]+@)?\[[0-9a-fA-F:.]+\]$')

_IMAGE_ALIGN_MAP: dict[str, str] = {
    '<': 'left',
    '>': 'right',
    '=': 'center',
}

_ATTR_TOKEN_RE = re.compile(r'(?:\([^()\n]+\)|\[[^\[\]\n]+\]|\{[^{}\n]+\})+')
_URL_RE = re.compile(r'\S+')
_NOTEXTILE_TAG_RE = re.compile(r'<notextile>(.*?)</notextile>', flags=re.DOTALL | re.IGNORECASE)
_PROTECTED_HTML_TAG_RE = re.compile(
    r'<(code|pre)(?P<attrs>[^<>]*)>(?P<body>.*?)</\1>',
    flags=re.DOTALL | re.IGNORECASE,
)
_RAW_HTML_TAG_RE = re.compile(r'</?[a-zA-Z][a-zA-Z0-9-]*(?:\s[^<>]*?)?/?>')
_BR_TAG_RE = re.compile(r'^<br\s*/?>$', flags=re.IGNORECASE)


def _maybe_append_br(nodes: list[Node], next_line: str) -> None:
    """Append a ``<br>`` node before a newline unless suppressed.

    Matches php-textile / 4.0.8: no ``<br>`` is inserted when *next_line* is empty
    or starts with whitespace, or when the preceding line already ended with an
    explicit ``<br>`` tag (ignoring trailing horizontal whitespace).
    """
    if not next_line or next_line[0].isspace():
        return
    if nodes and isinstance(nodes[-1], Element) and nodes[-1].tag == 'br':
        return
    if (
        len(nodes) >= 3
        and isinstance(nodes[-1], TextNode)
        and not nodes[-1].text.strip(' \t')
        and isinstance(nodes[-2], RawHTMLNode)
        and nodes[-2].html == '\n'
        and isinstance(nodes[-3], Element)
        and nodes[-3].tag == 'br'
    ):
        del nodes[-2:]
        return
    nodes.append(Element(tag='br'))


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
        if url[-1] == ']' and url.count('[') >= url.count(']'):
            break
        trailing = url[-1] + trailing
        url = url[:-1]
    return url, trailing


def _clean_unbracketed_url(raw_token: str) -> tuple[str, str, int]:
    """Extract ``(clean_url, suffix_html, consumed_len)`` from an unbracketed URL token.

    Aligns bracket popping and trailing ``>`` / closing-tag behavior with upstream php-textile.
    """
    url = raw_token
    trailing_len = 0
    suffix_html = ''

    # Handle trailing `>` or `</tag>` at end of URL token
    if url.endswith('>'):
        inner = url[:-1]
        tag_match = _CLOSING_HTML_TAG_SUFFIX_RE.match(inner)
        if tag_match:
            url = tag_match.group('url')
            suffix_html = f"{tag_match.group('tag')}>"
        else:
            url = inner

    # Pop trailing after `]` unless `]` is followed by `=` or is inside an IPv6 literal
    if ']' in url:
        rbracket = url.rfind(']')
        after = url[rbracket + 1 :]
        before_incl = url[: rbracket + 1]
        if _IPV6_HOST_RE.match(before_incl):
            if after:
                trailing_len += len(after)
                url = before_incl
        elif not after.startswith('='):
            trailing_len += len(after)
            url = url[:rbracket]
            return url, suffix_html, len(raw_token) - trailing_len

    url, punct = _strip_url_trailing_punct(url)
    trailing_len += len(punct)
    consumed = len(raw_token) - trailing_len
    return url, suffix_html, consumed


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
        noimage: bool = False,
        get_sizes: bool = False,
        html_type: HTMLType = 'xhtml',
        rel: str = '',
        max_span_depth: int = 5,
        url_refs: dict[str, str] | None = None,
    ) -> None:
        self.restricted = restricted
        self.noimage = noimage
        self.get_sizes = get_sizes
        self.html_type = html_type
        self.rel = rel
        self.max_span_depth = max_span_depth
        self.url_refs: dict[str, str] = url_refs if url_refs is not None else {}

    def parse(self, text: str, *, line_breaks: bool | set[int] = True) -> list[Node]:
        """Parse inline Textile markup across lines.

        Single newlines become ``<br />`` unless ``line_breaks`` is false, or
        only at the given 0-based line indexes when ``line_breaks`` is a set.
        """
        lines = text.split('\n')
        nodes: list[Node] = []
        for idx, line in enumerate(lines):
            if idx > 0:
                want_br = line_breaks if isinstance(line_breaks, bool) else (idx - 1 in line_breaks)
                if want_br:
                    _maybe_append_br(nodes, line)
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
                if text[i : i + 4] == '<!--' and ('comment', False) not in dead:
                    end = text.find('-->', i + 4)
                    if end != -1:
                        flush()
                        nodes.append(RawHTMLNode(text[i : end + 3]))
                        i = end + 3
                        continue
                    dead.add(('comment', False))

                if (
                    text[i : i + 11].lower() == '<notextile>'
                    and ('notextile_tag', False) not in dead
                ):
                    nt_match = _NOTEXTILE_TAG_RE.match(text, i)
                    if nt_match:
                        flush()
                        nodes.append(RawHTMLNode(nt_match.group(1)))
                        i = nt_match.end()
                        continue
                    dead.add(('notextile_tag', False))

                if (
                    text[i : i + 5].lower() in ('<code', '<pre>', '<pre ')
                    and ('protected_tag', False) not in dead
                ):
                    prot_match = _PROTECTED_HTML_TAG_RE.match(text, i)
                    if prot_match:
                        flush()
                        tag_name = prot_match.group(1)
                        tag_attrs = prot_match.group('attrs')
                        tag_body = (
                            escape_text(prot_match.group('body'))
                            .replace("'", '&#39;')
                            .replace('"', '&quot;')
                        )
                        nodes.append(RawHTMLNode(f'<{tag_name}{tag_attrs}>{tag_body}</{tag_name}>'))
                        i = prot_match.end()
                        continue
                    dead.add(('protected_tag', False))

                raw_tag_match = _RAW_HTML_TAG_RE.match(text, i)
                if raw_tag_match:
                    flush()
                    raw_tag = raw_tag_match.group(0)
                    next_i = raw_tag_match.end()
                    if _BR_TAG_RE.match(raw_tag):
                        nodes.append(Element(tag='br'))
                        if next_i < n:
                            nodes.append(RawHTMLNode('\n'))
                    else:
                        nodes.append(RawHTMLNode(raw_tag))
                    i = next_i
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

            # 3. Bracketed link ["text":url], bracketed image [!url!], or bracketed span [*text*]
            if ch == '[':
                if text[i + 1 : i + 2] == '"' and ('link', True) not in dead:
                    parsed = self._try_link(text, i + 1, bracketed=True, depth=depth)
                    if parsed is not None:
                        link_nodes, next_i = parsed
                        flush()
                        nodes.extend(link_nodes)
                        i = next_i
                        continue
                    dead.add(('link', True))

                if (
                    not self.noimage
                    and text[i + 1 : i + 2] == '!'
                    and ('image', True) not in dead
                ):
                    parsed = self._try_image(text, i + 1, bracketed=True)
                    if parsed is not None:
                        node, next_i = parsed
                        flush()
                        nodes.append(node)
                        i = next_i
                        continue
                    dead.add(('image', True))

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
                    link_nodes, next_i = parsed
                    flush()
                    nodes.extend(link_nodes)
                    i = next_i
                    continue
                if '":' not in text[i + 1 :]:
                    dead.add(('link', False))

            # 5. Image: !url(alt)! or !url!:href
            if (
                not self.noimage
                and ch == '!'
                and ('image', False) not in dead
                and self._is_open_boundary(text, i)
            ):
                parsed = self._try_image(text, i, bracketed=False)
                if parsed is not None:
                    node, next_i = parsed
                    flush()
                    nodes.append(node)
                    i = next_i
                    continue
                if text.find('!', i + 1) == -1:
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
            if (close > content_start or (close == pos + 1 and not attrs)) and self._is_close_boundary(
                text, close + 1
            ):
                code_text = text[content_start:close]
                if not code_text:
                    return Element(tag='code', attributes=attrs), close + 1
                escaped = escape_text(code_text).replace("'", '&#39;').replace('"', '&quot;')
                return Element(tag='code', attributes=attrs, children=[RawHTMLNode(escaped)]), close + 1
            search_from = close + 1

    def _try_link(
        self,
        text: str,
        quote_pos: int,
        *,
        bracketed: bool,
        depth: int,
    ) -> tuple[list[Node], int] | None:
        attrs, label_start = _consume_inline_attrs(text, quote_pos + 1, restricted=self.restricted)
        # Support quoted text inside link labels (e.g. `""quoted text"":url`)
        if text[label_start : label_start + 1] == '"':
            nested_close = text.find('"":', label_start + 1)
            if nested_close != -1:
                close_marker = nested_close + 1
            else:
                return None
        else:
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

        suffix_html = ''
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
            raw_url, suffix_html, consumed = _clean_unbracketed_url(url_match.group(0))
            if not raw_url:
                return None
            next_pos = url_start + consumed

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

        out_nodes: list[Node] = [Element(tag='a', attributes=link_attrs, children=children)]
        if suffix_html:
            out_nodes.append(
                RawHTMLNode(escape_text(suffix_html))
                if self.restricted
                else RawHTMLNode(suffix_html)
            )
        return out_nodes, next_pos

    def _try_image(self, text: str, pos: int, *, bracketed: bool = False) -> tuple[Element, int] | None:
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
            src = raw_body[:open_paren].rstrip()

        # A source never contains whitespace, so `!` in prose does not start an image
        if any(ch.isspace() for ch in src):
            return None

        src = self.url_refs.get(src, src)
        if not is_safe_url(src, restricted=self.restricted):
            return None

        img_attrs: dict[str, str] = {}
        if align:
            if self.html_type == 'html5':
                existing_cls = attrs.get('class', '')
                align_cls = f'align-{align}'
                attrs = dict(attrs)
                attrs['class'] = f'{existing_cls} {align_cls}'.strip()
            else:
                img_attrs['align'] = align
        img_attrs.update(attrs)
        img_attrs['alt'] = alt
        img_attrs['src'] = src
        if alt:
            img_attrs['title'] = alt
        if self.get_sizes:
            size = getimagesize(src)
            if size:
                img_attrs['width'] = str(size[0])
                img_attrs['height'] = str(size[1])

        img_node = Element(tag='img', attributes=img_attrs)
        next_pos = close + 1

        # Optional image link suffix: !img.png!:https://example.com
        if text[next_pos : next_pos + 1] == ':':
            if bracketed:
                end_bracket = text.find(']', next_pos + 1)
                if end_bracket == -1:
                    return None
                raw_href = text[next_pos + 1 : end_bracket]
                href = self.url_refs.get(raw_href, raw_href)
                if raw_href and is_safe_url(href, restricted=self.restricted):
                    link_attrs: dict[str, str] = {'href': href}
                    if self.rel:
                        link_attrs['rel'] = self.rel
                    return Element(tag='a', attributes=link_attrs, children=[img_node]), end_bracket + 1
                return None

            url_match = _URL_RE.match(text, next_pos + 1)
            if url_match:
                raw_href, trailing = _strip_url_trailing_punct(url_match.group(0))
                href = self.url_refs.get(raw_href, raw_href)
                if raw_href and is_safe_url(href, restricted=self.restricted):
                    link_attrs = {'href': href}
                    if self.rel:
                        link_attrs['rel'] = self.rel
                    return (
                        Element(tag='a', attributes=link_attrs, children=[img_node]),
                        url_match.end() - len(trailing),
                    )

        if bracketed:
            if text[next_pos : next_pos + 1] != ']':
                return None
            return img_node, next_pos + 1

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

            # Content must exist and not begin with whitespace or the same marker character
            if (
                content_start >= len(text)
                or text[content_start].isspace()
                or text[content_start] == marker[0]
            ):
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
