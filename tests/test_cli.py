import subprocess
import sys

import pytest

import textile
from textile.__main__ import main


def test_console_script():
    command = [sys.executable, '-m', 'textile', 'README.textile']
    result = subprocess.check_output(command).decode('utf-8')
    with open('tests/fixtures/README.txt') as f:
        expect = f.read()
    assert result == expect


def test_console_script_ast():
    command = [sys.executable, '-m', 'textile', '--ast', 'README.textile']
    result = subprocess.check_output(command).decode('utf-8')
    assert result.startswith('Document(blocks=')
    assert 'Element<h1>' in result
    assert 'Fragment' in result


def test_version_string():
    command = [sys.executable, '-m', 'textile', '-v']
    result = subprocess.check_output(command).decode('utf-8')
    assert result.strip() == textile.__version__


def test_main_in_process(tmp_path, capsys):
    src = tmp_path / 'sample.textile'
    out_html = tmp_path / 'out.html'
    out_ast = tmp_path / 'out.ast'
    src.write_text('h1. Hello *world*\n')

    main([str(src), str(out_html)])
    assert out_html.read_text() == '<h1>Hello <strong>world</strong></h1>'

    main(['--ast', str(src), str(out_ast)])
    assert out_ast.read_text() == (
        "Document(blocks=1)\n"
        "  Element<h1>\n"
        "    Text('Hello ')\n"
        "    Element<strong>\n"
        "      Text('world')\n"
    )

    with pytest.raises(SystemExit):
        main(['-v'])
    assert capsys.readouterr().out.strip() == textile.__version__


def test_main_stdin_stdout(monkeypatch, capsys):
    import io

    monkeypatch.setattr(sys, 'stdin', io.StringIO('Hello *stdin*'))
    main([])
    assert capsys.readouterr().out == '<p>Hello <strong>stdin</strong></p>'
