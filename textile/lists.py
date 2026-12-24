from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from textile.ast import Element, Node
from textile.attributes import parse_block_attributes

InlineParserFn = Callable[[str], list[Node]]

MAX_LIST_DEPTH = 32

_ATTR_BLOCK = r'(?:\([^()\n]+\)|\[[^\[\]\n]+\]|\{[^{}\n]+\})*'
_LIST_ITEM_RE = re.compile(
    rf'^(?P<markers>[#*;:]+)(?P<start>_|\d+)?(?P<atts>{_ATTR_BLOCK})[ .](?P<content>.*)$'
)
_REDCLOTH_DL_RE = re.compile(
    rf'^-(?P<atts>{_ATTR_BLOCK})[ .](?P<term>.*?)\s*:=(?P<defn>.*)$'
)


def _marker_tags(marker_char: str) -> tuple[str, str]:
    match marker_char:
        case '*':
            return ('ul', 'li')
        case '#':
            return ('ol', 'li')
        case ';':
            return ('dl', 'dt')
        case _:
            return ('dl', 'dd')


def _match_list_item(line: str) -> re.Match[str] | None:
    match = _LIST_ITEM_RE.match(line)
    if not match:
        return None
    if len(match.group('markers')) > MAX_LIST_DEPTH:
        return None
    if match.group('start') and not match.group('markers').endswith('#'):
        return None
    return match


def is_list_block(chunk: str) -> bool:
    """Return True if *chunk* begins with a Textile list or RedCloth definition list."""
    first_line = chunk.split('\n', 1)[0]
    return bool(_match_list_item(first_line) or _REDCLOTH_DL_RE.match(first_line))


@dataclass(slots=True)
class _ListFrame:
    depth: int
    list_tag: str
    list_elem: Element
    last_item: Element | None = None
    item_count: int = 0


def parse_list_block(
    chunk: str,
    parse_inline: InlineParserFn,
    *,
    restricted: bool = False,
    ol_starts: dict[int, int] | None = None,
) -> list[Node]:
    """Parse a Textile list block (``ul``/``ol``/``dl`` or RedCloth ``- term := def``) into AST nodes."""
    first_line = chunk.split('\n', 1)[0]
    if _REDCLOTH_DL_RE.match(first_line):
        return [_parse_redcloth_dl(chunk, parse_inline, restricted=restricted)]
    return _parse_standard_list(chunk, parse_inline, restricted=restricted, ol_starts=ol_starts)


def _parse_redcloth_dl(
    chunk: str,
    parse_inline: InlineParserFn,
    *,
    restricted: bool,
) -> Element:
    dl = Element(tag='dl')
    lines = chunk.split('\n')
    i = 0
    n = len(lines)

    while i < n:
        match = _REDCLOTH_DL_RE.match(lines[i])
        if not match:
            i += 1
            continue

        raw_atts = match.group('atts')
        term = match.group('term').strip()
        defn = match.group('defn').strip()

        if not term and not defn:
            i += 1
            continue

        dt_attrs = parse_block_attributes(raw_atts, restricted=restricted)
        dl.children.append(Element(tag='dt', attributes=dt_attrs, children=parse_inline(term)))

        # Multiline definition or consecutive <dt>: `- term :=\n...`
        multiline_block = False
        if not defn:
            if i + 1 < n and _REDCLOTH_DL_RE.match(lines[i + 1]):
                i += 1
                continue
            multiline_block = True
            def_lines: list[str] = []
            i += 1
            while i < n:
                line = lines[i]
                if line.rstrip().endswith('=:'):
                    stripped = line.rstrip()[:-2].rstrip()
                    if stripped:
                        def_lines.append(stripped)
                    i += 1
                    break
                def_lines.append(line)
                i += 1
            defn_text = '\n'.join(def_lines).strip()
        else:
            def_lines = [defn]
            i += 1
            while i < n and not _REDCLOTH_DL_RE.match(lines[i]):
                line = lines[i]
                if line.rstrip().endswith('=:'):
                    stripped = line.rstrip()[:-2].rstrip()
                    if stripped:
                        def_lines.append(stripped)
                    i += 1
                    break
                def_lines.append(line)
                i += 1
            defn_text = '\n'.join(def_lines).strip()

        dd_children = parse_inline(defn_text)
        if multiline_block:
            dd_children = [Element(tag='p', children=dd_children)]
        dl.children.append(Element(tag='dd', children=dd_children))

    return dl


def _parse_standard_list(
    chunk: str,
    parse_inline: InlineParserFn,
    *,
    restricted: bool,
    ol_starts: dict[int, int] | None,
) -> list[Node]:
    if ol_starts is None:
        ol_starts = {}

    # Group raw lines into (match, full_text) entries so continuation lines attach cleanly
    entries: list[tuple[re.Match[str], str]] = []
    for line in chunk.split('\n'):
        match = _match_list_item(line)
        if match:
            entries.append((match, match.group('content')))
        elif entries:
            prev_match, prev_content = entries[-1]
            entries[-1] = (prev_match, f'{prev_content}\n{line}')

    roots: list[Node] = []
    stack: list[_ListFrame] = []
    pending_list_attrs: dict[tuple[int, str], dict[str, str]] = {}

    def pop_frame() -> None:
        frame = stack.pop()
        if frame.list_tag == 'ol':
            start_val = int(frame.list_elem.attributes.get('start', '1'))
            ol_starts[frame.depth] = start_val + frame.item_count

    for match, raw_content in entries:
        markers = match.group('markers')
        start_token = match.group('start') or ''
        raw_atts = match.group('atts')
        depth = len(markers)
        list_tag, item_tag = _marker_tags(markers[-1])

        # Attribute-only list header line (e.g. `#(ordered#list2).`)
        if not raw_content.strip() and match.group(0).rstrip().endswith('.'):
            header_attrs = parse_block_attributes(raw_atts, restricted=restricted)
            if list_tag == 'ol':
                if start_token == '_':
                    header_attrs['start'] = str(ol_starts.get(depth, 1))
                elif start_token:
                    header_attrs['start'] = start_token
            pending_list_attrs[(depth, list_tag)] = header_attrs
            continue

        # Pop deeper frames
        while stack and stack[-1].depth > depth:
            pop_frame()

        # If same depth but different list type, close current list
        if stack and stack[-1].depth == depth and stack[-1].list_tag != list_tag:
            pop_frame()

        # Open new list frame if needed
        if not stack or stack[-1].depth < depth:
            list_attrs = pending_list_attrs.pop((depth, list_tag), {})
            if raw_atts:
                list_attrs.update(parse_block_attributes(raw_atts, restricted=restricted))
            if list_tag == 'ol':
                if start_token == '_':
                    list_attrs['start'] = str(ol_starts.get(depth, 1))
                elif start_token:
                    list_attrs['start'] = start_token

            list_elem = Element(tag=list_tag, attributes=list_attrs)
            if stack and stack[-1].last_item is not None:
                stack[-1].last_item.children.append(list_elem)
            else:
                roots.append(list_elem)
            stack.append(_ListFrame(depth=depth, list_tag=list_tag, list_elem=list_elem))
            item_attrs: dict[str, str] = {}
        else:
            item_attrs = parse_block_attributes(raw_atts, restricted=restricted)

        item_elem = Element(
            tag=item_tag,
            attributes=item_attrs,
            children=parse_inline(raw_content),
        )
        frame = stack[-1]
        frame.list_elem.children.append(item_elem)
        frame.last_item = item_elem
        frame.item_count += 1

    while stack:
        pop_frame()

    return roots
