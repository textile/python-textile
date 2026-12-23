from __future__ import annotations

from dataclasses import dataclass, field

from textile.ast import Document, Element, Fragment, Node, TextNode
from textile.attributes import parse_block_attributes
from textile.regex_strings import cls_re_s, re, regex_snippets, syms_re_s

SKIP_NOTE_TAGS: frozenset[str] = frozenset({'pre', 'code'})

_NOTE_DEF_RE = re.compile(
    rf'^note\#(?P<label>[^%<*!@\#^([{{ {regex_snippets["space"]}.]+)'
    rf'(?P<link>[*!^]?)'
    rf'(?P<att>{cls_re_s})'
    rf'\.?'
    rf'[{regex_snippets["space"]}]+'
    rf'(?P<content>.*)$',
    flags=re.DOTALL | re.UNICODE,
)

_NOTELIST_RE = re.compile(
    rf'^notelist(?P<att>{cls_re_s})(?::(?P<start_char>[\w{re.escape(syms_re_s)}]))?'
    rf'(?P<g_links>[\^!]?)(?P<extras>\+?)\.?[ \t]*$',
    flags=re.UNICODE,
)

_INLINE_REF_LEADING_FN_RE = re.compile(
    rf'^(?P<fn>\[(?P<fn_id>{regex_snippets["digit"]}+)(?P<fn_nolink>!?)\])',
    flags=re.UNICODE,
)

_INLINE_REF_RE = re.compile(
    rf'(?P<fn>(?<=\S)\[(?P<fn_id>{regex_snippets["digit"]}+)(?P<fn_nolink>!?)\])'
    rf'|(?P<note>\[(?P<note_atts>{cls_re_s})\#(?P<note_label>[^\[\]!\n]+)(?P<note_nolink>!?)\])',
    flags=re.UNICODE,
)


@dataclass(slots=True)
class NoteRecord:
    """Stores definition and reference metadata for an auto-numbered note."""

    label: str
    note_id: str
    seq: int | None = None
    refids: list[str] = field(default_factory=list)
    defined: bool = False
    attrs: dict[str, str] = field(default_factory=dict)
    content: list[Node] = field(default_factory=list)
    link_mode: str = ''


@dataclass(slots=True)
class NoteListSpec:
    """Parsed directive parameters for a ``notelist.`` block."""

    attrs: dict[str, str]
    start_char: str = 'a'
    global_links: str = ''
    include_unreferenced: bool = False


