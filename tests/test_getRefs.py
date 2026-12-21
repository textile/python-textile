from textile import Textile


def test_getRefs():
    t = Textile()
    result = t.parse('Visit "Google":Google\n\n[Google]http://www.google.com')
    assert result == '\t<p>Visit <a href="http://www.google.com">Google</a></p>'

    t2 = Textile()
    result = t2.parse('Get "files":ftp\n\n[ftp]ftp://example.com')
    assert result == '\t<p>Get <a href="ftp://example.com">files</a></p>'
