from __future__ import annotations

from urllib.request import urlopen


def getimagesize(url: str) -> tuple[int, int] | str | None:
    """Determine an image's ``(width, height)`` in pixels using Pillow.

    Returns a ``(width, height)`` tuple if detected, ``None`` if the response
    ends without a parseable image header, or ``''`` if Pillow is not installed
    or fetching fails.
    """
    try:
        from PIL import ImageFile
    except ImportError:
        return ''

    try:
        parser = ImageFile.Parser()
        with urlopen(url) as response:
            while True:
                chunk = response.read(1024)
                if not chunk:
                    break
                parser.feed(chunk)
                if parser.image:
                    return parser.image.size
    except (OSError, ValueError):
        return ''
    return None
