from textile import Textile


def test_image():
    t = Textile()
    assert (
        t.parse('!/imgs/myphoto.jpg!:http://jsamsa.com')
        == '\t<p><a href="http://jsamsa.com"><img alt="" src="/imgs/myphoto.jpg" /></a></p>'
    )
    assert t.parse('!</imgs/myphoto.jpg!') == '\t<p><img align="left" alt="" src="/imgs/myphoto.jpg" /></p>'

    t = Textile(rel='nofollow')
    assert (
        t.parse('!/imgs/myphoto.jpg!:http://jsamsa.com')
        == '\t<p><a href="http://jsamsa.com" rel="nofollow"><img alt="" src="/imgs/myphoto.jpg" /></a></p>'
    )
