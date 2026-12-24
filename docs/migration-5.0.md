# Migrating from python-textile 4.x to 5.0

Version 5.0 is a ground-up AST rewrite of `python-textile`. Most callers using the high-level public API (`textile.textile()`, `textile.textile_restricted()`, `Textile().parse()`, and `TextileFactory`) can upgrade with minimal or no code changes, but please review the breaking changes below.

---

## 1. Python Version Requirement

- **Python 3.11 or later** is now required (including PyPy 3.11).
- Support for EOL Python 3.8, 3.9, and 3.10 has been dropped.

---

## 2. HTML Output Alignment with Upstream `php-textile`

Version 5.0 uses upstream **`php-textile` (v4.1.19)** as the reference implementation for HTML output. If your test suite asserts exact HTML snapshots from 4.x, note these formatting changes:

- **No leading `\t` on top-level blocks**: Top-level elements (`<p>`, `<h1>`, `<ul>`, `<ol>`, `<dl>`, `<table>`, `<blockquote>`) no longer have a leading tab character (`<p>hello</p>` instead of `\t<p>hello</p>`).
- **HTML5 void tags & image alignment** (`html_type='html5'`):
  - Void tags emit `<br>`, `<img ...>`, and `<col ...>` instead of `<br />`, `<img ... />`, and `<col ... />`.
  - Aligned images (`!<img!`, `!>img!`, `!=img!`) emit `class="align-left|right|center"` instead of the deprecated `align` attribute.
- **Embedded lists after text**: Text immediately followed by a list with no blank line (e.g. `Dependencies:\n* nh3`) is no longer wrapped in invalid `<p>...<ul>...</ul></p>` HTML; it renders as unwrapped text followed by `<ul>...</ul>`.
- **Balanced nested list indentation**: Fixed the legacy extra-tab quirk on closing `</ul>`/`</ol>` tags of nested lists and removed stray trailing whitespace after an empty `notelist.`.
- **Inline `@code@` and raw `<code>` quotes**: Single and double quotes inside `@code@` and raw `<code>` are HTML-escaped (`&#39;`, `&quot;`) to match `php-textile`.
- **Standalone HTML block tags**: Lone `<div>` / `</div>` lines in unrestricted mode are no longer wrapped in `<p>...</p>`.

---

## 3. Removed Internal 4.x APIs

The following internal 4.x modules and methods have been removed as part of the AST rewrite:

- **`textile.objects`** (`Block`, `Table`, `Row`, `Cell`, `Caption`, `Colgroup`, `Thead`, `Tbody`, `Tfoot`): Replaced by AST nodes in `textile.ast` and dedicated parsers in `textile.parser`, `textile.lists`, and `textile.tables`.
- **Internal methods on `Textile`**: Removed `block()`, `span()`, `fSpan()`, `links()`, `fLink()`, `image()`, `fImage()`, `table()`, `textileLists()`, `redcloth_list()`, `glyphs()`, `footnoteRef()`, `noteRef()`, `getRefs()`, `shelve()`, `retrieve()`, `retrieveTags()`, `shelveURL()`, `retrieveURLs()`, and internal caches (`shelf`, `refCache`, `urlrefs`). Use `Textile().parse()` or `Textile().parse_to_ast()` instead.
- **Legacy helpers in `textile.utils`**: Removed `encode_html`, `decode_high`, `encode_high`, `generate_tag` (and the `xml.etree.ElementTree` dependency), `has_raw_text`, `human_readable_url`, `is_rel_url`, `is_valid_url`, `list_type`, `normalize_newlines`, `parse_attributes`, and `pba`. `textile.utils.getimagesize()` remains available.
  - For attribute parsing, use `textile.attributes.parse_block_attributes()`.
  - For URL helpers, use `textile.inline.encode_url()`, `textile.inline.human_readable_url()`, and `textile.inline.is_safe_url()`.
  - For HTML escaping, use `textile.ast.escape_text()` and `textile.ast.escape_attribute()`.

---

## 4. Security Improvements

- All attribute values and plain text nodes are escaped structurally in `HTMLRenderer`, eliminating attribute-breakout XSS classes by design.
- Block attributes, inline spans, links, images, raw HTML comments/tags, and uppercase caps use linear-time $O(n)$ scanning and dead-marker pruning, eliminating regex backtracking ReDoS classes.
