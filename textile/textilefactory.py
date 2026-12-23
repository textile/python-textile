from __future__ import annotations

from typing import Any

from textile.ast import HTMLType
from textile.core import Textile


class TextileFactory:
    """Create a reusable configuration for processing multiple Textile strings."""

    def __init__(
        self,
        restricted: bool = False,
        lite: bool = False,
        sanitize: bool = False,
        noimage: bool | None = None,
        get_sizes: bool = False,
        html_type: HTMLType = 'xhtml',
    ) -> None:
        self.class_parms: dict[str, Any] = {}
        self.method_parms: dict[str, Any] = {}

        if lite and not restricted:
            raise ValueError('lite can only be enabled in restricted mode')

        if restricted:
            self.class_parms['restricted'] = True
            self.class_parms['lite'] = lite
            self.method_parms['rel'] = 'nofollow'

        if noimage is None:
            noimage = bool(restricted)

        self.class_parms['noimage'] = noimage
        self.method_parms['sanitize'] = sanitize
        self.class_parms['get_sizes'] = get_sizes

        if html_type not in ('xhtml', 'html5'):
            raise ValueError("html_type must be 'xhtml' or 'html5'")
        self.class_parms['html_type'] = html_type

    def process(self, text: str) -> str:
        """Parse *text* using the configured Textile options."""
        return Textile(**self.class_parms).parse(text, **self.method_parms)
