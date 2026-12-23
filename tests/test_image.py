from textile import Textile


def test_image():
    t = Textile()
    assert (
        t.parse('!/imgs/myphoto.jpg!:http://jsamsa.com')
        == '<p><a href="http://jsamsa.com"><img alt="" src="/imgs/myphoto.jpg" /></a></p>'
    )
    assert t.parse('!</imgs/myphoto.jpg!') == '<p><img align="left" alt="" src="/imgs/myphoto.jpg" /></p>'

    t = Textile(rel='nofollow')
    assert (
        t.parse('!/imgs/myphoto.jpg!:http://jsamsa.com')
        == '<p><a href="http://jsamsa.com" rel="nofollow"><img alt="" src="/imgs/myphoto.jpg" /></a></p>'
    )