class NoteRegistry:
    """Per-document state for Textile footnotes (``[1]``/``fn1.``) and auto-numbered notes."""

    def __init__(self, *, link_prefix: str = '') -> None:
        self.link_prefix = link_prefix
        self._link_index = 0
        self._note_seq = 1
        self.footnotes: dict[str, str] = {}
        self._footnote_referenced: set[str] = set()
        self.notes: dict[str, NoteRecord] = {}

    def next_id(self) -> str:
        self._link_index += 1
        return f'{self.link_prefix}{self._link_index}'

    def _get_or_create_fn_id(self, fn_num: str) -> str:
        if fn_num not in self.footnotes:
            self.footnotes[fn_num] = self.next_id()
        return self.footnotes[fn_num]

    def build_footnote_ref(self, fn_num: str, *, nolink: bool = False) -> Element:
        """Build a ``<sup class="footnote">`` AST element for ``[N]`` or ``[N!]``."""
        fn_id = self._get_or_create_fn_id(fn_num)
        sup_attrs: dict[str, str] = {'class': 'footnote'}
        if fn_num not in self._footnote_referenced:
            self._footnote_referenced.add(fn_num)
            sup_attrs['id'] = f'fnrev{fn_id}'

        if nolink:
            children: list[Node] = [TextNode(fn_num)]
        else:
            children = [Element(tag='a', attributes={'href': f'#fn{fn_id}'}, children=[TextNode(fn_num)])]

        return Element(tag='sup', attributes=sup_attrs, children=children)

    def build_footnote_block(
        self,
        fn_num: str,
        raw_atts: str,
        children: list[Node],
        *,
        restricted: bool = False,
    ) -> Element:
        """Build a ``<p class="footnote">`` AST element for ``fnN.`` / ``fnN^.``."""
        fn_id = self._get_or_create_fn_id(fn_num)
        attrs = parse_block_attributes(raw_atts, restricted=restricted)
        if 'class' not in attrs:
            attrs['class'] = 'footnote'

        sup_attrs: dict[str, str] = {}
        if 'id' not in attrs:
            attrs['id'] = f'fn{fn_id}'
        else:
            sup_attrs['id'] = f'fn{fn_id}'

        if '^' in raw_atts:
            sup_children: list[Node] = [
                Element(tag='a', attributes={'href': f'#fnrev{fn_id}'}, children=[TextNode(fn_num)])
            ]
        else:
            sup_children = [TextNode(fn_num)]

        sup_elem = Element(tag='sup', attributes=sup_attrs, children=sup_children)
        return Element(
            tag='p',
            attributes=attrs,
            children=[sup_elem, TextNode(' '), *children],
        )

    def register_note_def(
        self,
        label: str,
        *,
        link_mode: str,
        attrs: dict[str, str],
        content: list[Node],
    ) -> None:
        """Record a ``note#label.`` definition (first definition per label wins)."""
        record = self.notes.get(label)
        if record is None:
            record = NoteRecord(label=label, note_id='')
            self.notes[label] = record
        if not record.defined:
            record.defined = True
            record.link_mode = link_mode
            record.attrs = attrs
            record.content = content

    def build_note_ref(
        self,
        label: str,
        attrs: dict[str, str],
        *,
        nolink: bool = False,
    ) -> Element:
        """Build a ``<sup>`` AST element for ``[#label]`` or ``[#label!]``."""
        record = self.notes.get(label)
        if record is None:
            record = NoteRecord(label=label, note_id='')
            self.notes[label] = record

        if record.seq is None:
            record.seq = self._note_seq
            self._note_seq += 1

        ref_id = self.next_id()
        record.refids.append(ref_id)

        if not record.note_id:
            record.note_id = self.next_id()

        span_node: Node = Element(
            tag='span',
            attributes={'id': f'noteref{ref_id}'},
            children=[TextNode(str(record.seq))],
        )
        if not nolink:
            inner: Node = Element(
                tag='a',
                attributes={'href': f'#note{record.note_id}'},
                children=[span_node],
            )
        else:
            inner = span_node

        return Element(tag='sup', attributes=dict(attrs), children=[inner])

    def _build_backlinks(
        self,
        record: NoteRecord,
        global_links: str,
        start_char: str,
    ) -> list[Node]:
        mode = record.link_mode or global_links
        if mode == '!':
            return []

        if mode == '^':
            return [
                Element(
                    tag='sup',
                    children=[
                        Element(
                            tag='a',
                            attributes={'href': f'#noteref{record.refids[0]}'},
                            children=[TextNode(start_char)],
                        )
                    ],
                )
            ]

        allow_inc = start_char not in syms_re_s
        codepoint = ord(start_char)
        nodes: list[Node] = []
        for idx, refid in enumerate(record.refids):
            if idx > 0:
                nodes.append(TextNode(' '))
            nodes.append(
                Element(
                    tag='sup',
                    children=[
                        Element(
                            tag='a',
                            attributes={'href': f'#noteref{refid}'},
                            children=[TextNode(chr(codepoint))],
                        )
                    ],
                )
            )
            if allow_inc:
                codepoint += 1
        return nodes

    def build_notelist(self, spec: NoteListSpec) -> Element | None:
        """Materialize a ``notelist.`` directive into an ``<ol>`` AST element."""
        referenced = sorted(
            (rec for rec in self.notes.values() if rec.seq is not None),
            key=lambda r: r.seq or 0,
        )
        unreferenced = [
            rec for rec in self.notes.values() if rec.seq is None and rec.defined
        ]

        items: list[Node] = []
        for rec in referenced:
            backlinks = self._build_backlinks(rec, spec.global_links, spec.start_char)
            if rec.defined:
                li_children: list[Node] = [
                    *backlinks,
                    Element(tag='span', attributes={'id': f'note{rec.note_id}'}, children=[TextNode(' ')]),
                    *rec.content,
                ]
                items.append(Element(tag='li', attributes=dict(rec.attrs), children=li_children))
            else:
                li_children = [
                    *backlinks,
                    TextNode(f' Undefined Note [#{rec.label}].'),
                ]
                items.append(Element(tag='li', children=li_children))

        if spec.include_unreferenced:
            for rec in unreferenced:
                items.append(Element(tag='li', attributes=dict(rec.attrs), children=list(rec.content)))

        if not items:
            return None

        return Element(tag='ol', attributes=dict(spec.attrs), children=items)


def match_note_def(chunk: str) -> re.Match[str] | None:
    """Return a regex match if *chunk* is a ``note#label.`` definition block."""
    return _NOTE_DEF_RE.match(chunk)


