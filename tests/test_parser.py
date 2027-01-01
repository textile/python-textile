import platform
import time

from textile.ast import Document, Element, RawHTMLNode, TextNode
from textile.parser import TextileParser, normalize_newlines, parse_block_attributes


def test_normalize_newlines():
    assert normalize_newlines('\r\n\n  \nHello\rWorld\r\n\n') == 'Hello\nWorld'
    assert normalize_newlines('   \n\t\n') == ''


def test_parse_empty_document():
    parser = TextileParser()
    assert parser.parse_to_ast('') == Document()
    assert parser.parse('   \n\n  ') == ''


def test_parse_paragraphs_and_line_breaks():
    parser = TextileParser()
    doc = parser.parse_to_ast('First line\nSecond line\n\nAnother paragraph')
    assert doc == Document(
        children=[
            Element(
                tag='p',
                children=[
                    TextNode('First line'),
                    Element(tag='br'),
                    RawHTMLNode('\n'),
                    TextNode('Second line'),
                ],
            ),
            Element(tag='p', children=[TextNode('Another paragraph')]),
        ]
    )
    assert (
        parser.parse('First line\nSecond line\n\nAnother paragraph')
        == '<p>First line<br />\nSecond line</p>\n\n<p>Another paragraph</p>'
    )


def test_parse_inline_empty_line_branch():
    parser = TextileParser()
    assert parser.parse_inline('\nhello') == [
        Element(tag='br'),
        RawHTMLNode('\n'),
        TextNode('hello'),
    ]


def test_parse_explicit_paragraph_and_headings():
    parser = TextileParser()
    text = 'h1(title#top). Main Heading\n\np{color:blue;margin:30px}[en]. Styled paragraph'
    html = parser.parse(text)
    assert html == (
        '<h1 class="title" id="top">Main Heading</h1>\n\n'
        '<p lang="en" style="color:blue; margin:30px;">Styled paragraph</p>'
    )


def test_parse_heading_offset_and_clamping():
    parser = TextileParser(head_offset=2)
    assert parser.parse('h1. Sub\n\nh5. Clamped') == '<h3>Sub</h3>\n\n<h6>Clamped</h6>'

    neg_parser = TextileParser(head_offset=-5)
    assert neg_parser.parse('h2. Floor') == '<h1>Floor</h1>'


def test_parse_blockquote_and_cite_escaping():
    parser = TextileParser(restricted=True)
    text = 'bq.:http://example.com/"onmouseover="alert(1) Quoted text'
    assert parser.parse(text) == (
        '<blockquote cite="http://example.com/&quot;onmouseover=&quot;alert(1)">\n'
        '\t<p>Quoted text</p>\n'
        '</blockquote>'
    )

    plain_bq = TextileParser().parse('bq. Simple quote')
    assert plain_bq == '<blockquote>\n\t<p>Simple quote</p>\n</blockquote>'


def test_parse_pre_and_bc_blocks():
    parser = TextileParser()
    assert parser.parse('pre. <b>raw</b>\nline2') == '<pre>&lt;b&gt;raw&lt;/b&gt;\nline2</pre>'
    assert (
        parser.parse('bc(python). x < y')
        == '<pre class="python"><code class="python">x &lt; y</code></pre>'
    )


def test_parse_raw_html_pre_and_comments_unrestricted():
    parser = TextileParser()
    assert (
        parser.parse('I am <b>very</b> serious.\n\n<pre>\nI am <b>very</b> serious.\n</pre>')
        == '<p>I am <b>very</b> serious.</p>\n\n<pre>\nI am &lt;b&gt;very&lt;/b&gt; serious.\n</pre>'
    )
    assert (
        parser.parse('<pre>\n<code>\na.gsub!( /</, "" )\n</code>\n</pre>')
        == '<pre>\n<code>\na.gsub!( /&lt;/, &quot;&quot; )\n</code>\n</pre>'
    )
    assert (
        parser.parse('<pre><code>x < y</code></pre>')
        == '<pre><code>x &lt; y</code></pre>'
    )
    assert (
        parser.parse('An ordinary block.\n\n<!-- A comment block -->')
        == '<p>An ordinary block.</p>\n\n<!-- A comment block -->'
    )
    assert (
        parser.parse('h2. Head\n\n\n\nBody')
        == '<h2>Head</h2>\n\n\n\n<p>Body</p>'
    )


