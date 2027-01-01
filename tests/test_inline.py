import platform
import time

from textile.ast import Element, HTMLRenderer, TextNode
from textile.inline import InlineParser, encode_url, human_readable_url, is_safe_url
from textile.parser import TextileParser


def _render_inline(text: str, **kwargs) -> str:
    nodes = InlineParser(**kwargs).parse(text)
    renderer = HTMLRenderer()
    return ''.join(renderer.render(n) for n in nodes)


def test_is_safe_url():
    assert is_safe_url('/relative/path')
    assert is_safe_url('https://example.com')
    assert is_safe_url('mailto:user@example.com', restricted=True)
    assert is_safe_url('tel:+1234567890', restricted=False)
    assert not is_safe_url('tel:+1234567890', restricted=True)
    assert not is_safe_url('javascript:alert(1)', restricted=True)
    assert not is_safe_url('javascript:alert(1)', restricted=False)


def test_all_span_tags():
    assert _render_inline('*strong*') == '<strong>strong</strong>'
    assert _render_inline('**bold**') == '<b>bold</b>'
    assert _render_inline('_em_') == '<em>em</em>'
    assert _render_inline('__italic__') == '<i>italic</i>'
    assert _render_inline('??cite??') == '<cite>cite</cite>'
    assert _render_inline('-deleted-') == '<del>deleted</del>'
    assert _render_inline('+inserted+') == '<ins>inserted</ins>'
    assert _render_inline('~sub~') == '<sub>sub</sub>'
    assert _render_inline('^sup^') == '<sup>sup</sup>'
    assert _render_inline('%span%') == '<span>span</span>'


def test_nested_and_attributed_spans():
    assert _render_inline('*_bold em_*') == '<strong><em>bold em</em></strong>'
    assert _render_inline('_*em bold*_') == '<em><strong>em bold</strong></em>'
    assert (
        _render_inline('%(bob)[en]{color:red}span *strong* and **bold**%')
        == '<span style="color:red;" class="bob" lang="en">span <strong>strong</strong> and <b>bold</b></span>'
    )
    assert (
        _render_inline('??:https://example.com quoted??')
        == '<cite cite="https://example.com">quoted</cite>'
    )
    # Max span depth honored
    assert _render_inline('*_text_*', max_span_depth=1) == '<strong>_text_</strong>'
    assert _render_inline('*a [_text_]*', max_span_depth=1) == '<strong>a [_text_]</strong>'


def test_bracketed_spans_and_boundaries():
    assert _render_inline('foo[*bar*]baz') == 'foo<strong>bar</strong>baz'
    assert _render_inline('foo_bar_baz') == 'foo_bar_baz'
    assert _render_inline('2*3*4') == '2*3*4'
    assert _render_inline('*not a span *') == '*not a span *'
    assert _render_inline('* not a span*') == '* not a span*'
    assert _render_inline('foo[*unclosed') == 'foo[*unclosed'
    assert _render_inline('foo[*a*b]bar') == 'foo[*a*b]bar'
    assert _render_inline('*a **b** c*') == '<strong>a <b>b</b> c</strong>'
    assert _render_inline('a *b** c') == 'a *b** c'
    assert _render_inline('*a *b') == '*a *b'
    assert _render_inline('a -- b') == 'a -- b'
    assert _render_inline('??:nospace??') == '<cite>:nospace</cite>'
    assert _render_inline('[x] y') == '[x] y'


def test_inline_code_and_notextile():
    assert _render_inline('@*not strong*@') == '<code>*not strong*</code>'
    assert _render_inline('@(python)x < y@') == '<code class="python">x &lt; y</code>'
    assert _render_inline('unclosed @code here @more') == 'unclosed @code here @more'
    assert _render_inline('foo@bar@baz') == 'foo@bar@baz'
    assert _render_inline('@a@b c@') == '<code>a@b c</code>'
    assert _render_inline('@@') == '<code></code>'
    assert _render_inline('@a \'b\' "c"@') == '<code>a &#39;b&#39; &quot;c&quot;</code>'
    assert _render_inline('a <br />b') == 'a <br />\nb'
    assert _render_inline('a <br />') == 'a <br />'
    assert _render_inline('!>pic.png!', html_type='html5') == '<img class="align-right" alt="" src="pic.png" />'

    assert _render_inline('==<em>raw</em>==') == '<em>raw</em>'
    assert _render_inline('==<em>raw</em>==', restricted=True) == '&lt;em&gt;raw&lt;/em&gt;'
    assert _render_inline('==unclosed') == '==unclosed'


