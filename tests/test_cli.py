"""Command line runner tests."""

from liberty_basic.cli import main


def test_eval_runs_code(capsys):
    assert main(["-e", 'print "from eval"']) == 0
    assert capsys.readouterr().out == "from eval\n"


def test_run_a_file(tmp_path, capsys):
    path = tmp_path / "p.bas"
    path.write_text("print 6 * 7", encoding="utf-8")
    assert main([str(path)]) == 0
    assert capsys.readouterr().out == "42\n"


def test_check_only(tmp_path, capsys):
    path = tmp_path / "p.bas"
    path.write_text("print 1", encoding="utf-8")
    assert main(["--check", str(path)]) == 0
    assert "ok" in capsys.readouterr().out


def test_dump_lists_instructions(tmp_path, capsys):
    path = tmp_path / "p.bas"
    path.write_text("print 1", encoding="utf-8")
    assert main(["--dump", "--check", str(path)]) == 0
    assert "Instr(print" in capsys.readouterr().out


def test_syntax_error_exit_code(tmp_path, capsys):
    path = tmp_path / "bad.bas"
    path.write_text("frobnicate", encoding="utf-8")
    assert main([str(path)]) == 1
    assert "Syntax error" in capsys.readouterr().err


def test_runtime_error_exit_code(tmp_path, capsys):
    path = tmp_path / "bad.bas"
    path.write_text("print 1/0", encoding="utf-8")
    assert main([str(path)]) == 1
    assert "division by zero" in capsys.readouterr().err


def test_missing_file():
    assert main(["/nonexistent/program.bas"]) == 2


def test_no_arguments_prints_help(capsys):
    assert main([]) == 2
    assert "usage" in capsys.readouterr().out