def test_raw_pre_preserves_blank_lines_and_escapes_code():
    parser = TextileParser()
    code = '<pre><code>Line1\n\nLine2</code></pre>'
    assert parser.parse(code) == code
    assert parser.parse(
        'Before\n\n<pre class="sample"><code>x < y\n\n\nh2. literal</code></pre>\n\nAfter'
    ) == (
        '<p>Before</p>\n\n<pre class="sample"><code>x &lt; y\n\n\nh2. literal</code></pre>\n\n<p>After</p>'
    )


def test_raw_pre_respects_block_boundaries():
    parser = TextileParser()
    blocks = '<pre>a\n\nb</pre>\n\n<pre>c\n\nd</pre>'
    assert parser.parse(blocks) == blocks
    assert parser.parse('<pre>open\n\nh2. Title') == '<p><pre>open</p>\n\n<h2>Title</h2>'
    assert parser.parse('<pre>open\n\n<pre>next</pre>') == '<p><pre>open</p>\n\n<pre>next</pre>'
    assert parser.parse('bc.. code\n\n<pre>a\n\nh2. Hi\n\n</pre>') == (
        '<pre><code>code\n\n&lt;pre&gt;a</code></pre>\n\n<h2>Hi</h2>\n\n<p></pre></p>'
    )
    assert TextileParser(restricted=True).parse('<pre>x\n\nh2. Title\n\n</pre>') == (
        '<p>&lt;pre&gt;x</p>\n\n<h2>Title</h2>\n\n<p>&lt;/pre&gt;</p>'
    )


def test_raw_html_block_gets_no_line_breaks():
    parser = TextileParser()
    table = '<table>\n<tr>\n<td>x</td>\n<td>y</td>\n</tr>\n</table>'
    assert parser.parse(table) == table
    # Inline markup is still parsed
    assert parser.parse('<ul>\n  <li>*red*</li>\n  <li>_green_</li>\n</ul>') == (
        '<ul>\n  <li><strong>red</strong></li>\n  <li><em>green</em></li>\n</ul>'
    )
    assert parser.parse('Before\n\n<div class="foo">\nline one\nline two\n</div>\n\nAfter') == (
        '<p>Before</p>\n\n<div class="foo">\nline one\nline two\n</div>\n\n<p>After</p>'
    )
    assert parser.parse('<div>one</div>\n<div>two</div>') == '<div>one</div>\n<div>two</div>'


def test_raw_html_block_breaks_lines_inside_paragraphs_and_headings():
    parser = TextileParser()
    assert parser.parse('<p>line one\nline two</p>') == '<p>line one<br />\nline two</p>'
    assert parser.parse('<div>\n<h3>Title\nmore</h3>\n<p>one\ntwo</p>\nloose\n</div>') == (
        '<div>\n<h3>Title<br />\nmore</h3>\n<p>one<br />\ntwo</p>\nloose\n</div>'
    )
    assert parser.parse('<p>one</p>\n<p>two</p>') == '<p>one</p>\n<p>two</p>'
    # A heading inside a paragraph changes nothing, and neither does a stray closing tag
    assert parser.parse('<p>a\n<h2>b\nc</h2>\nd</p>') == '<p>a<br />\n<h2>b<br />\nc</h2><br />\nd</p>'
    assert parser.parse('<div>\na</p>\nb\n</div>') == '<div>\na</p>\nb\n</div>'
    # Without its closing tag a paragraph gets no breaks
    assert parser.parse('<div>\n<p>a\nb\n</div>') == '<div>\n<p>a\nb\n</div>'

    html5 = TextileParser(html_type='html5')
    assert html5.parse('<div>\n<p>a\nb</p>\n</div>') == '<div>\n<p>a<br>\nb</p>\n</div>'


