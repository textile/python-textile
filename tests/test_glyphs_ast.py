import platform
import time

from textile.ast import Element, HTMLRenderer, RawHTMLNode, TextNode
from textile.glyphs import GlyphTransformer
from textile.parser import TextileParser


def test_smart_quotes_apostrophes_and_dashes():
    parser = TextileParser()
    assert parser.parse('Test "quotes".') == '\t<p>Test &#8220;quotes&#8221;.</p>'
    assert parser.parse("It's back in '88.") == '\t<p>It&#8217;s back in &#8217;88.</p>'
    assert parser.parse("('quoted')") == '\t<p>(&#8216;quoted&#8217;)</p>'
    assert parser.parse('Hello ["(Mum) & dad"]') == '\t<p>Hello [&#8220;(Mum) &amp; dad&#8221;]</p>'
    assert parser.parse('a -- b - c ...') == '\t<p>a &#8212; b &#8211; c &#8230;</p>'


def test_closing_quotes_after_inline_elements():
    parser = TextileParser()
    assert parser.parse('"An emphasised _word._" & "*A spanned phrase.*"') == (
        '\t<p>&#8220;An emphasised <em>word.</em>&#8221; &amp; '
        '&#8220;<strong>A spanned phrase.</strong>&#8221;</p>'
    )
    assert parser.parse("'_single_'") == '\t<p>&#8216;<em>single</em>&#8217;</p>'


def test_symbols_dimensions_and_fractions():
    parser = TextileParser()
    assert parser.parse('2x4 (c) (r) (tm) (1/4) (1/2) (3/4) (+/-)5(o)C') == (
        '\t<p>2&#215;4 &#169; &#174; &#8482; &#188; &#189; &#190; &#177;5&#176;C</p>'
    )


def test_acronyms_and_caps_xhtml_and_html5():
    xhtml_parser = TextileParser(html_type='xhtml')
    assert xhtml_parser.parse('What is AJAX(Asynchronous Javascript and XML), please?') == (
        '\t<p>What is <acronym title="Asynchronous Javascript and XML">'
        '<span class="caps">AJAX</span></acronym>, please?</p>'
    )
    assert xhtml_parser.parse("TXP(That's textpattern!) and HTMLs and QED!") == (
        '\t<p><acronym title="That&#8217;s textpattern!"><span class="caps">TXP</span></acronym> '
        'and <span class="caps">HTML</span>s and <span class="caps">QED</span>!</p>'
    )

    html5_parser = TextileParser(html_type='html5')
    assert html5_parser.parse('We use CSS(Cascading Style Sheets).') == (
        '\t<p>We use <abbr title="Cascading Style Sheets"><span class="caps">CSS</span></abbr>.</p>'
    )
    assert html5_parser.parse('Use CSS(Cascading Style Sheets)') == (
        '\t<p>Use <abbr title="Cascading Style Sheets"><span class="caps">CSS</span></abbr></p>'
    )
    assert html5_parser.parse('End with QED') == '\t<p>End with <span class="caps">QED</span></p>'


def test_glyphs_skip_code_pre_and_notextile():
    parser = TextileParser()
    assert parser.parse('@"raw" -- QED@') == '\t<p><code>"raw" -- QED</code></p>'
    assert parser.parse('pre. "raw" -- QED') == '<pre>&quot;raw&quot; -- QED</pre>'
    assert parser.parse('notextile. "raw" -- QED') == '"raw" -- QED'

    restricted = TextileParser(restricted=True)
    assert restricted.parse('notextile. "raw" <x> -- QED') == '"raw" &lt;x&gt; -- QED'
    assert restricted.parse('=="raw" <x> -- QED==') == '\t<p>"raw" &lt;x&gt; -- QED</p>'


def test_custom_glyph_definitions():
    parser = TextileParser(glyph_definitions={'quote_double_open': '&#8222;'})
    assert parser.parse('Test "quotes".') == '\t<p>Test &#8222;quotes&#8221;.</p>'


def test_glyph_transformer_direct_nodes():
    gt = GlyphTransformer()
    renderer = HTMLRenderer()

    raw = RawHTMLNode('<span>"untouched"</span>')
    assert gt.transform(raw) == raw

    single = gt.transform(TextNode('"hello"'))
    assert renderer.render(single) == '&#8220;hello&#8221;'

    multi = gt.transform(TextNode('Say QED now'))
    assert isinstance(multi, Element)
    assert renderer.render(multi) == '<span>Say <span class="caps">QED</span> now</span>'


def test_caps_linear_time_on_redos_payload():
    parser = TextileParser(restricted=True)
    is_pypy = platform.python_implementation() == 'PyPy'
    repeats = 4000 if is_pypy else 20000
    payload = 'ABCD ' * repeats
    t0 = time.perf_counter()
    html = parser.parse(payload)
    dt = time.perf_counter() - t0
    assert dt < (10.0 if is_pypy else 2.0)
    assert '<span class="caps">ABCD</span>' in html
