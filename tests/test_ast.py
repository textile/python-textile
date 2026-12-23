import pytest

from textile.ast import Document, Element, Fragment, HTMLRenderer, RawHTMLNode, TextNode, format_ast


def test_render_text_node_escapes_html():
    renderer = HTMLRenderer()
    node = TextNode('1 < 2 & 3 > 0 "quoted"')
    assert renderer.render(node) == '1 &lt; 2 &amp; 3 &gt; 0 "quoted"'


def test_render_raw_html_node_passthrough():
    renderer = HTMLRenderer()
    node = RawHTMLNode('&#8220;hello&#8221;')
    assert renderer.render(node) == '&#8220;hello&#8221;'


def test_render_element_and_nested_children():
    renderer = HTMLRenderer()
    doc = Document(
        children=[
            Element(
                tag='p',
                attributes={'class': 'intro'},
                children=[
                    TextNode('Hello '),
                    Element(tag='strong', children=[TextNode('world')]),
                    TextNode('!'),
                ],
            )
        ]
    )
    assert renderer.render(doc) == '<p class="intro">Hello <strong>world</strong>!</p>'


def test_render_attribute_escaping_prevents_breakout():
    renderer = HTMLRenderer()
    node = Element(
        tag='em',
        attributes={'lang': 'x"onmouseover="alert(1)', 'title': "a'b<c>&d"},
        children=[TextNode('hover me')],
    )
    assert (
        renderer.render(node)
        == '<em lang="x&quot;onmouseover=&quot;alert(1)" title="a&#39;b&lt;c&gt;&amp;d">hover me</em>'
    )


def test_render_void_elements_xhtml_and_html5():
    br = Element(tag='br')
    img = Element(tag='img', attributes={'src': 'pic.png', 'alt': 'A pic'})

    xhtml_renderer = HTMLRenderer(html_type='xhtml')
    assert xhtml_renderer.render(br) == '<br />'
    assert xhtml_renderer.render(img) == '<img src="pic.png" alt="A pic" />'

    html5_renderer = HTMLRenderer(html_type='html5')
    assert html5_renderer.render(br) == '<br>'
    assert html5_renderer.render(img) == '<img src="pic.png" alt="A pic">'


def test_render_sort_attributes():
    renderer = HTMLRenderer(sort_attributes=True)
    node = Element(tag='a', attributes={'title': 'hi', 'href': 'https://example.com', 'class': 'btn'})
    assert renderer.render(node) == '<a class="btn" href="https://example.com" title="hi"></a>'


def test_render_document_multiple_blocks_and_pre():
    renderer = HTMLRenderer()
    doc = Document(
        children=[
            Element(tag='h1', children=[TextNode('Title')]),
            Element(tag='p', children=[TextNode('Paragraph')]),
            Element(tag='pre', children=[TextNode('code\nblock')]),
            RawHTMLNode('<div>raw</div>'),
        ]
    )
    expect = '<h1>Title</h1>\n\n<p>Paragraph</p>\n\n<pre>code\nblock</pre>\n\n<div>raw</div>'
    assert renderer.render(doc) == expect


def test_render_document_without_indent():
    renderer = HTMLRenderer(indent='')
    doc = Document(children=[Element(tag='p', children=[TextNode('No tab')])])
    assert renderer.render(doc) == '<p>No tab</p>'


def test_render_document_custom_separators_fragment_and_table_other_child():
    renderer = HTMLRenderer()
    doc = Document(
        children=[
            Element(tag='h2', children=[TextNode('Head')]),
            Fragment(children=[TextNode('Intro:'), Element(tag='strong', children=[TextNode('ok')])]),
        ],
        separators=['\n\n\n\n'],
    )
    assert renderer.render(doc) == '<h2>Head</h2>\n\n\n\nIntro:<strong>ok</strong>'

    # Non-standard child directly inside table falls back cleanly
    tbl = Element(tag='table', children=[RawHTMLNode('<!-- note -->')])
    assert renderer.render(tbl, depth=0) == '<table>\n\t<!-- note -->\n</table>'


def test_renderer_invalid_html_type():
    with pytest.raises(ValueError, match='Unsupported html_type'):
        HTMLRenderer(html_type='html4')  # type: ignore[arg-type]


def test_renderer_unsupported_node_type():
    renderer = HTMLRenderer()
    with pytest.raises(TypeError, match='Unsupported AST node'):
        renderer.render('not a node')  # type: ignore[arg-type]


def test_format_ast():
    doc = Document(
        children=[
            Element(
                tag='p',
                attributes={'class': 'intro'},
                children=[
                    TextNode('Hello '),
                    Element(tag='strong', children=[TextNode('world')]),
                ],
            ),
            Fragment(children=[TextNode('Lead:'), RawHTMLNode('&#8212;')]),
        ],
        separators=['\n'],
    )
    assert format_ast(doc) == (
        "Document(blocks=2, separators=['\\n'])\n"
        "  Element<p> {'class': 'intro'}\n"
        "    Text('Hello ')\n"
        "    Element<strong>\n"
        "      Text('world')\n"
        "  Fragment\n"
        "    Text('Lead:')\n"
        "    RawHTML('&#8212;')"
    )

    simple = Document(children=[Element(tag='p', children=[TextNode('hi')])])
    assert format_ast(simple) == "Document(blocks=1)\n  Element<p>\n    Text('hi')"

    with pytest.raises(TypeError, match='Unsupported AST node'):
        format_ast('not a node')  # type: ignore[arg-type]