def test_encode_and_human_readable_url():
    assert encode_url('https://user:pass@[::1]:8080/a b') == 'https://user:pass@[::1]:8080/a%20b'
    assert encode_url('https://user@example.com/path') == 'https://user@example.com/path'
    assert encode_url('http://:80/x') == 'http:///x'
    assert encode_url('/relative/(x)') == '/relative/%28x%29'
    assert human_readable_url('https://example.com/start') == 'example.com/start'
    assert human_readable_url('mailto:hi@example.com') == 'hi@example.com'
    assert human_readable_url('/plain/path') == '/plain/path'


def test_inline_raw_html_unrestricted():
    assert _render_inline('a <!-- comment --> b') == 'a <!-- comment --> b'
    assert _render_inline('a <!-- unclosed <!-- again') == 'a &lt;!-- unclosed &lt;!-- again'
    assert _render_inline('<notextile>*raw*</notextile>') == '*raw*'
    assert _render_inline('<notextile>unclosed <notextile>two') == '<notextile>unclosed <notextile>two'
    assert _render_inline('<code>a < b</code>') == '<code>a &lt; b</code>'
    assert _render_inline('<code>unclosed <code>two') == '<code>unclosed <code>two'
    assert _render_inline('<b>bold</b> and 1 < 2') == '<b>bold</b> and 1 &lt; 2'


def test_links_titles_attributes_brackets_and_punct():
    assert _render_inline('"Example":https://example.com.') == (
        '<a href="https://example.com">Example</a>.'
    )
    assert _render_inline('"Wiki":https://en.wikipedia.org/wiki/Foo_(bar).') == (
        '<a href="https://en.wikipedia.org/wiki/Foo_%28bar%29">Wiki</a>.'
    )
    assert _render_inline('"$":https://textpattern.com/start') == (
        '<a href="https://textpattern.com/start">textpattern.com/start</a>'
    )
    assert _render_inline('"(ext)Click *here*(Go now)":https://example.com', rel='nofollow') == (
        '<a class="ext" href="https://example.com" title="Go now" rel="nofollow">'
        'Click <strong>here</strong></a>'
    )
    assert _render_inline('["Bracketed":https://example.com/a(1)]') == (
        '<a href="https://example.com/a%281%29">Bracketed</a>'
    )
    # Invalid / incomplete links fall back to plain text
    assert _render_inline('"no url":') == '"no url":'
    assert _render_inline('"punct only":...') == '"punct only":...'
    assert _render_inline('"":https://example.com') == '"":https://example.com'
    assert _render_inline('["unclosed":https://example.com') == (
        '[<a href="https://example.com">unclosed</a>'
    )
    assert _render_inline('["empty url":]') == '["empty url":]'
    assert _render_inline('"unterminated quote') == '"unterminated quote'
    assert _render_inline('"":https://example.com "ok":https://example.com') == (
        '"":https://example.com <a href="https://example.com">ok</a>'
    )
    assert _render_inline('"label()":https://example.com') == (
        '<a href="https://example.com">label()</a>'
    )


def test_links_and_spans_xss_safety():
    # Attribute breakout in inline lang/cite is safely escaped or dropped
    assert (
        _render_inline('_[x"onmouseover="alert(1)]hover me_', restricted=True)
        == '<em>hover me</em>'
    )
    assert (
        _render_inline('??:http://example.com/"onmouseover="alert(1) hover??', restricted=True)
        == '<cite cite="http://example.com/&quot;onmouseover=&quot;alert(1)">hover</cite>'
    )
    # javascript: URLs are rejected
    assert _render_inline('"bad":javascript:alert(1)', restricted=True) == '"bad":javascript:alert(1)'
    assert _render_inline('["bad":javascript:alert(1)]', restricted=True) == '["bad":javascript:alert(1)]'
    # Inline styles dropped in restricted mode
    assert _render_inline('*{color:red}hi*', restricted=True) == '<strong>hi</strong>'


