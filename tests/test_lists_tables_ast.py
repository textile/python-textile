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
        '\t<ul class="nav">\n'
        '\t\t<li>First\n'
        '\t\t<ul>\n'
        '\t\t\t<li>Nested A\n'
        '\t\t\t<ul>\n'
        '\t\t\t\t<li>Deep</li>\n'
        '\t\t\t</ul></li>\n'
        '\t\t\t<li>Nested B</li>\n'
        '\t\t</ul></li>\n'
        '\t\t<li class="active">Second<br />\ncontinued line</li>\n'
        '\t</ul>'
    )


def test_ordered_lists_start_continuation_and_type_switch():
    parser = TextileParser()
    text = (
        '#5 Five\n'
        '# Six\n'
        '* Bullet at level 1\n'
        '## Nested ordered\n\n'
        '#_ Continued\n'
        '# Next\n\n'
        '#(hdr#list2).\n'
        '# Headered'
    )
    html = parser.parse(text)
    assert html == (
        '\t<ol start="5">\n\t\t<li>Five</li>\n\t\t<li>Six</li>\n\t</ol>\n\n'
        '\t<ul>\n\t\t<li>Bullet at level 1\n\t\t<ol>\n\t\t\t<li>Nested ordered</li>\n\t\t</ol></li>\n\t</ul>\n\n'
        '\t<ol start="7">\n\t\t<li>Continued</li>\n\t\t<li>Next</li>\n\t</ol>\n\n'
        '\t<ol class="hdr" id="list2">\n\t\t<li>Headered</li>\n\t</ol>'
    )

    # Standalone #_ with no prior ol sets start="1", and attribute-only #_./#5. headers work
    fresh = TextileParser()
    assert fresh.parse('#_ First') == '\t<ol start="1">\n\t\t<li>First</li>\n\t</ol>'
    assert fresh.parse('#_.\n# First') == '\t<ol start="1">\n\t\t<li>First</li>\n\t</ol>'
    assert fresh.parse('#4.\n# Four') == '\t<ol start="4">\n\t\t<li>Four</li>\n\t</ol>'
    assert fresh.parse('*.\n* Bullet') == '\t<ul>\n\t\t<li>Bullet</li>\n\t</ul>'
    # `*123 test*` is inline strong, not a list
    assert fresh.parse('*123 test*') == '\t<p><strong>123 test</strong></p>'


def test_definition_lists_standard_and_redcloth():
    parser = TextileParser()
    std_dl = ';(terms) Term 1\n: Def *one*\n: Def two\n;; Subterm\n:: Subdef'
    assert parser.parse(std_dl) == (
        '\t<dl class="terms">\n'
        '\t\t<dt>Term 1</dt>\n'
        '\t\t<dd>Def <strong>one</strong></dd>\n'
        '\t\t<dd>Def two\n'
        '\t\t<dl>\n'
        '\t\t\t<dt>Subterm</dt>\n'
        '\t\t\t<dd>Subdef</dd>\n'
        '\t\t</dl></dd>\n'
        '\t</dl>'
    )

    redcloth_dl = (
        '-(cls) Coffee := Hot beverage\n'
        '- Tea :=\n'
        'Line one\n'
        'Line two =:\n'
        '- TermA :=\n'
        '- TermB := Shared def\n'
        '- EmptyEnd :=\n'
        'Body\n'
        '=:\n'
        '- InlineMulti := First line\n'
        'Second line\n'
        '=:\n'
        'orphan line\n'
        '- Unclosed :=\n'
        'EOF body'
    )
    assert parser.parse(redcloth_dl) == (
        '\t<dl>\n'
        '\t\t<dt class="cls">Coffee</dt>\n'
        '\t\t<dd>Hot beverage</dd>\n'
        '\t\t<dt>Tea</dt>\n'
        '\t\t<dd>Line one<br />\nLine two</dd>\n'
        '\t\t<dt>TermA</dt>\n'
        '\t\t<dt>TermB</dt>\n'
        '\t\t<dd>Shared def</dd>\n'
        '\t\t<dt>EmptyEnd</dt>\n'
        '\t\t<dd>Body</dd>\n'
        '\t\t<dt>InlineMulti</dt>\n'
        '\t\t<dd>First line<br />\nSecond line</dd>\n'
        '\t\t<dt>Unclosed</dt>\n'
        '\t\t<dd><span class="caps">EOF</span> body</dd>\n'
        '\t</dl>'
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
        '\t<table>\n'
        '\t\t<tr class="rowclass">\n'
        '\t\t\t<td><strong>one</strong></td>\n'
        '\t\t\t<td>two</td>\n'
        '\t\t</tr>\n'
        '\t\t<tr>\n'
        '\t\t\t<td>a</td>\n'
        '\t\t\t<td>b</td>\n'
        '\t\t</tr>\n'
        '\t</table>'
    )


def test_full_table_caption_colgroup_rowgroups_spans_and_multiline():
    parser = TextileParser()
    text = (
        'table(#dvds){border:1px}. Film list\n'
        '|=(cap). Films |\n'
        '|:\\2. 100 | 200 ||\n'
        '|:. | 150 |\n'
        '|:\\3. 80 |\n'
        '|:.\n'
        '|:.\n'
        '|^.\n'
        '|_. Title |_. Year |\n'
        '|~.\n'
        '|\\2=. End |\n'
        '|-.\n'
        '|/2. Alpha |line 1\n'
        'line 2|\n'
        '|* cell item\n'
        '* cell item 2|'
    )
    html = parser.parse(text)
    assert '<table id="dvds" style="border:1px;" summary="Film list">' in html
    assert '<caption class="cap">Films</caption>' in html
    assert '<colgroup span="2" width="100">\n\t\t<col width="200" />\n\t\t<col />\n\t</colgroup>' in html
    assert '<colgroup span="3" width="80">\n\t</colgroup>' in html
    assert '<colgroup>\n\t</colgroup>' in html
    assert '<thead>\n\t\t<tr>\n\t\t\t<th>Title </th>\n\t\t\t<th>Year </th>\n\t\t</tr>\n\t</thead>' in html
    assert '<td colspan="2" style="text-align:center;">End </td>' in html
    assert '<td rowspan="2">Alpha </td>' in html
    assert '<li>cell item</li>' in html


def test_table_restricted_mode_strips_styles_keeps_alignment():
    parser = TextileParser(restricted=True)
    text = (
        'table{border:1px solid black}.\n'
        '|={color:gray}. Caption\n'
        '|_. header|_=. centered|\n'
        '|=. mid-table center|\n'
        '|~. bottom|{background:red}. plain|'
    )
    assert parser.parse(text) == (
        '\t<table>\n'
        '\t<caption>Caption</caption>\n'
        '\t\t<tr>\n'
        '\t\t\t<th>header</th>\n'
        '\t\t\t<th style="text-align:center;">centered</th>\n'
        '\t\t</tr>\n'
        '\t\t<tr>\n'
        '\t\t\t<td style="text-align:center;">mid-table center</td>\n'
        '\t\t</tr>\n'
        '\t\t<tr>\n'
        '\t\t\t<td style="vertical-align:bottom;">bottom</td>\n'
        '\t\t\t<td>plain</td>\n'
        '\t\t</tr>\n'
        '\t</table>'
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
