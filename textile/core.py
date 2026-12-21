from __future__ import annotations

import uuid
from urllib.parse import urlparse

from textile.ast import Document, HTMLType
from textile.glyphs import DEFAULT_GLYPH_DEFINITIONS
from textile.inline import (
    RESTRICTED_URL_SCHEMES,
    UNRESTRICTED_URL_SCHEMES,
    encode_url,
    is_safe_url,
)
from textile.parser import TextileParser


class Textile:
    """High-level Textile processor backed by the AST parser and HTML renderer."""

    restricted_url_schemes: tuple[str, ...] = tuple(sorted(RESTRICTED_URL_SCHEMES))
    unrestricted_url_schemes: tuple[str, ...] = tuple(sorted(UNRESTRICTED_URL_SCHEMES))
    glyph_definitions: dict[str, str] = dict(DEFAULT_GLYPH_DEFINITIONS)

    def __init__(
        self,
        restricted: bool = False,
        lite: bool = False,
        noimage: bool = False,
        get_sizes: bool = False,
        html_type: HTMLType = 'xhtml',
        rel: str = '',
        block_tags: bool = True,
        head_offset: int = 0,
        max_span_depth: int = 5,
    ) -> None:
        self.restricted = restricted
        self.lite = lite
        self.noimage = noimage
        self.get_sizes = get_sizes
        self.html_type = html_type
        self.rel = rel
        self.block_tags = block_tags
        self.head_offset = head_offset
        self.max_span_depth = max_span_depth
        self.uid = uuid.uuid4().hex
        self.linkPrefix = f'{self.uid}-'

    def _build_parser(self, *, rel: str | None = None) -> TextileParser:
        effective_rel = self.rel if rel is None else rel
        return TextileParser(
            restricted=self.restricted,
            lite=self.lite,
            noimage=self.noimage,
            get_sizes=self.get_sizes,
            block_tags=self.block_tags,
            head_offset=self.head_offset,
            html_type=self.html_type,
            rel=effective_rel,
            max_span_depth=self.max_span_depth,
            link_prefix=self.linkPrefix,
            glyph_definitions=self.glyph_definitions,
        )

    def parse_to_ast(self, text: str, rel: str | None = None) -> Document:
        """Parse Textile *text* into a structured :class:`Document` AST."""
        return self._build_parser(rel=rel).parse_to_ast(text)

    def parse(self, text: str, rel: str | None = None, sanitize: bool = False) -> str:
        """Parse Textile *text* and return rendered HTML."""
        if text.strip() == '':
            return text
        return self._build_parser(rel=rel).parse(text, sanitize=sanitize)

    @staticmethod
    def encode_url(url: str) -> str:
        """Percent-encode a URL according to RFC 3986."""
        return encode_url(url)

    def relURL(self, url: str) -> str:
        """Return *url* if its scheme is permitted in the current mode, else ``'#'``."""
        scheme = urlparse(url).scheme
        if scheme and not is_safe_url(url, restricted=self.restricted):
            return '#'
        return url


def textile(text: str, html_type: HTMLType = 'xhtml') -> str:
    """Apply Textile to *text* and return HTML.

    Parameters
    ----------
    text:
        Textile markup input.
    html_type:
        ``'xhtml'`` or ``'html5'`` output mode (default: ``'xhtml'``).
    """
    return Textile(html_type=html_type).parse(text)


def textile_restricted(
    text: str,
    lite: bool = True,
    noimage: bool = True,
    html_type: HTMLType = 'xhtml',
) -> str:
    """Apply Textile to untrusted *text* with safety restrictions enabled.

    Raw HTML is escaped, inline ``style`` attributes are stripped, unsafe URL
    schemes are rejected, and ``rel="nofollow"`` is added to links.
    """
    return Textile(
        restricted=True,
        lite=lite,
        noimage=noimage,
        html_type=html_type,
        rel='nofollow',
    ).parse(text)
