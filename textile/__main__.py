from __future__ import annotations

import argparse
import sys

import textile
from textile.ast import format_ast


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint for converting Textile input to HTML or visualizing its AST."""
    prog = 'textile'
    description = (
        'A simple command line interface for textile module '
        'to convert textile input to HTML output.  This script '
        'accepts input as a file or stdin and can write out to '
        'a file or stdout.'
    )
    parser = argparse.ArgumentParser(prog=prog, description=description)
    parser.add_argument(
        '-v',
        '--version',
        action='store_true',
        help='show the version number and exit',
    )
    parser.add_argument(
        '--ast',
        action='store_true',
        help='output the parsed AST instead of rendered HTML',
    )
    parser.add_argument(
        'infile',
        nargs='?',
        help='a textile file to be converted (defaults to stdin)',
    )
    parser.add_argument(
        'outfile',
        nargs='?',
        help='write the output of infile to outfile (defaults to stdout)',
    )
    options = parser.parse_args(argv)

    if options.version:
        print(textile.VERSION)
        sys.exit()

    if options.infile is None or options.infile == '-':
        source = sys.stdin.read()
    else:
        with open(options.infile, encoding='utf-8') as f:
            source = f.read()

    if options.ast:
        output = format_ast(textile.Textile().parse_to_ast(source)) + '\n'
    else:
        output = textile.textile(source)

    if options.outfile is None or options.outfile == '-':
        sys.stdout.write(output)
    else:
        with open(options.outfile, 'w', encoding='utf-8') as f:
            f.write(output)


if __name__ == '__main__':  # pragma: no cover
    main()
