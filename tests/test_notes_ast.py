from textile.parser import TextileParser


def test_footnotes_ref_and_definitions():
    parser = TextileParser(link_prefix='p')
    text = (
        'First[1], again[1], nolink[2!], unicode текст[3].\n\n'
        'fn1^. Backlinked note.\n\n'
        'fn2(custom#myid). Custom id note.\n\n'
        'fn3. Plain note.'
    )
    html = parser.parse(text)
    assert html == (
        '<p>First<sup class="footnote" id="fnrevp1"><a href="#fnp1">1</a></sup>, '
        'again<sup class="footnote"><a href="#fnp1">1</a></sup>, '
        'nolink<sup class="footnote" id="fnrevp2">2</sup>, '
        'unicode текст<sup class="footnote" id="fnrevp3"><a href="#fnp3">3</a></sup>.</p>\n\n'
        '<p class="footnote" id="fnp1"><sup><a href="#fnrevp1">1</a></sup> Backlinked note.</p>\n\n'
        '<p class="custom" id="myid"><sup id="fnp2">2</sup> Custom id note.</p>\n\n'
        '<p class="footnote" id="fnp3"><sup>3</sup> Plain note.</p>'
    )


def test_footnote_definition_before_reference():
    parser = TextileParser(link_prefix='x')
    text = 'fn1. Defined first.\n\nReferenced later[1].'
    assert parser.parse(text) == (
        '<p class="footnote" id="fnx1"><sup>1</sup> Defined first.</p>\n\n'
        '<p>Referenced later<sup class="footnote" id="fnrevx1"><a href="#fnx1">1</a></sup>.</p>'
    )


def test_footnote_inside_embedded_list_fragment():
    parser = TextileParser(link_prefix='f')
    text = 'See *note*[1] and ==raw==:\n* item'
    html = parser.parse(text)
    assert html == (
        'See <strong>note</strong><sup class="footnote" id="fnrevf1"><a href="#fnf1">1</a></sup> '
        'and raw:\n<ul>\n\t<li>item</li>\n</ul>'
    )


def test_auto_numbered_notes_and_notelist_modes():
    parser = TextileParser(link_prefix='n')
    text = (
        '[#a] and beta[(cls)#b!] and alpha again[#a] and missing[#missing]\n\n'
        'note#a. First *note*.\n\n'
        'note#a. Duplicate ignored.\n\n'
        'note#b!. No-backlink note.\n\n'
        'note#unused. Unreferenced note.\n\n'
        'notelist(notes)+.'
    )
    html = parser.parse(text)
    assert '<a href="#noten2"><span id="noterefn1">1</span></a>' in html
    assert '<sup class="cls"><span id="noterefn3">2</span></sup>' in html
    assert '<ol class="notes">' in html
    assert '<sup><a href="#noterefn1">a</a></sup> <sup><a href="#noterefn5">b</a></sup>' in html
    assert '<span id="noten2"> </span>First <strong>note</strong>.' in html
    assert 'Duplicate ignored' not in html
    assert '<li><span id="noten4"> </span>No-backlink note.</li>' in html
    assert 'Undefined Note [#missing].' in html
    assert '<li>Unreferenced note.</li>' in html


def test_notelist_caret_symbol_and_empty():
    parser = TextileParser(link_prefix='k')
    text = (
        'One[#x] and two[#x].\n\n'
        'note#x. Body.\n\n'
        'notelist^.\n\n'
        'notelist:†.'
    )
    html = parser.parse(text)
    # Caret mode: single backlink 'a'
    assert '<li><sup><a href="#noterefk1">a</a></sup><span id="notek2"> </span>Body.</li>' in html
    # Symbol mode: non-incrementing † for both backlinks
    assert (
        '<sup><a href="#noterefk1">†</a></sup> <sup><a href="#noterefk3">†</a></sup>' in html
    )

    # Empty notelist emits nothing
    assert TextileParser().parse('notelist.') == ''


def test_notes_skipped_in_code_pre_and_plain_brackets():
    parser = TextileParser(link_prefix='c')
    text = '@foo[1] [#a]@ and [plain] and [1] at start.\n\npre. bar[1] [#a]'
    html = parser.parse(text)
    assert '<code>foo[1] [#a]</code>' in html
    assert '[plain]' in html
    assert '<pre>bar[1] [#a]</pre>' in html
    # [1] preceded by space (not \S) is not a footnote ref
    assert 'and [1] at start.' in html
