from textile.attributes import parse_block_attributes


def test_parse_attributes():
    assert parse_block_attributes('\\1', element='td') == {'colspan': '1'}
    assert parse_block_attributes('/1', element='td') == {'rowspan': '1'}
    assert parse_block_attributes('^', element='td') == {'style': 'vertical-align:top;'}
    assert parse_block_attributes('{color: blue}') == {'style': 'color: blue;'}
    assert parse_block_attributes('[en]') == {'lang': 'en'}
    assert parse_block_attributes('(cssclass)') == {'class': 'cssclass'}
    assert parse_block_attributes('(') == {'style': 'padding-left:1em;'}
    assert parse_block_attributes(')') == {'style': 'padding-right:1em;'}
    assert parse_block_attributes('<') == {'style': 'text-align:left;'}
    assert parse_block_attributes('(c#i)') == {'class': 'c', 'id': 'i'}
    assert parse_block_attributes('\\2 100', element='col') == {'span': '2', 'width': '100'}


def test_parse_attributes_edge_cases():
    assert parse_block_attributes('(:c#i)') == {'id': 'i'}
    assert parse_block_attributes('(<)') == {}
