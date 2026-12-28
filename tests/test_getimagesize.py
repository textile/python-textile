import textile
from textile.utils import getimagesize


def test_getimagesize(tmp_path):
    png_path = tmp_path / 'sample.png'
    gif_path = tmp_path / 'sample.gif'
    txt_path = tmp_path / 'robots.txt'
    missing_path = tmp_path / 'missing.png'

    txt_path.write_text('User-agent: *\n', encoding='utf-8')

    try:
        from PIL import Image
    except ImportError:
        assert textile.utils.getimagesize(png_path.as_uri()) == ''
        return

    Image.new('RGB', (275, 95)).save(png_path, format='PNG')
    Image.new('RGB', (276, 110)).save(gif_path, format='GIF')

    assert textile.utils.getimagesize(png_path.as_uri()) == (275, 95)
    assert getimagesize(gif_path.as_uri()) == (276, 110)
    assert getimagesize(missing_path.as_uri()) == ''
    assert getimagesize(txt_path.as_uri()) is None