def test_raw_html_block_glyphs_and_note_refs():
    parser = TextileParser(link_prefix='r-')
    assert parser.parse('<div>\n "quoted" -- it\'s\n</div>') == (
        '<div>\n &#8220;quoted&#8221; &#8212; it&#8217;s\n</div>'
    )
    # HTML attributes on tags are left untouched
    assert parser.parse('<div title="a -- b" data-x="it\'s">\n "quoted" -- it\'s\n</div>') == (
        '<div title="a -- b" data-x="it\'s">\n &#8220;quoted&#8221; &#8212; it&#8217;s\n</div>'
    )
    # Footnote and auto-numbered note references inside raw HTML blocks are resolved
    assert parser.parse('<div>\nSee[1]\n</div>\n\nfn1. Footnote') == (
        '<div>\nSee<sup class="footnote" id="fnrevr-1"><a href="#fnr-1">1</a></sup>\n</div>\n\n'
        '<p class="footnote" id="fnr-1"><sup>1</sup> Footnote</p>'
    )
    assert '</span>Endnote</li>' in parser.parse(
        '<div>\nSee[#n]\n</div>\n\nnote#n. Endnote\n\nnotelist.'
    )
    # Inline closing HTML tags interact properly with trailing quotes, apostrophes, and footnotes
    assert parser.parse(
        '<div>\n<em>See</em>[1] "<em>quoted</em>" <em>Here</em>\'s\n</div>\n\nfn1. Note'
    ) == (
        '<div>\n<em>See</em><sup class="footnote" id="fnrevr-1"><a href="#fnr-1">1</a></sup> '
        '&#8220;<em>quoted</em>&#8221; <em>Here</em>&#8217;s\n</div>\n\n'
        '<p class="footnote" id="fnr-1"><sup>1</sup> Note</p>'
    )
    # Protected inline code, comments, and notextile remain untouched inside raw HTML blocks
    assert parser.parse(
        '<div>\n"quoted" <code>"code" -- [1]</code> <!-- "comment" -- -->\n</div>'
    ) == '<div>\n&#8220;quoted&#8221; <code>&quot;code&quot; -- [1]</code> <!-- "comment" -- -->\n</div>'


def test_explicit_br_at_end_of_line_not_duplicated():
    parser = TextileParser()
    assert parser.parse('a<br />\nb') == '<p>a<br />\nb</p>'
    assert parser.parse('a<br>\nb') == '<p>a<br />\nb</p>'
    assert parser.parse('a<br/>\nb') == '<p>a<br />\nb</p>'
    assert parser.parse('a<BR  />\nb') == '<p>a<br />\nb</p>'
    assert parser.parse('a<br />  \nb') == '<p>a<br />\nb</p>'
    assert parser.parse('a<br />\n b') == '<p>a<br />\n b</p>'
    assert parser.parse('a<br /><br />\nb') == '<p>a<br />\n<br />\nb</p>'
    assert parser.parse('<p>a<br />\nb</p>') == '<p>a<br />\nb</p>'
    assert parser.parse('<div>\n<p>a<br />\nb</p>\n</div>') == '<div>\n<p>a<br />\nb</p>\n</div>'
    assert parser.parse('* item1<br />\nitem2') == '<ul>\n\t<li>item1<br />\nitem2</li>\n</ul>'
    assert parser.parse('| cell1<br />\ncell2 |') == (
        '<table>\n\t\t<tr>\n\t\t\t<td> cell1<br />\ncell2 </td>\n\t\t</tr>\n</table>'
    )

    html5 = TextileParser(html_type='html5')
    assert html5.parse('a<br />\nb') == '<p>a<br>\nb</p>'

    restricted = TextileParser(restricted=True)
    assert restricted.parse('a<br />\nb') == '<p>a&lt;br /&gt;<br />\nb</p>'


