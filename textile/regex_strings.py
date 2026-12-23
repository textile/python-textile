from __future__ import annotations

try:
    # Use regex module for matching Unicode properties if installed,
    # otherwise fall back to building the uppercase character class in a loop.
    import regex as re  # noqa: F401

    upper_re_s = r'\p{Lu}'
    regex_snippets = {
        'acr': r'\p{Lu}\p{Nd}',
        'abr': r'\p{Lu}',
        'nab': r'\p{Ll}',
        'wrd': r'(?:\p{L}|\p{M}|\p{N}|\p{Pc})',
        'cur': r'\p{Sc}',
        'digit': r'\p{N}',
        'space': r'(?:\p{Zs}|\v)',
        'char': r'(?:[^\p{Zs}\v])',
    }
except ImportError:
    import re  # noqa: F401
    from sys import maxunicode

    upper_re_s = ''.join(chr(c) for c in range(maxunicode) if chr(c).isupper())
    regex_snippets = {
        'acr': rf'{upper_re_s}0-9',
        'abr': upper_re_s,
        'nab': r'a-z',
        'wrd': r'\w',
        # All codepoints identified as currency symbols by the Unicode standard.
        'cur': r'$¢-¥֏؋৲৳৻૱௹฿៛\u20a0-\u20cf\ua838﷼﹩＄￠￡￥￦',
        'digit': r'\d',
        'space': r'(?:\s|\v)',
        'char': r'\S',
    }

class_re_s = r'(?:\([^()\n]+\))'        # Don't allow classes/ids,
language_re_s = r'(?:\[[^\[\]\n]+\])'   # languages,
style_re_s = r'(?:\{[^{}\n]+\})'        # or styles to nest or span newlines

# Regex string matching class, style, and language attributes in any order
cls_re_s = (
    r'(?:'
    rf'{class_re_s}(?:{language_re_s}(?:{style_re_s})?|{style_re_s}(?:{language_re_s})?)?|'
    rf'{language_re_s}(?:{class_re_s}(?:{style_re_s})?|{style_re_s}(?:{class_re_s})?)?|'
    rf'{style_re_s}(?:{class_re_s}(?:{language_re_s})?|{language_re_s}(?:{class_re_s})?)?'
    r')?'
)

pnct_re_s = r'[-!"#$%&()*+,/:;<=>?@\'\[\\\]\.^_`{|}~]'
syms_re_s = '¤§µ¶†‡•∗∴◊♠♣♥♦'
