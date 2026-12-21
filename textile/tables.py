from __future__ import annotations

import re
from collections.abc import Callable

from textile.ast import Element, Node
from textile.attributes import parse_block_attributes

InlineParserFn = Callable[[str], list[Node]]

_ALIGN_TOKEN = r'(?:<>|<|>|=|\^|-|~|[()](?! ))'
_SPAN_TOKEN = r'(?:\\\d+|/\d+)'
_ATTR_BLOCK = r'(?:\([^)\n]+\)|\[[^\]\n]+\]|\{[^}\n]+\})'
_TABLE_ATTS = rf'(?:{_ALIGN_TOKEN}|{_ATTR_BLOCK})*'
_CELL_ATTS = rf'(?:{_SPAN_TOKEN}|{_ALIGN_TOKEN}|{_ATTR_BLOCK})*'

_TABLE_HEADER_RE = re.compile(rf'^table(?P<atts>{_TABLE_ATTS})\.(?:[ \t]+(?P<summary>.*))?$')
_CAPTION_RE = re.compile(rf'^\|=(?P<atts>{_TABLE_ATTS})\.[ \t]*(?P<caption_text>.*)$')
_COLGROUP_RE = re.compile(rf'^\|:(?P<atts>{_CELL_ATTS})\.[ \t]*(?P<cols>.*)$')
_ROWGROUP_RE = re.compile(rf'^\|(?P<part>[\^\-~])(?P<atts>{_TABLE_ATTS})\.[ \t]*$')
_ROW_ATTS_RE = re.compile(rf'^(?P<ratts>{_TABLE_ATTS})\. (?P<rest>\|.*)$', flags=re.DOTALL)
_CELL_ATTS_RE = re.compile(
    rf'^(?P<header>_?)(?P<catts>{_CELL_ATTS})\. (?P<content>.*)$',
    flags=re.DOTALL,
)

_ROWGROUP_TAGS: dict[str, str] = {
    '^': 'thead',
    '-': 'tbody',
    '~': 'tfoot',
}


def is_table_block(chunk: str) -> bool:
    """Return True if *chunk* represents a Textile table block."""
    lines = chunk.split('\n')
    first = lines[0].lstrip()
    if _TABLE_HEADER_RE.match(first):
        return len(lines) > 1
    if (
        _CAPTION_RE.match(first)
        or _COLGROUP_RE.match(first)
        or _ROWGROUP_RE.match(first)
        or _ROW_ATTS_RE.match(first)
    ):
        return True
    return first.startswith('|') and chunk.rstrip().endswith('|')


def _parse_colgroup(raw_atts: str, raw_cols: str, *, restricted: bool) -> Element:
    cg_attrs = parse_block_attributes(raw_atts, element='col', restricted=restricted)
    cols: list[Node] = []
    stripped_cols = raw_cols.rstrip()
    if stripped_cols.endswith('|'):
        stripped_cols = stripped_cols[:-1]

    if stripped_cols:
        if '|' in stripped_cols:
            tokens = stripped_cols.split('|')
            first_token = tokens[0].strip()
            if first_token:
                cg_attrs.update(parse_block_attributes(first_token, element='col', restricted=restricted))
            for token in tokens[1:]:
                col_attrs = parse_block_attributes(token.strip(), element='col', restricted=restricted)
                cols.append(Element(tag='col', attributes=col_attrs))
        else:
            extra_attrs = parse_block_attributes(
                stripped_cols.strip(),
                element='col',
                restricted=restricted,
            )
            cg_attrs.update(extra_attrs)
    return Element(tag='colgroup', attributes=cg_attrs, children=cols)


