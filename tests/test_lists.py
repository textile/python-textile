from textile import Textile


def test_lists():
    t = Textile()
    result = t.parse('* one\n* two\n* three')
    expect = '<ul>\n\t<li>one</li>\n\t<li>two</li>\n\t<li>three</li>\n</ul>'
    assert result == expect