def match_notelist(chunk: str, *, restricted: bool = False) -> NoteListSpec | None:
    """Return a :class:`NoteListSpec` if *chunk* is a ``notelist.`` directive block."""
    match = _NOTELIST_RE.match(chunk.strip())
    if not match:
        return None
    attrs = parse_block_attributes(match.group('att') or '', restricted=restricted)
    return NoteListSpec(
        attrs=attrs,
        start_char=match.group('start_char') or 'a',
        global_links=match.group('g_links') or '',
        include_unreferenced=match.group('extras') == '+',
    )


def resolve_notes_in_ast(
    doc: Document,
    registry: NoteRegistry,
    notelist_placeholders: dict[int, NoteListSpec],
    *,
    restricted: bool = False,
) -> Document:
    """Resolve inline footnote/note references and expand ``notelist.`` placeholders."""
    # Pass 1: resolve all inline [1] and [#label] references across the AST
    resolved_children: list[Node] = []
    for child in doc.children:
        if id(child) in notelist_placeholders:
            resolved_children.append(child)
        else:
            resolved_children.append(_resolve_node_refs(child, registry, restricted=restricted))

    # Pass 2: expand notelist placeholders now that all references have been numbered
    final_children: list[Node] = []
    for child in resolved_children:
        spec = notelist_placeholders.get(id(child))
        if spec is not None:
            ol_elem = registry.build_notelist(spec)
            if ol_elem is not None:
                final_children.append(ol_elem)
        else:
            final_children.append(child)

    return Document(children=final_children, separators=doc.separators)


def _resolve_node_refs(
    node: Node,
    registry: NoteRegistry,
    *,
    restricted: bool,
) -> Node:
    match node:
        case Fragment(children=children):
            new_children = []
            prev_was_inline = False
            for child in children:
                if isinstance(child, TextNode):
                    new_children.extend(
                        _resolve_text_refs(
                            child.text,
                            registry,
                            restricted=restricted,
                            preceded_by_inline=prev_was_inline,
                        )
                    )
                    prev_was_inline = False
                elif isinstance(child, Element):
                    new_children.append(_resolve_node_refs(child, registry, restricted=restricted))
                    prev_was_inline = child.tag != 'br'
                else:
                    new_children.append(child)
                    prev_was_inline = False
            return Fragment(children=new_children)

        case Element(tag=tag, attributes=attributes, children=children):
            if tag in SKIP_NOTE_TAGS:
                return node
            new_children: list[Node] = []
            prev_was_inline = False
            for child in children:
                if isinstance(child, TextNode):
                    new_children.extend(
                        _resolve_text_refs(
                            child.text,
                            registry,
                            restricted=restricted,
                            preceded_by_inline=prev_was_inline,
                        )
                    )
                    prev_was_inline = False
                elif isinstance(child, Element):
                    new_children.append(_resolve_node_refs(child, registry, restricted=restricted))
                    prev_was_inline = child.tag != 'br'
                else:
                    new_children.append(child)
                    prev_was_inline = False
            return Element(tag=tag, attributes=dict(attributes), children=new_children)

        case _:
            return node


def _resolve_text_refs(
    text: str,
    registry: NoteRegistry,
    *,
    restricted: bool,
    preceded_by_inline: bool = False,
) -> list[Node]:
    if '[' not in text:
        return [TextNode(text)]

    nodes: list[Node] = []
    pos = 0

    if preceded_by_inline:
        lead = _INLINE_REF_LEADING_FN_RE.match(text)
        if lead:
            nodes.append(
                registry.build_footnote_ref(
                    lead.group('fn_id'),
                    nolink=lead.group('fn_nolink') == '!',
                )
            )
            pos = lead.end()

    for match in _INLINE_REF_RE.finditer(text, pos):
        if match.start() > pos:
            nodes.append(TextNode(text[pos : match.start()]))

        if match.group('fn') is not None:
            nodes.append(
                registry.build_footnote_ref(
                    match.group('fn_id'),
                    nolink=match.group('fn_nolink') == '!',
                )
            )
        else:
            attrs = parse_block_attributes(match.group('note_atts') or '', restricted=restricted)
            nodes.append(
                registry.build_note_ref(
                    match.group('note_label'),
                    attrs,
                    nolink=match.group('note_nolink') == '!',
                )
            )
        pos = match.end()

    if pos == 0:
        return [TextNode(text)]

    if pos < len(text):
        nodes.append(TextNode(text[pos:]))
    return nodes
