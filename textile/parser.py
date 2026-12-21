from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from textile.ast import (
    Document,
    Element,
    HTMLRenderer,
    HTMLType,
    Node,
    RawHTMLNode,
    TextNode,
    escape_text,
)
from textile.attributes import parse_block_attributes
from textile.glyphs import GlyphTransformer
from textile.inline import (
    RESTRICTED_URL_SCHEMES,
    UNRESTRICTED_URL_SCHEMES,
    InlineParser,
)
from textile.lists import is_list_block, parse_list_block
from textile.notes import (
    NoteListSpec,
    NoteRegistry,
    match_note_def,
    match_notelist,
    resolve_notes_in_ast,
)
from textile.tables import is_table_block, parse_table_block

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
    r'fn\d+',
)

LITE_BLOCK_TAGS: tuple[str, ...] = ('bq', 'bc')

# Non-backtracking, linear-time block header regexes (safe against ReDoS).
# Alignment tokens never use nested quantifiers.
_ALIGN_TOKEN = r'(?:<>|<|>|=|\^|-|~|[()](?! ))'
_ATTR_BLOCK = r'(?:\([^)\n]+\)|\[[^\]\n]+\]|\{[^}\n]+\})'


def _compile_block_re(tags: tuple[str, ...]) -> re.Pattern[str]:
    tag_alt = '|'.join(t if t == r'fn\d+' else re.escape(t) for t in tags)
    return re.compile(
        rf'^(?P<tag>{tag_alt})'
        rf'(?P<atts>(?:{_ALIGN_TOKEN}|{_ATTR_BLOCK})*)'
        rf'\.(?P<ext>\.?)'
        rf'(?::(?P<cite>\S+))?'
        rf' (?P<content>.*)$',
        flags=re.DOTALL,
    )


def _compile_url_ref_re(schemes: frozenset[str]) -> re.Pattern[str]:
    scheme_alt = '|'.join(sorted(schemes))
    return re.compile(
        rf'^\[([^\]]+)\]\s?((?:(?:{scheme_alt})://|/)\S+)\s*$',
    )


_FULL_BLOCK_RE = _compile_block_re(FULL_BLOCK_TAGS)
_LITE_BLOCK_RE = _compile_block_re(LITE_BLOCK_TAGS)
_RESTRICTED_URL_REF_RE = _compile_url_ref_re(RESTRICTED_URL_SCHEMES)
_UNRESTRICTED_URL_REF_RE = _compile_url_ref_re(UNRESTRICTED_URL_SCHEMES)


def normalize_newlines(text: str) -> str:
    """Normalize line endings to LF and strip leading/trailing blank lines."""
    out = text.replace('\r\n', '\n').replace('\r', '\n')
    out = re.sub(r'^[ \t]+$', '', out, flags=re.MULTILINE)
    return out.strip('\n')


@dataclass(slots=True)
class _ActiveExtendedBlock:
    """Tracks an open extended block (e.g. ``p..``, ``bq..``, ``bc..``, ``pre..``)."""

    tag: str
    attributes: dict[str, str]
    cite: str
    chunks: list[str]


