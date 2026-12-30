from liberty_basic.errors import LBCompileError
from liberty_basic.lexer import LABEL, NUMBER, OP, STRING, tokenize


def kinds(source):
    return [
        (token.kind, token.value)
        for token in tokenize(source)
        if token.kind not in ("newline", "eof")
    ]


def test_words_are_folded_to_lowercase():
    assert kinds("PRINT X$") == [("ident", "print"), ("ident", "x$")]


def test_numbers_and_strings():
    tokens = tokenize('10 x = 1.5 + .25e2 : print "a""b"')
    values = [token.value for token in tokens if token.kind not in ("newline", "eof")]
    assert values[0] == 10.0
    assert 1.5 in values
    assert 25.0 in values
    assert 'a"b' in values


def test_comments_are_skipped():
    assert kinds("print 1 ' trailing comment\nrem another comment") == [
        ("ident", "print"),
        ("num", 1.0),
        ("ident", "rem"),
    ]


def test_rem_swallows_the_rest_of_its_line_even_with_quotes():
    assert kinds('print "a" : rem " these quotes!\nprint 2') == [
        ("ident", "print"),
        ("str", "a"),
        ("op", ":"),
        ("ident", "rem"),
        ("ident", "print"),
        ("num", 2.0),
    ]


def test_ampersand_word_is_menu_text():
    assert kinds('menu #1, &File') == [
        ("ident", "menu"),
        ("op", "#"),
        ("ident", "1"),
        ("op", ","),
        ("str", "&File"),
    ]


def test_labels_and_operators():
    tokens = tokenize("[my label] x <> 2")
    assert tokens[0].kind == LABEL
    assert tokens[0].value == "my label"
    assert any(token.kind == OP and token.value == "<>" for token in tokens)


def test_columns_and_lines_are_tracked():
    tokens = tokenize("a = 1\n  b = 2")
    second = [token for token in tokens if token.kind not in ("newline", "eof")][3:]
    assert second[0].line == 2
    assert second[0].col == 3


def test_unterminated_string_reports_line():
    try:
        tokenize('print "oops')
    except LBCompileError as error:
        assert error.line == 1
    else:  # pragma: no cover
        raise AssertionError("expected a syntax error")


def test_number_token_type():
    assert kinds("42") == [(NUMBER, 42.0)]
    assert kinds('"text"') == [(STRING, "text")]