def test_leading_space_line_after_normal_line_gets_no_br():
    parser = TextileParser()
    assert parser.parse('line1\n line2') == '<p>line1\n line2</p>'
    assert parser.parse('line1\n line2\nline3') == '<p>line1\n line2<br />\nline3</p>'
    assert parser.parse('line1\n\tline2') == '<p>line1\n\tline2</p>'
    assert parser.parse('<p>line1\n line2</p>') == '<p>line1\n line2</p>'
    assert parser.parse('<div>\n<p>a\n b</p>\n</div>') == '<div>\n<p>a\n b</p>\n</div>'
    assert parser.parse('* item1\n item2') == '<ul>\n\t<li>item1\n item2</li>\n</ul>'
    assert parser.parse('| cell1\n cell2 |') == (
        '<table>\n\t\t<tr>\n\t\t\t<td> cell1\n cell2 </td>\n\t\t</tr>\n</table>'
    )
    assert TextileParser(restricted=True).parse('line1\n line2') == '<p>line1\n line2</p>'
    # Empty lines in inline parsing also do not produce a preceding <br />
    assert ''.join(parser.renderer.render(n) for n in parser.parse_inline('a\n\nb')) == 'a\n<br />\nb'


def test_parse_notextile_and_comments():
    unrestricted = TextileParser()
    assert unrestricted.parse('notextile. <div class="raw">ok</div>') == '<div class="raw">ok</div>'
    assert unrestricted.parse('###. hidden comment\n\nVisible') == '<p>Visible</p>'

    restricted = TextileParser(restricted=True)
    assert restricted.parse('notextile. <script>bad()</script>') == '&lt;script&gt;bad()&lt;/script&gt;'


def test_parse_extended_blocks():
    parser = TextileParser()
    text = (
        'p(lead).. First para\n\nSecond para\n\n'
        'bq.:https://example.org First quote\n\n'
        'bq.. Quote one\n\nQuote two\n\n'
        'bc.. line 1\n\nline 2\n\n'
        '###.. secret 1\n\nsecret 2\n\n'
        'notextile.. <span>a</span>\n\n<span>b</span>\n\n'
        'h2.. Heading line 1\n\nHeading line 2'
    )
    html = parser.parse(text)
    assert html == (
        '<p class="lead">First para</p>\n\n'
        '<p class="lead">Second para</p>\n\n'
        '<blockquote cite="https://example.org">\n\t<p>First quote</p>\n</blockquote>\n\n'
        '<blockquote>\n\t<p>Quote one</p>\n\t<p>Quote two</p>\n</blockquote>\n\n'
        '<pre><code>line 1\n\nline 2</code></pre>\n\n'
        '<span>a</span>\n\n<span>b</span>\n\n'
        '<h2>Heading line 1\n\nHeading line 2</h2>'
    )


def test_parse_extended_bq_with_cite_and_restricted_notextile():
    parser = TextileParser(restricted=True)
    assert (
        parser.parse('bq..:https://example.com Quote A\n\nQuote B')
        == '<blockquote cite="https://example.com">\n\t<p>Quote A</p>\n\t<p>Quote B</p>\n</blockquote>'
    )
    assert parser.parse('notextile.. <a>1</a>\n\n<b>2</b>') == '&lt;a&gt;1&lt;/a&gt;\n\n&lt;b&gt;2&lt;/b&gt;'


def test_parse_leading_space_passthrough():
    unrestricted = TextileParser()
    assert unrestricted.parse(' <div>kept</div>') == ' <div>kept</div>'

    restricted = TextileParser(restricted=True)
    assert restricted.parse(' <div>escaped</div>') == ' &lt;div&gt;escaped&lt;/div&gt;'


def test_parse_leading_space_inline_markup():
    parser = TextileParser()
    assert parser.parse(' *Note:* see "the docs":/docs -- it\'s @a < b@') == (
        ' <strong>Note:</strong> see <a href="/docs">the docs</a> &#8212; it&#8217;s '
        '<code>a &lt; b</code>'
    )
    # The line keeps its place between paragraphs and gets no `<p>` or `<br />`
    assert parser.parse('Before\n\n one *two*\n _three_\nfour\n\nAfter') == (
        '<p>Before</p>\n\n one <strong>two</strong>\n <em>three</em>\nfour\n\n<p>After</p>'
    )

    restricted = TextileParser(restricted=True)
    assert restricted.parse(' *a* <b>c</b>') == ' <strong>a</strong> &lt;b&gt;c&lt;/b&gt;'