class TextileParser:
    """AST-based Textile parser (blocks + inline spans, links, and images)."""

    def __init__(
        self,
        *,
        restricted: bool = False,
        lite: bool = False,
        head_offset: int = 0,
        html_type: HTMLType = 'xhtml',
        rel: str = '',
        max_span_depth: int = 5,
        link_prefix: str = '',
        glyph_definitions: Mapping[str, str] | None = None,
    ) -> None:
        self.restricted = restricted
        self.lite = lite
        self.head_offset = head_offset
        self.html_type = html_type
        self.rel = rel
        self.max_span_depth = max_span_depth
        self.link_prefix = link_prefix
        self.url_refs: dict[str, str] = {}
        self.renderer = HTMLRenderer(html_type=html_type)
        self.inline_parser = InlineParser(
            restricted=restricted,
            rel=rel,
            max_span_depth=max_span_depth,
            url_refs=self.url_refs,
        )
        self.glyph_transformer = GlyphTransformer(
            html_type=html_type,
            glyph_definitions=glyph_definitions,
        )

    def parse(self, text: str) -> str:
        """Parse Textile source and render the resulting AST to HTML."""
        return self.renderer.render(self.parse_to_ast(text))

    def _extract_url_refs(self, text: str) -> str:
        """Extract ``[alias]url`` definitions into ``self.url_refs`` and return remaining text."""
        ref_re = _RESTRICTED_URL_REF_RE if self.restricted else _UNRESTRICTED_URL_REF_RE
        kept_lines: list[str] = []
        for line in text.split('\n'):
            match = ref_re.match(line)
            if match:
                alias, url = match.groups()
                self.url_refs[alias] = url
            else:
                kept_lines.append(line)
        return '\n'.join(kept_lines).strip('\n')

    def parse_to_ast(self, text: str) -> Document:
        """Parse Textile source into a structured :class:`Document` AST."""
        self.url_refs.clear()
        normalized = normalize_newlines(text)
        if not normalized:
            return Document()

        normalized = self._extract_url_refs(normalized)
        if not normalized:
            return Document()

        raw_blocks = re.split(r'\n{2,}', normalized)
        block_re = _LITE_BLOCK_RE if self.lite else _FULL_BLOCK_RE

        nodes: list[Node] = []
        active_ext: _ActiveExtendedBlock | None = None
        ol_starts: dict[int, int] = {}
        registry = NoteRegistry(link_prefix=self.link_prefix)
        notelist_placeholders: dict[int, NoteListSpec] = {}

        for chunk in raw_blocks:
            match = block_re.match(chunk)
            if match:
                if active_ext is not None:
                    nodes.extend(self._finalize_extended(active_ext, registry))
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
                    node = self._build_block(
                        tag,
                        attributes,
                        cite,
                        content,
                        raw_atts=raw_atts,
                        registry=registry,
                    )
                    if node is not None:
                        nodes.append(node)
            elif active_ext is not None:
                active_ext.chunks.append(chunk)
            elif not self.lite and (note_def := match_note_def(chunk)) is not None:
                note_attrs = parse_block_attributes(
                    note_def.group('att') or '',
                    restricted=self.restricted,
                )
                registry.register_note_def(
                    note_def.group('label'),
                    link_mode=note_def.group('link') or '',
                    attrs=note_attrs,
                    content=self.parse_inline(note_def.group('content')),
                )
            elif not self.lite and (
                notelist_spec := match_notelist(chunk, restricted=self.restricted)
            ) is not None:
                placeholder = Element(tag='notelist')
                notelist_placeholders[id(placeholder)] = notelist_spec
                nodes.append(placeholder)
            elif not self.lite and is_table_block(chunk):
                nodes.append(
                    parse_table_block(chunk, self.parse_inline, restricted=self.restricted)
                )
            elif not self.lite and is_list_block(chunk):
                nodes.extend(
                    parse_list_block(
                        chunk,
                        self.parse_inline,
                        restricted=self.restricted,
                        ol_starts=ol_starts,
                    )
                )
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
            nodes.extend(self._finalize_extended(active_ext, registry))

        doc = Document(children=nodes)
        doc = resolve_notes_in_ast(
            doc,
            registry,
            notelist_placeholders,
            restricted=self.restricted,
        )
        transformed = self.glyph_transformer.transform(doc)
        assert isinstance(transformed, Document)
        return transformed

    def parse_inline(self, text: str) -> list[Node]:
        """Parse inline Textile formatting, links, images, and line breaks."""
        return self.inline_parser.parse(text)

    def _resolve_heading_tag(self, tag: str) -> str:
        level = min(int(tag[1]) + self.head_offset, 6)
        return f'h{max(level, 1)}'

    def _build_block(
        self,
        tag: str,
        attributes: dict[str, str],
        cite: str,
        content: str,
        *,
        raw_atts: str = '',
        registry: NoteRegistry | None = None,
    ) -> Node | None:
        if tag.startswith('fn') and registry is not None:
            return registry.build_footnote_block(
                tag[2:],
                raw_atts,
                self.parse_inline(content),
                restricted=self.restricted,
            )

        match tag:
            case '###':
                return None

            case 'notextile':
                return RawHTMLNode(escape_text(content)) if self.restricted else RawHTMLNode(content)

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

    def _finalize_extended(
        self,
        active: _ActiveExtendedBlock,
        registry: NoteRegistry,
    ) -> list[Node]:
        match active.tag:
            case '###':
                return []

            case 'notextile':
                joined = '\n\n'.join(active.chunks)
                return [RawHTMLNode(escape_text(joined)) if self.restricted else RawHTMLNode(joined)]

            case 'pre' | 'bc':
                joined = '\n\n'.join(active.chunks)
                node = self._build_block(
                    active.tag,
                    active.attributes,
                    active.cite,
                    joined,
                    registry=registry,
                )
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