def _parse_row(
    raw_row: str,
    parse_inline: InlineParserFn,
    *,
    restricted: bool,
    parse_cell_lists: InlineParserFn | None = None,
) -> Element:
    row_str = raw_row.strip()
    row_attrs: dict[str, str] = {}
    rmatch = _ROW_ATTS_RE.match(row_str)
    if rmatch:
        row_attrs = parse_block_attributes(rmatch.group('ratts'), element='tr', restricted=restricted)
        row_str = rmatch.group('rest')

    # Strip leading and trailing pipe delimiters
    inner = row_str[1:] if row_str.startswith('|') else row_str
    if inner.endswith('|'):
        inner = inner[:-1]

    cells: list[Node] = []
    for raw_cell in inner.split('|'):
        cmatch = _CELL_ATTS_RE.match(raw_cell)
        if cmatch:
            tag = 'th' if cmatch.group('header') == '_' else 'td'
            cell_attrs = parse_block_attributes(
                cmatch.group('catts'),
                element=tag,
                restricted=restricted,
            )
            content = cmatch.group('content')
        else:
            tag = 'td'
            cell_attrs = {}
            content = raw_cell

        if parse_cell_lists is not None:
            list_nodes = parse_cell_lists(content)
            children = list_nodes if list_nodes else parse_inline(content)
        else:
            children = parse_inline(content)

        cells.append(
            Element(
                tag=tag,
                attributes=cell_attrs,
                children=children,
            )
        )

    return Element(tag='tr', attributes=row_attrs, children=cells)


def parse_table_block(
    chunk: str,
    parse_inline: InlineParserFn,
    *,
    restricted: bool = False,
    parse_cell_lists: InlineParserFn | None = None,
) -> Element:
    """Parse a Textile table block into a structured ``<table>`` AST :class:`Element`."""
    lines = chunk.split('\n')
    table_attrs: dict[str, str] = {}
    idx = 0

    hmatch = _TABLE_HEADER_RE.match(lines[0].lstrip())
    if hmatch:
        table_attrs = parse_block_attributes(hmatch.group('atts'), restricted=restricted)
        summary = (hmatch.group('summary') or '').strip()
        if summary:
            table_attrs['summary'] = summary
        idx = 1

    table_children: list[Node] = []
    current_group: Element | None = None
    row_buf: list[str] = []

    def flush_row() -> None:
        if not row_buf:
            return
        raw_row = '\n'.join(row_buf)
        row_buf.clear()
        row_elem = _parse_row(
            raw_row,
            parse_inline,
            restricted=restricted,
            parse_cell_lists=parse_cell_lists,
        )
        if current_group is not None:
            current_group.children.append(row_elem)
        else:
            table_children.append(row_elem)

    while idx < len(lines):
        line = lines[idx]
        stripped = line.lstrip()

        if not row_buf:
            if not table_children:
                cap_match = _CAPTION_RE.match(stripped)
                if cap_match:
                    raw_cap = cap_match.group('caption_text').rstrip()
                    if raw_cap.endswith('|'):
                        raw_cap = raw_cap[:-1]
                    if '|' not in raw_cap:
                        cap_attrs = parse_block_attributes(
                            cap_match.group('atts'),
                            restricted=restricted,
                        )
                        table_children.append(
                            Element(
                                tag='caption',
                                attributes=cap_attrs,
                                children=parse_inline(raw_cap.strip()),
                            )
                        )
                        idx += 1
                        continue

            cg_match = _COLGROUP_RE.match(stripped)
            if cg_match:
                table_children.append(
                    _parse_colgroup(
                        cg_match.group('atts'),
                        cg_match.group('cols'),
                        restricted=restricted,
                    )
                )
                idx += 1
                continue

            rg_match = _ROWGROUP_RE.match(stripped)
            if rg_match:
                rg_tag = _ROWGROUP_TAGS[rg_match.group('part')]
                rg_attrs = parse_block_attributes(rg_match.group('atts'), restricted=restricted)
                current_group = Element(tag=rg_tag, attributes=rg_attrs)
                table_children.append(current_group)
                idx += 1
                continue

        row_buf.append(line)
        if line.rstrip().endswith('|'):
            flush_row()
        idx += 1

    flush_row()
    return Element(tag='table', attributes=table_attrs, children=table_children)
