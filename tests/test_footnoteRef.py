from textile import Textile


def test_footnoteRef():
    t = Textile()
    result = t.parse('foo[1]')
    expect = f'\t<p>foo<sup class="footnote" id="fnrev{t.linkPrefix}1"><a href="#fn{t.linkPrefix}1">1</a></sup></p>'
    assert expect == result