def test_images_and_linked_images():
    assert _render_inline('!pic.png!') == '<img alt="" src="pic.png" />'
    assert _render_inline('!<(photo)pic.png(My photo)!') == (
        '<img align="left" class="photo" alt="My photo" src="pic.png" title="My photo" />'
    )
    assert _render_inline('!pic.png!:https://example.com.', rel='noopener') == (
        '<a href="https://example.com" rel="noopener"><img alt="" src="pic.png" /></a>.'
    )
    assert _render_inline('!pic.png!:https://example.com') == (
        '<a href="https://example.com"><img alt="" src="pic.png" /></a>'
    )
    assert _render_inline('[!pic.png!:https://example.com]', rel='nofollow') == (
        '<a href="https://example.com" rel="nofollow"><img alt="" src="pic.png" /></a>'
    )
    assert _render_inline('[!pic.png!:https://example.com]') == (
        '<a href="https://example.com"><img alt="" src="pic.png" /></a>'
    )
    assert _render_inline('[!pic.png!:https://example.com') == (
        '[<a href="https://example.com"><img alt="" src="pic.png" /></a>'
    )
    assert _render_inline('[!pic.png!:javascript:alert(1)]', restricted=True) == (
        '[<img alt="" src="pic.png" />:javascript:alert(1)]'
    )
    assert _render_inline('[!pic.png!extra]') == '[<img alt="" src="pic.png" />extra]'
    assert _render_inline('!nonexistent_image.png!', get_sizes=True) == (
        '<img alt="" src="nonexistent_image.png" />'
    )
    assert _render_inline('"host":http://[2001:db8::1]') == (
        '<a href="http://[2001:db8::1]">host</a>'
    )
    # Unsafe or malformed images
    assert _render_inline('!javascript:alert(1)!', restricted=True) == '!javascript:alert(1)!'
    assert _render_inline('!pic.png!:javascript:alert(1)', restricted=True) == (
        '<img alt="" src="pic.png" />:javascript:alert(1)'
    )
    assert _render_inline('!pic.png!: ') == '<img alt="" src="pic.png" />: '
    assert _render_inline('!unclosed') == '!unclosed'
    assert _render_inline('!!') == '!!'
    assert _render_inline('! space.png!') == '! space.png!'
    assert _render_inline('!(alt only)!') == '!(alt only)!'


def test_exclamation_marks_in_prose_are_not_images():
    # Two marks in one line do not turn the text between them into an image source
    text = 'use !important here, and !important there'
    assert _render_inline(text) == text
    # A mark in prose does not stop a later image from being recognized
    assert _render_inline('Attention ! See !pic.png(Alt text)!') == (
        'Attention ! See <img alt="Alt text" src="pic.png" title="Alt text" />'
    )
    # One space before the alt text is allowed and is not part of the source
    assert _render_inline('!pic.png (Alt text)!') == (
        '<img alt="Alt text" src="pic.png" title="Alt text" />'
    )


def test_url_reference_definitions_via_parser():
    parser = TextileParser()
    text = (
        'Visit "Python":py and see !logo!:py.\n\n'
        '[py]https://www.python.org\n'
        '[logo]/static/logo.png'
    )
    html = parser.parse(text)
    assert html == (
        '<p>Visit <a href="https://www.python.org">Python</a> and see '
        '<a href="https://www.python.org"><img alt="" src="/static/logo.png" /></a>.</p>'
    )

    # Document with only URL references produces empty output
    assert parser.parse('[only]https://example.com') == ''

    # Restricted parser ignores non-allowed URL ref schemes (e.g. file://)
    restricted_parser = TextileParser(restricted=True)
    assert restricted_parser.parse('"Local":doc\n\n[doc]file:///etc/passwd') == (
        '<p><a href="doc">Local</a></p>\n\n<p>[doc]file:///etc/passwd</p>'
    )


def test_inline_parser_ast_structure():
    nodes = InlineParser().parse('Hi *there*')
    assert nodes == [
        TextNode('Hi '),
        Element(tag='strong', children=[TextNode('there')]),
    ]


def test_inline_linear_time_on_redos_payloads():
    parser = TextileParser(restricted=True)
    is_pypy = platform.python_implementation() == 'PyPy'
    repeats = 2500 if is_pypy else 10000
    limit = 10.0 if is_pypy else 2.0

    # GHSA-w37v-x74v-wfx8 / Issue #92 payloads
    for payload in ('a *b ' * repeats, '*_@[]"' * repeats):
        t0 = time.perf_counter()
        result = parser.parse(payload)
        dt = time.perf_counter() - t0
        assert dt < limit
        assert result.startswith('<p>')
