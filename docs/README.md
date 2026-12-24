# python-textile Documentation

Welcome to the **python-textile 5.0** documentation.

## Contents

- **[AST API & Debugging](ast.md)** — Using `parse_to_ast()`, inspecting node types (`Document`, `Fragment`, `Element`, `TextNode`, `RawHTMLNode`), `HTMLRenderer`, and `format_ast()`.
- **[Migrating from 4.x to 5.0](migration-5.0.md)** — Breaking changes, HTML output alignment with upstream `php-textile`, and removed internal APIs.

---

## Quick Usage

### Standard Mode

```python
import textile

html = textile.textile('h1. Hello\n\nThis is *strong* and _emphasized_.')
```

Pass `html_type='html5'` for HTML5 output (`<abbr>`, `<br>`, `<img ...>`, `class="align-..."`):

```python
html = textile.textile('We use CSS(Cascading Style Sheets).\nLine 2', html_type='html5')
```

### Restricted Mode (Untrusted Input)

For comments, forum posts, or any untrusted user input, use `textile.textile_restricted()`:

```python
html = textile.textile_restricted(untrusted_text)
```

In restricted mode:
- Raw HTML is escaped.
- User-supplied inline CSS `{style}` attributes are stripped (alignment/padding hints remain allowed).
- `[lang]` attributes are restricted to valid language tags (e.g. `en`, `en-US`).
- Unsafe URL schemes (such as `javascript:` or `data:`) are rejected, and `rel="nofollow"` is added to links.
- Images and block-level tables/lists/headings are disabled by default (`lite=True, noimage=True`), and can be opted into explicitly via `textile_restricted(text, lite=False, noimage=False)`.

For additional HTML sanitization via `nh3`, pass `sanitize=True` to `Textile().parse()`:

```python
from textile import Textile

html = Textile().parse(text, sanitize=True)
```

### Reusable Configuration (`TextileFactory`)

```python
from textile.textilefactory import TextileFactory

factory = TextileFactory(restricted=True, lite=True, html_type='html5')
html = factory.process('Hello *world*')
```

### Customizing Glyphs via Subclassing

```python
import textile


class TextilePL(textile.Textile):
    glyph_definitions = dict(
        textile.Textile.glyph_definitions,
        quote_double_open='&#8222;',
    )


TextilePL().parse('Test "quotes".')
# '<p>Test &#8222;quotes&#8221;.</p>'
```

---

## Command-Line Interface (`pytextile`)

Installing `textile` provides the `pytextile` console script (also runnable via `python -m textile`):

```bash
# Convert a file to stdout
pytextile README.textile

# Convert from stdin to a file
echo '*hello*' | pytextile - output.html

# Inspect the parsed AST instead of rendering HTML
pytextile --ast README.textile

# Print installed version
pytextile --version
```
