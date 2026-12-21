from textile import Textile


def test_glyphs():
    t = Textile(block_tags=False)

    assert t.parse("apostrophe's") == 'apostrophe&#8217;s'
    assert t.parse("back in '88") == 'back in &#8217;88'
    assert t.parse('foo ...') == 'foo &#8230;'
    assert t.parse('--') == '&#8212;'
    assert t.parse('FooBar[tm]') == 'FooBar&#8482;'
    assert t.parse("??Cat's Cradle?? by Vonnegut") == '<cite>Cat&#8217;s Cradle</cite> by Vonnegut'
