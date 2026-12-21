from textile import Textile


def test_table():
    t = Textile()
    result = t.parse('(rowclass). |one|two|three|\n|a|b|c|')
    expect = (
        '\t<table>\n'
        '\t\t<tr class="rowclass">\n'
        '\t\t\t<td>one</td>\n'
        '\t\t\t<td>two</td>\n'
        '\t\t\t<td>three</td>\n'
        '\t\t</tr>\n'
        '\t\t<tr>\n'
        '\t\t\t<td>a</td>\n'
        '\t\t\t<td>b</td>\n'
        '\t\t\t<td>c</td>\n'
        '\t\t</tr>\n'
        '\t</table>'
    )
    assert result == expect

    t = Textile(lite=True)
    result = t.parse('(lite). |one|two|three|\n|a|b|c|')
    expect = '\t<p>(lite). |one|two|three|<br />\n|a|b|c|</p>'
    assert result == expect
