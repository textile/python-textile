from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from nh3 import clean as nh3_clean

from textile.ast import (
    Document,
    Element,
    Fragment,
    HTMLRenderer,
    HTMLType,
    Node,
    RawHTMLNode,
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

LITE_BLOCK_TAGS: tuple[str, ...] = ('bq', 'bc', 'p')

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


# Compiled block-level matchers (used by TextileParser.parse_to_ast)
_FULL_BLOCK_RE = _compile_block_re(FULL_BLOCK_TAGS)
_LITE_BLOCK_RE = _compile_block_re(LITE_BLOCK_TAGS)
_RESTRICTED_URL_REF_RE = _compile_url_ref_re(RESTRICTED_URL_SCHEMES)
_UNRESTRICTED_URL_REF_RE = _compile_url_ref_re(UNRESTRICTED_URL_SCHEMES)
# Standalone raw HTML blocks allowed verbatim in unrestricted mode
_RAW_PRE_OPEN_RE = re.compile(r'^<pre(?:\s[^>]*)?>', flags=re.IGNORECASE)
_RAW_PRE_CLOSE_RE = re.compile(r'</pre>', flags=re.IGNORECASE)
_RAW_PRE_BLOCK_RE = re.compile(r'^<pre(?P<attrs>[^>]*)>(?P<body>.*)</pre>$', flags=re.DOTALL | re.IGNORECASE)
_RAW_CODE_INNER_RE = re.compile(r'(<code[^>]*>)(.*?)(</code>)', flags=re.DOTALL | re.IGNORECASE)
_RAW_COMMENT_BLOCK_RE = re.compile(r'^<!--.*?-->$', flags=re.DOTALL)
_RAW_HTML_BLOCK_RE = re.compile(
    r'^<(p|blockquote|div|form|table|ul|ol|dl|h[1-6])(?:\s[^>]*)?>.*</\1>$',
    flags=re.DOTALL | re.IGNORECASE,
)
_RAW_HTML_TAG_LINE_RE = re.compile(
    r'^</?(?:div|section|article|aside|header|footer|nav|main|figure|figcaption|blockquote|form|table|hr)(?:\s[^<>]*)?/?>\s*$',
    flags=re.IGNORECASE,
)
# Raw `<p>` and heading tags: only newlines between such a pair become `<br />` in a raw HTML block
_RAW_BR_TAG_RE = re.compile(r'<(/?)(p|h[1-6])(?:\s[^<>]*)?>', flags=re.IGNORECASE)


def _escape_pre_text(text: str) -> str:
    return escape_text(text).replace("'", '&#39;').replace('"', '&quot;')


def _escape_raw_pre_body(body: str) -> str:
    """Escape HTML inside a raw ``<pre>`` block while preserving nested ``<code>`` tags."""
    out: list[str] = []
    pos = 0
    for m in _RAW_CODE_INNER_RE.finditer(body):
        if m.start() > pos:
            out.append(_escape_pre_text(body[pos : m.start()]))
        out.append(m.group(1))
        out.append(_escape_pre_text(m.group(2)))
        out.append(m.group(3))
        pos = m.end()
    if pos < len(body):
        out.append(_escape_pre_text(body[pos:]))
    return ''.join(out)


def _raw_html_br_lines(chunk: str) -> set[int]:
    """Return the indexes of the newlines that sit inside a raw ``<p>`` or heading element."""
    found: set[int] = set()
    opened: dict[str, int] = {}
    line = pos = 0
    for m in _RAW_BR_TAG_RE.finditer(chunk):
        line += chunk.count('\n', pos, m.end())
        pos = m.end()
        name = m.group(2).lower()
        if not m.group(1):
            opened.setdefault(name, line)
        elif name in opened:
            found.update(range(opened.pop(name), line))
    return found


def normalize_newlines(text: str) -> str:
    """Normalize line endings to LF and strip leading/trailing blank lines."""
    out = text.replace('\r\n', '\n').replace('\r', '\n')
    out = re.sub(r'^[ \t]*\n', '\n', out, flags=re.MULTILINE)
    return out.strip('\n')


@dataclass(slots=True)
class _ActiveExtendedBlock:
    """Tracks an open extended block (e.g. ``p..``, ``bq..``, ``bc..``, ``pre..``)."""

    tag: str
    attributes: dict[str, str]
    cite: str
    chunks: list[str]
    separators: list[str]


class TextileParser:
    """AST-based Textile parser (blocks + inline spans, links, and images)."""

    def __init__(
        self,
        *,
        restricted: bool = False,
        lite: bool = False,
        noimage: bool = False,
        get_sizes: bool = False,
        block_tags: bool = True,
        head_offset: int = 0,
        html_type: HTMLType = 'xhtml',
        rel: str = '',
        max_span_depth: int = 5,
        link_prefix: str = '',
        glyph_definitions: Mapping[str, str] | None = None,
    ) -> None:
        self.restricted = restricted
        self.lite = lite
        self.noimage = noimage
        self.get_sizes = get_sizes
        self.block_tags = block_tags
        self.head_offset = head_offset
        self.html_type = html_type
        self.rel = rel
        self.max_span_depth = max_span_depth
        self.link_prefix = link_prefix
        self.url_refs: dict[str, str] = {}
        self.renderer = HTMLRenderer(
            html_type=html_type,
            sort_attributes=True,
        )
        self.inline_parser = InlineParser(
            restricted=restricted,
            noimage=noimage,
            get_sizes=get_sizes,
            html_type=html_type,
            rel=rel,
            max_span_depth=max_span_depth,
            url_refs=self.url_refs,
        )
        self.glyph_transformer = GlyphTransformer(
            html_type=html_type,
            restricted=restricted,
            glyph_definitions=glyph_definitions,
        )

    def parse(self, text: str, *, sanitize: bool = False) -> str:
        """Parse Textile source and render the resulting AST to HTML."""
        html = self.renderer.render(self.parse_to_ast(text))
        if sanitize:
            html = nh3_clean(html)
            br_tag = '<br />\n' if self.html_type == 'xhtml' else '<br>\n'
            html = re.sub(r'<br\s*/?>(?!\n)', br_tag, html)
        return html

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
        # Normalize line endings and extract standalone `[alias]url` definitions first
        self.url_refs.clear()
        normalized = normalize_newlines(text)
        if not normalized.strip():
            return Document()

        normalized = self._extract_url_refs(normalized)
        if not normalized:
            return Document()

        # Inline-only mode (`block_tags=False`): skip block parsing and return inline nodes directly
        if not self.block_tags:
            registry = NoteRegistry(link_prefix=self.link_prefix)
            inline_nodes = self.parse_inline(normalized)
            wrapper = Element(tag='p', children=inline_nodes)
            doc = resolve_notes_in_ast(
                Document(children=[wrapper]),
                registry,
                {},
                restricted=self.restricted,
            )
            transformed = self.glyph_transformer.transform(doc)
            assert isinstance(transformed, Document)
            first = transformed.children[0]
            assert isinstance(first, Element)
            seps = [''] * (len(first.children) - 1) if len(first.children) > 1 else None
            return Document(children=first.children, separators=seps)

        # Split the document on blank lines (`\n\n+`), keeping the separators so
        # multi-blank-line spacing between blocks (and inside extended blocks) is preserved
        parts = re.split(r'(\n{2,})', normalized)
        block_re = _LITE_BLOCK_RE if self.lite else _FULL_BLOCK_RE

        nodes: list[Node] = []
        separators: list[str] = []
        pending_sep: str | None = None
        active_ext: _ActiveExtendedBlock | None = None
        ol_starts: dict[int, int] = {}
        registry = NoteRegistry(link_prefix=self.link_prefix)
        notelist_placeholders: dict[int, NoteListSpec] = {}

        def append_nodes(
            new_nodes: list[Node],
            inner_separators: list[str] | None = None,
        ) -> None:
            nonlocal pending_sep
            for idx, item in enumerate(new_nodes):
                if nodes:
                    if idx > 0 and inner_separators and idx - 1 < len(inner_separators):
                        separators.append(inner_separators[idx - 1])
                    else:
                        separators.append(pending_sep if pending_sep is not None else '\n\n')
                    pending_sep = None
                nodes.append(item)

        def parse_cell_lists(cell_content: str) -> list[Node]:
            stripped = cell_content.lstrip()
            if not stripped or not is_list_block(stripped):
                return []
            return parse_list_block(
                stripped,
                self.parse_inline,
                restricted=self.restricted,
                ol_starts=ol_starts,
            )

        index = 0
        while index < len(parts):
            start = index
            piece = parts[start]
            index += 1
            # 0. Blank-line separator between chunks (retained for output spacing)
            if not piece.strip():
                if active_ext is not None:
                    active_ext.separators.append(piece)
                else:
                    pending_sep = piece
                continue

            chunk = piece
            # A standalone <pre> can span blank lines. Stop at the next opener
            # so an unclosed block cannot absorb a later one or rescan the tail.
            if not self.restricted and active_ext is None and _RAW_PRE_OPEN_RE.match(piece):
                for end in range(start, len(parts), 2):
                    if end > start and _RAW_PRE_OPEN_RE.match(parts[end]):
                        break
                    if closing := _RAW_PRE_CLOSE_RE.search(parts[end]):
                        if closing.end() == len(parts[end]):
                            chunk = ''.join(parts[start : end + 1])
                            index = end + 1
                        break

            # 1. Explicit Textile block tag: `p.`, `h1.`–`h6.`, `bq.`, `bc.`, `pre.`,
            #    `notextile.`, `###.`, `fnN.`, or extended `..` variants (e.g. `p..`, `bc..`)
            match = block_re.match(chunk)
            if match:
                if active_ext is not None:
                    ext_nodes, ext_seps = self._finalize_extended(active_ext, registry)
                    append_nodes(ext_nodes, ext_seps)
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
                        separators=[],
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
                        append_nodes([node])

            # 2. Continuation chunk belonging to an open extended (`..`) block
            elif active_ext is not None:
                active_ext.chunks.append(chunk)

            # 3. Raw HTML blocks in unrestricted mode (`<pre>`, `<!-- ... -->`, `<p>`/`<div>`/etc.)
            elif not self.restricted and (pre_match := _RAW_PRE_BLOCK_RE.match(chunk)) is not None:
                pre_attrs = pre_match.group('attrs')
                pre_body = _escape_raw_pre_body(pre_match.group('body'))
                append_nodes([RawHTMLNode(f'<pre{pre_attrs}>{pre_body}</pre>')])
            elif not self.restricted and _RAW_COMMENT_BLOCK_RE.match(chunk):
                append_nodes([RawHTMLNode(chunk)])
            elif not self.restricted and (
                _RAW_HTML_BLOCK_RE.match(chunk) or _RAW_HTML_TAG_LINE_RE.match(chunk)
            ):
                raw_nodes = self._parse_raw_html_block(chunk)
                rendered_raw = ''.join(self.renderer.render(n) for n in raw_nodes)
                append_nodes([RawHTMLNode(rendered_raw)])

            # 4. Auto-numbered note definitions (`note#label. text`), consumed silently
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
                pending_sep = None

            # 5. Note list placeholder (`notelist.`), expanded after all inline refs are numbered
            elif not self.lite and (
                notelist_spec := match_notelist(chunk, restricted=self.restricted)
            ) is not None:
                placeholder = Element(tag='notelist')
                notelist_placeholders[id(placeholder)] = notelist_spec
                append_nodes([placeholder])

            # 6. Textile tables (`table.` or `|...|`)
            elif not self.lite and is_table_block(chunk):
                append_nodes([
                    parse_table_block(
                        chunk,
                        self.parse_inline,
                        restricted=self.restricted,
                        parse_cell_lists=parse_cell_lists,
                    )
                ])

            # 7. Textile lists (`*`, `#`, `;`, `:`, or RedCloth `- term := def`)
            elif not self.lite and is_list_block(chunk):
                append_nodes(
                    parse_list_block(
                        chunk,
                        self.parse_inline,
                        restricted=self.restricted,
                        ol_starts=ol_starts,
                    )
                )

            # 8. Leading-space block: no `<p>` and no `<br />`. Inline markup still applies,
            #    but an indented raw HTML block passes through unchanged.
            elif chunk.startswith(' '):
                if not self.restricted and chunk.lstrip().startswith('<'):
                    append_nodes([RawHTMLNode(chunk)])
                else:
                    inline_nodes = self.inline_parser.parse(chunk, line_breaks=False)
                    append_nodes([Fragment(children=inline_nodes)])

            # 9. Default fallback: plain paragraph `<p>` (checking for an embedded list)
            else:
                para_nodes, para_seps = self._parse_paragraph_or_embedded_list(chunk, ol_starts)
                append_nodes(para_nodes, para_seps)

        # Close any extended (`..`) block that stayed open through end-of-document
        if active_ext is not None:
            ext_nodes, ext_seps = self._finalize_extended(active_ext, registry)
            append_nodes(ext_nodes, ext_seps)

        # Assemble the Document AST, then run post-parse tree passes:
        #   1) resolve inline `[1]` / `[#label]` refs and expand `notelist.` placeholders
        #   2) apply typographic glyphs, acronyms, and `<span class="caps">`
        has_custom_sep = any(s != '\n\n' for s in separators)
        doc = Document(children=nodes, separators=separators if has_custom_sep else None)
        doc = resolve_notes_in_ast(
            doc,
            registry,
            notelist_placeholders,
            restricted=self.restricted,
        )
        transformed = self.glyph_transformer.transform(doc)
        assert isinstance(transformed, Document)
        return transformed

    def _parse_paragraph_or_embedded_list(
        self,
        chunk: str,
        ol_starts: dict[int, int],
    ) -> tuple[list[Node], list[str] | None]:
        """Parse a paragraph chunk, splitting out any embedded list starting mid-chunk.

        Matches php-textile: when text is immediately followed by a list with no blank
        line, the preceding text is emitted unwrapped as a :class:`Fragment` followed
        by the list :class:`Element` sibling separated by a single newline.
        """
        if not self.lite and '\n' in chunk:
            lines = chunk.split('\n')
            for idx in range(1, len(lines)):
                if is_list_block(lines[idx]):
                    before_text = '\n'.join(lines[:idx])
                    list_text = '\n'.join(lines[idx:])
                    list_nodes = parse_list_block(
                        list_text,
                        self.parse_inline,
                        restricted=self.restricted,
                        ol_starts=ol_starts,
                    )
                    lead = Fragment(children=self.parse_inline(before_text))
                    out_nodes: list[Node] = [lead, *list_nodes]
                    return out_nodes, ['\n'] * (len(out_nodes) - 1)
        return [Element(tag='p', children=self.parse_inline(chunk))], None

    def parse_inline(self, text: str) -> list[Node]:
        """Parse inline Textile formatting, links, images, and line breaks."""
        return self.inline_parser.parse(text)

    def _parse_raw_html_block(self, chunk: str) -> list[Node]:
        """Parse the inline markup of a raw HTML block line by line.

        Matches php-textile: the author laid out the HTML, so a newline only becomes
        ``<br />`` inside a raw ``<p>`` or heading element.
        """
        br_lines = _raw_html_br_lines(chunk)
        nodes: list[Node] = []
        for idx, line in enumerate(chunk.split('\n')):
            if idx > 0:
                if idx - 1 in br_lines:
                    nodes.append(Element(tag='br'))
                nodes.append(RawHTMLNode('\n'))
            nodes.extend(self.parse_inline(line))
        return nodes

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
        """Build an AST node for a single explicit Textile block tag."""
        # Footnote definition (`fn1.`, `fn1^.`)
        if tag.startswith('fn') and registry is not None:
            return registry.build_footnote_block(
                tag[2:],
                raw_atts,
                self.parse_inline(content),
                restricted=self.restricted,
            )

        match tag:
            # Textile block comment (`###. ...`): omitted from AST
            case '###':
                return None

            # Raw no-textile block (`notextile. ...`): skipped by inline & glyph passes
            case 'notextile':
                return RawHTMLNode(escape_text(content)) if self.restricted else RawHTMLNode(content)

            # Preformatted block (`pre. ...`): HTML/quote-escaped, no inline parsing
            case 'pre':
                encoded = escape_text(content).replace("'", '&#39;').replace('"', '&quot;')
                return Element(
                    tag='pre',
                    attributes=dict(attributes),
                    children=[RawHTMLNode(encoded)],
                )

            # Block code (`bc. ...`): `<pre><code>...</code></pre>`, no inline parsing
            case 'bc':
                encoded = escape_text(content).replace("'", '&#39;').replace('"', '&quot;')
                return Element(
                    tag='pre',
                    attributes=dict(attributes),
                    children=[
                        Element(
                            tag='code',
                            attributes=dict(attributes),
                            children=[RawHTMLNode(encoded)],
                        )
                    ],
                )

            # Blockquote (`bq.` / `bq.:cite`): wraps inner `<p>` inside `<blockquote>`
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

            # Headings (`h1.`–`h6.`): shifted by `head_offset` and clamped to h1..h6
            case 'h1' | 'h2' | 'h3' | 'h4' | 'h5' | 'h6':
                return Element(
                    tag=self._resolve_heading_tag(tag),
                    attributes=dict(attributes),
                    children=self.parse_inline(content),
                )

            # Explicit paragraph (`p.`) or other standard block element
            case _:
                return Element(
                    tag=tag,
                    attributes=dict(attributes),
                    children=self.parse_inline(content),
                )

    def _join_extended_chunks(self, active: _ActiveExtendedBlock) -> str:
        """Rejoin chunks of an extended (`..`) block using their original blank-line separators."""
        parts: list[str] = []
        for idx, chunk in enumerate(active.chunks):
            if idx > 0:
                sep = active.separators[idx - 1] if idx - 1 < len(active.separators) else '\n\n'
                parts.append(sep)
            parts.append(chunk)
        return ''.join(parts)

    def _finalize_extended(
        self,
        active: _ActiveExtendedBlock,
        registry: NoteRegistry,
    ) -> tuple[list[Node], list[str] | None]:
        """Convert an accumulated extended (`..`) block into its final AST node(s)."""
        match active.tag:
            # Extended block comment (`###..`)
            case '###':
                return [], None

            # Extended raw block (`notextile..`)
            case 'notextile':
                joined = self._join_extended_chunks(active)
                node: Node = RawHTMLNode(escape_text(joined)) if self.restricted else RawHTMLNode(joined)
                return [node], None

            # Extended preformatted / code blocks (`pre..`, `bc..`)
            case 'pre' | 'bc':
                joined = self._join_extended_chunks(active)
                built = self._build_block(
                    active.tag,
                    active.attributes,
                    active.cite,
                    joined,
                    registry=registry,
                )
                assert built is not None
                return [built], None

            # Extended blockquote (`bq..`): one `<p>` per chunk inside one `<blockquote>`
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
                ], None

            # Extended paragraph (`p..`): emits one `<p>` per chunk with shared attributes
            case 'p':
                return [
                    Element(
                        tag='p',
                        attributes=dict(active.attributes),
                        children=self.parse_inline(chunk),
                    )
                    for chunk in active.chunks
                ], list(active.separators)

            # Extended headings (`h1..`–`h6..`): chunks joined with `\n\n` inside one heading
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
                ], None
