from textile import Textile


def test_span():
    t = Textile(block_tags=False)
    result = t.parse('hello %(bob)span *strong* and **bold**% goodbye')
    expect = 'hello <span class="bob">span <strong>strong</strong> and <b>bold</b></span> goodbye'
    assert result == expect

    result = t.parse('%:http://domain.tld test%')
    expect = '<span cite="http://domain.tld">test</span>'
    assert result == expect

    t = Textile(block_tags=False)
    t.max_span_depth = 2
    result = t.parse('_-*test*-_')
    expect = '<em><del>*test*</del></em>'
    assert result == expect
