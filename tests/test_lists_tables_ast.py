from textile.ast import Element, TextNode
from textile.attributes import parse_block_attributes
from textile.lists import parse_list_block
from textile.parser import TextileParser
from textile.tables import is_table_block, parse_table_block


def test_unordered_and_nested_lists():
    parser = TextileParser()
    text = (
        '*(nav) First\n'
        '** Nested A\n'
        '*** Deep\n'
        '** Nested B\n'
        '*(active) Second\n'
        'continued line'
    )
    html = parser.parse(text)
    assert html == (
        '\t<ul class="nav">'
        '<li>First<ul><li>Nested A<ul><li>Deep</li></ul></li><li>Nested B</li></ul></li>'
        '<li class="active">Second<br />\ncontinued line</li>'
        '</ul>'
    )


def test_ordered_lists_start_continuation_and_type_switch():
    parser = TextileParser()
    text = (
        '#5 Five\n'
        '# Six\n'
        '* Bullet at level 1\n'
        '## Nested ordered\n\n'
        '#_ Continued\n'
        '# Next'
    )
    html = parser.parse(text)
    assert html == (
        '\t<ol start="5"><li>Five</li><li>Six</li></ol>\n\n'
        '\t<ul><li>Bullet at level 1<ol><li>Nested ordered</li></ol></li></ul>\n\n'
        '\t<ol start="7"><li>Continued</li><li>Next</li></ol>'
    )

    # Standalone #_ with no prior ol starts cleanly without start="1"
    fresh = TextileParser()
    assert fresh.parse('#_ First') == '\t<ol><li>First</li></ol>'


def test_definition_lists_standard_and_redcloth():
    parser = TextileParser()
    std_dl = ';(terms) Term 1\n: Def *one*\n: Def two\n;; Subterm\n:: Subdef'
    assert parser.parse(std_dl) == (
        '\t<dl class="terms">'
        '<dt>Term 1</dt>'
        '<dd>Def <strong>one</strong></dd>'
        '<dd>Def two<dl><dt>Subterm</dt><dd>Subdef</dd></dl></dd>'
        '</dl>'
    )

    redcloth_dl = (
        '-(cls) Coffee := Hot beverage\n'
        '- Tea :=\n'
        'Line one\n'
        'Line two =:\n'
        '- EmptyEnd :=\n'
        'Body\n'
        '=:\n'
        'orphan line\n'
        '- Unclosed :=\n'
        'EOF body'
    )
    assert parser.parse(redcloth_dl) == (
        '\t<dl>'
        '<dt class="cls">Coffee</dt><dd>Hot beverage</dd>'
        '<dt>Tea</dt><dd>Line one<br />\nLine two</dd>'
        '<dt>EmptyEnd</dt><dd>Body</dd>'
        '<dt>Unclosed</dt><dd><span class="caps">EOF</span> body</dd>'
        '</dl>'
    )


def test_parse_list_block_direct_default_ol_starts():
    nodes = parse_list_block('ignored\n# one\n# two', lambda s: [TextNode(s)])
    assert nodes == [
        Element(
            tag='ol',
            children=[
                Element(tag='li', children=[TextNode('one')]),
                Element(tag='li', children=[TextNode('two')]),
            ],
        )
    ]


def test_simple_table_and_row_attributes():
    parser = TextileParser()
    text = '(rowclass). |*one*|two|\n|a|b|'
    assert parser.parse(text) == (
        '\t<table>'
        '<tr class="rowclass"><td><strong>one</strong></td><td>two</td></tr>'
        '<tr><td>a</td><td>b</td></tr>'
        '</table>'
    )


def test_full_table_caption_colgroup_rowgroups_spans_and_multiline():
    parser = TextileParser()
    text = (
        'table(#dvds){border:1px}. Film list\n'
        '|=(cap). Films\n'
        '|:. \\2 100 | 200 |\n'
        '|:.\n'
        '|^.\n'
        '|_. Title |_. Year |\n'
        '|~.\n'
        '|\\2=. End |\n'
        '|-.\n'
        '|/2. Alpha |line 1\n'
        'line 2|\n'
        '|Beta|'
    )
    assert parser.parse(text) == (
        '\t<table style="border:1px;" id="dvds" summary="Film list">'
        '<caption class="cap">Films</caption>'
        '<colgroup><col span="2" width="100" /><col width="200" /></colgroup>'
        '<colgroup></colgroup>'
        '<thead><tr><th>Title </th><th>Year </th></tr></thead>'
        '<tfoot><tr><td style="text-align:center;" colspan="2">End </td></tr></tfoot>'
        '<tbody>'
        '<tr><td rowspan="2">Alpha </td><td>line 1<br />\nline 2</td></tr>'
        '<tr><td>Beta</td></tr>'
        '</tbody>'
        '</table>'
    )


def test_table_restricted_mode_strips_styles_keeps_alignment():
    parser = TextileParser(restricted=True)
    text = (
        'table{border:1px solid black}.\n'
        '|={color:gray}. Caption\n'
        '|_. header|_=. centered|\n'
        '|~. bottom|{background:red}. plain|'
    )
    assert parser.parse(text) == (
        '\t<table>'
        '<caption>Caption</caption>'
        '<tr><th>header</th><th style="text-align:center;">centered</th></tr>'
        '<tr><td style="vertical-align:bottom;">bottom</td><td>plain</td></tr>'
        '</table>'
    )


def test_table_helpers_and_edge_cases():
    assert not is_table_block('table. just one line')
    assert is_table_block('|=. Caption\n|a|')
    assert is_table_block('|:. 100\n|a|')
    assert is_table_block('|^.\n|_. H|')
    assert not is_table_block('plain paragraph')

    # Unterminated trailing row still flushes cleanly
    tbl = parse_table_block('|a|b', lambda s: [TextNode(s)])
    assert tbl == Element(
        tag='table',
        children=[
            Element(
                tag='tr',
                children=[
                    Element(tag='td', children=[TextNode('a')]),
                    Element(tag='td', children=[TextNode('b')]),
                ],
            )
        ],
    )

    # Row without leading pipe
    tbl_no_lead = parse_table_block('a|b|', lambda s: [TextNode(s)])
    assert tbl_no_lead.children[0].children[0] == Element(tag='td', children=[TextNode('a')])

    # Non-digit backslash / slash ignored cleanly
    assert parse_block_attributes('\\x/y', element='td') == {}
    assert parse_block_attributes('\\2/3', element='td') == {'colspan': '2', 'rowspan': '3'}
    assert parse_block_attributes('\\3 150', element='col') == {'span': '3', 'width': '150'}


def test_lite_mode_skips_lists_and_tables():
    parser = TextileParser(lite=True)
    assert parser.parse('* one\n* two') == '\t<p>* one<br />\n* two</p>'
    assert parser.parse('|a|b|') == '\t<p>|a|b|</p>'