def test_parse_leading_space_note_refs():
    parser = TextileParser(link_prefix='x-')
    assert parser.parse(' See[1]\n\nfn1. Footnote') == (
        ' See<sup class="footnote" id="fnrevx-1"><a href="#fnx-1">1</a></sup>\n\n'
        '<p class="footnote" id="fnx-1"><sup>1</sup> Footnote</p>'
    )
    # The note used to be left out, because nothing seemed to refer to it
    assert '</span>Endnote</li>' in parser.parse(' See[#n]\n\nnote#n. Endnote\n\nnotelist.')


def test_parse_leading_space_raw_html_unchanged():
    parser = TextileParser()
    source = ' <pre><code>\n  *a* < "b"\n </code></pre>'
    assert parser.parse(source) == source


def test_parse_lite_mode():
    parser = TextileParser(lite=True, html_type='html5')
    assert parser.parse('h1. Not a heading\n\nbq. Still a quote') == (
        '<p>h1. Not a heading</p>\n\n<blockquote>\n\t<p>Still a quote</p>\n</blockquote>'
    )
    assert parser.parse('line1\nline2') == '<p>line1<br>\nline2</p>'


def test_parse_block_attributes_comprehensive():
    assert parse_block_attributes('') == {}
    assert parse_block_attributes('{color:red; }') == {'style': 'color:red;'}
    assert parse_block_attributes('{   }') == {}
    assert parse_block_attributes('{color:red}', restricted=True) == {}

    assert parse_block_attributes('[en-US]') == {'lang': 'en-US'}
    assert parse_block_attributes('[en-US]', restricted=True) == {'lang': 'en-US'}
    assert parse_block_attributes('[bad"lang]', restricted=True) == {}
    assert parse_block_attributes('[en-US-x-custom]', restricted=True) == {}
    assert parse_block_attributes('[en-US-x-custom]', restricted=False) == {'lang': 'en-US-x-custom'}

    assert parse_block_attributes('(myclass#myid)') == {'class': 'myclass', 'id': 'myid'}
    assert parse_block_attributes('(myclass#myid)', include_id=False) == {'class': 'myclass'}
    assert parse_block_attributes('(onlyclass)') == {'class': 'onlyclass'}
    assert parse_block_attributes('(#onlyid)') == {'id': 'onlyid'}
    assert parse_block_attributes('(bad!class)') == {}
    assert parse_block_attributes('(a#b#c)') == {'class': 'a'}
    assert parse_block_attributes('(a:b#c)') == {'id': 'c'}
    assert parse_block_attributes('(a:b)') == {}
    assert parse_block_attributes('(#bad!id)') == {}

    assert parse_block_attributes('((=^', element='td') == {
        'style': 'vertical-align:top; padding-left:2em; text-align:center;'
    }
    assert parse_block_attributes('))=') == {
        'style': 'padding-right:2em; text-align:center;'
    }
    assert parse_block_attributes('<>') == {'style': 'text-align:justify;'}
    assert parse_block_attributes('~>', element='td') == {
        'style': 'vertical-align:bottom; text-align:right;'
    }

    # Unclosed delimiters and ignored characters do not crash or loop
    assert parse_block_attributes('{unclosed') == {}
    assert parse_block_attributes('[unclosed') == {}
    assert parse_block_attributes('?unknown') == {}


def test_parser_linear_time_on_redos_payload():
    parser = TextileParser()
    payload = 'p' + '(' * 5000
    t0 = time.perf_counter()
    html = parser.parse(payload)
    dt = time.perf_counter() - t0
    limit = 5.0 if platform.python_implementation() == 'PyPy' else 1.0
    assert dt < limit
    assert html == f'<p>{payload}</p>'


def test_textile_parse_to_ast_api():
    from textile import Textile

    doc = Textile().parse_to_ast('Hello *world*')
    assert doc == Document(
        children=[
            Element(
                tag='p',
                children=[
                    TextNode('Hello '),
                    Element(tag='strong', children=[TextNode('world')]),
                ],
            )
        ]
    )
