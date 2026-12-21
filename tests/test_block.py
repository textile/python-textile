import textile


def test_block():
    t = textile.Textile()
    assert t.parse('h1. foobar baby') == '\t<h1>foobar baby</h1>'
    assert t.parse('bq. Hello BlockQuote') == '\t<blockquote>\n\t\t<p>Hello BlockQuote</p>\n\t</blockquote>'
    assert (
        t.parse('bq.:http://google.com Hello BlockQuote')
        == '\t<blockquote cite="http://google.com">\n\t\t<p>Hello BlockQuote</p>\n\t</blockquote>'
    )
    assert t.parse('bc. printf "Hello, World";') == '<pre><code>printf &quot;Hello, World&quot;;</code></pre>'
    assert t.parse('h1. foobar') == '\t<h1>foobar</h1>'


def test_block_tags_false():
    t = textile.Textile(block_tags=False)
    assert t.block_tags is False

    result = t.parse('test')
    expect = 'test'
    assert result == expect


def test_blockcode_extended():
    input = 'bc.. text\nmoretext\n\nevenmoretext\n\nmoremoretext\n\np. test'
    expect = '<pre><code>text\nmoretext\n\nevenmoretext\n\nmoremoretext</code></pre>\n\n\t<p>test</p>'
    t = textile.Textile()
    result = t.parse(input)
    assert result == expect


def test_blockcode_in_README():
    with open('README.textile') as f:
        readme = ''.join(f.readlines())
    result = textile.textile(readme)
    with open('tests/fixtures/README.txt') as f:
        expect = ''.join(f.readlines())
    assert result == expect


def test_blockcode_comment():
    input = '###.. block comment\nanother line\n\np. New line'
    expect = '\t<p>New line</p>'
    t = textile.Textile()
    result = t.parse(input)
    assert result == expect


def test_extended_pre_block_with_many_newlines():
    """Extra newlines in an extended pre block should not get cut down to only
    two."""
    text = '''pre.. word

another

word


yet anothe word'''
    expect = '''<pre>word

another

word


yet anothe word</pre>'''
    result = textile.textile(text)
    assert result == expect

    text = 'p. text text\n\n\nh1. Hello\n'
    expect = '\t<p>text text</p>\n\n\n\t<h1>Hello</h1>'
    result = textile.textile(text)
    assert result == expect
