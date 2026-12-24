# AST API & Debugging

Version 5.0 replaces the legacy regex string-splicing engine with a typed Abstract Syntax Tree (AST) pipeline:

1. **Parse** Textile source into a `Document` AST (`textile/parser.py`).
2. **Transform** the AST with footnote/note resolution (`textile/notes.py`) and typographic glyphs (`textile/glyphs.py`).
3. **Render** the AST to HTML (`textile.ast.HTMLRenderer`), automatically escaping text and attribute values.

---

## Parsing to an AST

Use `Textile().parse_to_ast(text)` (or `TextileParser().parse_to_ast(text)` directly):

```python
from textile import Textile
from textile.ast import format_ast

doc = Textile().parse_to_ast('h1. Hello\n\nSay *hi*!')
print(format_ast(doc))
```

Output:

```text
Document(blocks=2)
  Element<h1>
    Text('Hello')
  Element<p>
    Text('Say ')
    Element<strong>
      Text('hi')
    Text('!')
```

You can also inspect the AST of any file from the command line:

```bash
pytextile --ast README.textile
```

---

## AST Node Types (`textile.ast`)

All AST nodes are lightweight, slotted `@dataclass` objects defined in `textile.ast`:

| Node | Fields | Description |
| :--- | :--- | :--- |
| `Document` | `children: list[Node]`, `separators: list[str] \| None` | Root container holding top-level blocks and optional blank-line separators. |
| `Fragment` | `children: list[Node]` | Unwrapped sequence of nodes rendered consecutively (e.g. text immediately preceding an embedded list). |
| `Element` | `tag: str`, `attributes: dict[str, str]`, `children: list[Node]` | Structured HTML element. Attributes are escaped automatically on render. |
| `TextNode` | `text: str` | Plain text content; HTML-escaped (`&`, `<`, `>`) on render. |
| `RawHTMLNode` | `html: str` | Pre-escaped HTML entities or unrestricted raw HTML emitted verbatim. |

---

## Walking or Transforming the AST

Because nodes are plain dataclasses, Python's structural pattern matching (`match` / `case`) works cleanly for custom walkers (link extractors, table-of-contents builders, custom renderers, etc.):

```python
from textile import Textile
from textile.ast import Document, Element, Fragment, Node


def extract_links(node: Node) -> list[str]:
    links: list[str] = []
    match node:
        case Document(children=children) | Fragment(children=children):
            for child in children:
                links.extend(extract_links(child))
        case Element(tag='a', attributes=attrs, children=children):
            if 'href' in attrs:
                links.append(attrs['href'])
            for child in children:
                links.extend(extract_links(child))
        case Element(children=children):
            for child in children:
                links.extend(extract_links(child))
    return links


doc = Textile().parse_to_ast('Visit "Python":https://www.python.org/')
print(extract_links(doc))  # ['https://www.python.org/']
```

---

## Customizing Rendering (`HTMLRenderer`)

```python
from textile import Textile
from textile.ast import HTMLRenderer

doc = Textile().parse_to_ast('Hello\nworld')

# Compact HTML5 output with no indentation
renderer = HTMLRenderer(html_type='html5', indent='', sort_attributes=True)
print(renderer.render(doc))
# '<p>Hello<br>\nworld</p>'
```
