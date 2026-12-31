"""Language features added for the Liberty BASIC 4 command reference."""

import time

import pytest

from liberty_basic import capture
from liberty_basic.errors import LBRuntimeError
from liberty_basic.parser import parse
from liberty_basic.program import Program
from liberty_basic.runtime import Interpreter, ProgramIO


def run(source: str, inputs: list[str] | None = None) -> ProgramIO:
    io = ProgramIO()
    pending = list(inputs or [])

    def read_line(prompt: str = "") -> str:
        io.write(prompt)
        return pending.pop(0) if pending else ""

    io.read_line = read_line  # type: ignore[assignment]
    Interpreter(parse(source), io).run()
    return io


def test_on_error_goto_and_err_values(tmp_path):
    io = run(
        """
        on error goto [oops]
        open "missing-file.txt" for input as #f
        print "not reached"
        end
[oops]
        print "err="; Err; " msg="; Err$
        """
    )
    assert io.get_text() == "err=53 msg=OS Error: No such file or directory\n"


def test_on_error_can_be_disabled_and_resume_retries():
    io = run(
        """
        on error goto [handler]
        value = 0
        print 10 / value
        print "after"
        end
[handler]
        print "caught"
        value = 5
        on error goto [none]
        resume
[none]
        print "unused"
        """
    )
    assert io.get_text() == "caught\n2\nafter\n"


def test_error_in_a_sub_unwinds_to_the_handler():
    io = run(
        """
        on error goto [handler]
        call explode
        end
[handler]
        print "caught "; Err
        end
sub explode
        print 1 / 0
end sub
        """
    )
    assert io.get_text() == "caught 11\n"


def test_read_data_and_restore_with_labels():
    source = """
    while word$ <> "end"
        read word$
        print word$;
    wend
    print ""
    word$ = ""
    restore [partTwo]
    while word$ <> "end"
        read word$
        print word$;
    wend
    print ""
    data "one", "two", "end"
[partTwo]
    data "three", "four", "end"
    """
    assert capture(source) == "onetwoend\nthreefourend\n"


def test_data_is_local_to_its_subroutine():
    source = """
    call show
    read a$
    print a$
    data "main"
    end
sub show
    read b$
    print b$
    data "sub"
end sub
    """
    assert capture(source) == "sub\nmain\n"


def test_read_past_the_end_of_data_raises():
    with pytest.raises(LBRuntimeError):
        capture('read a$, b$\ndata "only"')


def test_byref_parameters_write_back():
    source = """
    word$ = "hello"
    call shout word$
    print word$
    end
sub shout byref value$
    value$ = upper$(value$) + "!"
end sub
    """
    assert capture(source) == "HELLO!\n"


def test_single_and_double_dimensioned_sort():
    source = """
    dim names$(4)
    names$(0) = "delta"
    names$(1) = "alpha"
    names$(2) = "charlie"
    names$(3) = "bravo"
    sort names$(), 0, 3
    for i = 0 to 3
        print names$(i);
    next i
    print ""
    dim rows$(3, 2)
    rows$(0, 0) = "c" : rows$(0, 1) = "3"
    rows$(1, 0) = "a" : rows$(1, 1) = "1"
    rows$(2, 0) = "b" : rows$(2, 1) = "2"
    sort rows$(), 0, 2, 0
    for i = 0 to 2
        print rows$(i, 0);
    next i
    print ""
    sort rows$(), 0, 2, 1
    for i = 0 to 2
        print rows$(i, 0);
    next i
    """
    assert capture(source) == "alphabravocharliedelta\nabc\nabc"


def test_eval_and_eval_string():
    assert capture('print eval("2+3*4")\nprint eval$("upper$(""ab"")")') == "14\nAB\n"


def test_system_variables():
    text = capture('print version$\nprint len(platform$)>0\nprint len(defaultdir$)>0')
    assert text.startswith("4.04\n1\n1\n")


def test_lprint_buffers_until_dump():
    io = run('lprint "hello"\nlprint "world"\ndump\nlprint "later"\ndump')
    assert io.printer == ["hello\nworld\n", "later\n"]


def test_binary_file_round_trip(tmp_path):
    path = tmp_path / "data.bin"
    source = f"""
    open "{path}" for binary as #f
    print #f, "abcdefgh";
    print loc(#f)
    seek #f, 3
    print loc(#f)
    print lof(#f)
    print input$(#f, 2)
    close #f
    """
    assert capture(source) == "8\n3\n8\nde\n"
    assert path.read_bytes() == b"abcdefgh"


def test_random_access_fields(tmp_path):
    path = tmp_path / "records.dat"
    source = f"""
    open "{path}" for random as #r len = 20
    field #r, 10 as name$, 10 as city$
    name$ = "Ada" : city$ = "London"
    put #r, 1
    name$ = "Grace" : city$ = "New York"
    put #r, 2
    get #r, 1
    print name$; "|"; city$; "|"
    print ""
    gettrim #r, 2
    print name$; "|"; city$; "|"
    close #r
    """
    assert capture(source) == "Ada       |London    |\n\nGrace|New York|\n"


def test_files_kill_mkdir_rmdir_and_name(tmp_path):
    folder = tmp_path / "sub"
    source = f"""
    mkdir "{folder}"
    open "{folder}/a.txt" for output as #f
    print #f, "x"
    close #f
    files "{folder}", "*.txt", info$()
    print val(info$(0, 0))
    print info$(1, 0)
    name "{folder}/a.txt" as "{folder}/b.txt"
    files "{folder}", "b.txt", info$()
    print val(info$(0, 0))
    kill "{folder}/b.txt"
    files "{folder}", "b.txt", info$()
    print val(info$(0, 0))
    rmdir "{folder}"
    """
    assert capture(source) == "1\na.txt\n1\n0\n"
    assert not folder.exists()


def test_files_reports_subdirectories(tmp_path):
    (tmp_path / "inner").mkdir()
    (tmp_path / "keep.txt").write_text("hi")
    source = f"""
    files "{tmp_path}", "*", info$()
    print val(info$(0, 0)); " "; val(info$(0, 1))
    """
    assert capture(source) == "1 1\n"


def test_inputto_reads_up_to_a_delimiter(tmp_path):
    path = tmp_path / "tokens.txt"
    path.write_text("alpha,beta,gamma")
    source = f"""
    open "{path}" for input as #f
    print inputto$(#f, ",")
    print inputto$(#f, ",")
    close #f
    """
    assert capture(source) == "alpha\nbeta\n"


def test_number_formatting_helpers():
    source = """
    print dechex$(255)
    print hexdec("FF")
    print max(3, 9); " "; min(3, 9)
    print tab(5); "x"
    """
    assert capture(source) == "FF\n255\n9 3\n    x\n"


def test_bitwise_operators():
    assert capture("print 7 and 11\nprint 7 or 11\nprint 7 xor 11\nprint not 1") == (
        "3\n15\n12\n-2\n"
    )


def test_the_window_and_message_box_constants_a_form_program_uses():
    assert capture("print _MB_YESNOCANCEL or _MB_ICONQUESTION") == "35\n"
    assert capture("print _WM_SETTEXT; \" \"; _WM_GETTEXT; \" \"; _WM_DESTROY") == (
        "12 13 2\n"
    )
    assert capture("print _CW_USEDEFAULT > 0") == "1\n"


def test_out_reports_that_it_needs_windows():
    with pytest.raises(LBRuntimeError):
        capture("out 96, 1")


def test_calldll_answers_the_user32_calls_a_form_program_makes():
    printed = capture(
        'calldll #user32, "MessageBoxA", 0 as long, "Save?" as ptr, "Form" as ptr,'
        " _MB_ICONQUESTION as long, answer as long\n"
        "print answer\n"
    )
    assert printed == "7\n"


def test_printer_and_sound_statements_are_recorded():
    io = run(
        """
        printerdialog
        lprint "page one"
        dump
        beep
        playwave "ding.wav"
        playmidi "song.mid"
        stopmidi
        print printername$
        """
    )
    assert io.printer == ["page one\n"]
    assert io.sounds[0] == "beep"
    assert io.sounds[1] == "ding.wav"
    assert io.sounds[2] == "song.mid"
    assert io.sounds[3] == "stop"


def test_graphics_turtle_and_new_commands():
    from liberty_basic.graphics import NullGraphics, parse_commands

    backend = NullGraphics("t", 200, 100)
    backend.execute(
        parse_commands(
            'home; down; go 10; turn 90; go 10; north; west; south; east; up; '
            'ellipse 20 10; ellipsefilled 20 10; pie 20 10 0 90; piefilled 20 10 0 90; '
            'flush segment; delsegment segment; redraw segment; discard'
        )
    )
    assert backend.state.x == 110.0
    assert backend.state.y == 60.0
    assert backend.state.pen_down is False


def test_graphics_posxy_and_stringwidth_queries():
    backend_source = """
    open "chart" for graphics as #g
    print #g, "place 12 34"
    print #g, "posxy x y"
    print "pos="; x; ","; y
    close #g
    """
    assert capture(backend_source) == "pos=12,34\n"


def test_sprite_commands_are_tracked():
    source = """
    open "game" for graphics as #g
    print #g, "addsprite hero hero1 hero2"
    print #g, "spritexy hero 30 40"
    print #g, "spritevisible hero on"
    print #g, "spritemovexy hero 5 0"
    print #g, "drawsprites"
    print #g, "spritexy? hero sx sy"
    print "pos="; sx; ","; sy
    print #g, "cyclesprite hero 1"
    print #g, "spritetofront hero"
    print #g, "spritecollides hero list$"
    print "collisions=<"; list$; ">"
    close #g
    """
    assert capture(source) == "pos=35,40\ncollisions=<>\n"


def test_sprite_travel_fires_its_handler():
    from liberty_basic.graphics import NullGraphics, parse_commands

    backend = NullGraphics("t", 100, 100)
    backend.execute(parse_commands('addsprite s a; spritexy s 0 0; spritetravelxy s 20 0 5 [landed]'))
    for _ in range(10):
        backend.execute(parse_commands("drawsprites"))
    assert backend.take_event() == ("[landed]", "#graphics")


def test_window_position_and_size_variables():
    from gui_support import Runner

    source = """
    upperleftX = 10
    upperleftY = 20
    windowWidth = 300
    windowHeight = 200
    button #w.ok, "OK", [done], UL, 5, 5
    open "Placed" for window as #w
    wait
[done]
    close #w
    end
    """
    runner = Runner(source).start()
    window = runner.wait_for_window("w")
    assert (window.width, window.height) == (300, 200)
    assert window.position == (10, 20)
    runner.window("w").close_requested()
    runner.join()


def test_maphandle_renames_a_window():
    source = """
    open "first" for window as #one
    maphandle #one, #two
    #two "trapclose [bye]"
    close #two
    print "closed"
    end
[bye]
    print "bye"
    """
    assert capture(source) == "closed\n"


def test_stylebits_and_trace_are_accepted():
    assert capture("stylebits #w, 1, 2, 3, 4\ntrace 1\nprint \"ok\"") == "ok\n"


def test_readjoystick_sets_global_variables():
    assert capture("readjoystick 1\nprint joy1x; joy1y; joy1button1") == "000\n"


def test_rem_statement_is_a_remark():
    io = run(
        """
        rem the whole line is a remark
        total = 1 : rem and so is everything after the colon
        print total
        """
    )
    assert io.get_text() == "1\n"


def test_inp_reports_a_windows_only_error():
    with pytest.raises(LBRuntimeError) as info:
        run('print inp(96)')
    assert "Windows" in str(info.value)


def test_win32_constants_are_available_in_expressions():
    io = run(
        """
        print _ES_PASSWORD; _ES_RIGHT; _ES_LEFT
        print _WS_SYSMENU; _WS_THICKFRAME
        """
    )
    assert io.get_text() == "3220\n524288262144\n"


def test_using_formats_with_a_hash_template():
    io = run(
        """
        print "[####.##]"; using("####.##", 72.06); "["
        print "[######.##]"; using("######.##", 1234.56); "["
        print "[##]"; using("##", 2); "["
        print "[###.#]"; using("###.#", -5.25); "["
        """
    )
    assert io.get_text() == "[####.##]  72.06[\n[######.##]  1234.56[\n[##] 2[\n[###.#]-  5.2[\n"


def test_using_keeps_printf_templates_working():
    assert capture('print using("%.2f", 1.5)') == "1.50\n"


def test_instr_takes_the_documented_argument_order():
    io = run(
        """
        print instr("abcabc", "b")
        print instr("abcabc", "b", 3)
        print instr("abc", "z")
        print instr(3, "abcabc", "b")
        """
    )
    assert io.get_text() == "2\n5\n0\n5\n"


def test_mkdir_and_rmdir_return_error_codes(tmp_path):
    made = tmp_path / "sub"
    io = run(
        f"""
        print mkdir("{made}")
        print mkdir("{made}")
        print rmdir("{made}")
        print rmdir("{made}")
        """
    )
    assert io.get_text().split("\n")[:2] == ["0", "183"]
    assert io.get_text().split("\n")[2] == "0"
    assert io.get_text().split("\n")[3] != "0"


def test_style_and_key_constants_are_defined():
    io = run(
        """
        print _BS_RIGHT; " "; _LBS_SORT; " "; _SS_CENTER
        print _R2_COPYPEN; " "; _R2_NOTXORPEN
        print _VK_A; " "; _VK_F16; " "; _VK_RETURN; " "; _SW_HIDE
        """
    )
    assert io.get_text() == "512 2 1\n13 10\n65 127 13 0\n"


def test_popupmenu_uses_the_documented_form():
    io = run(
        """
        nomainwin
        popupmenu "&One", [one], |, "&Two", [two]
        print "shown"
        end
[one]
[two]
        """
    )
    assert io.get_text() == "shown\n"


def test_file_color_and_font_dialogs_compile_and_store():
    io = run(
        """
        filedialog "Open", "*.bas", chosen$
        colordialog "red", colour$
        fontdialog "arial 10", face$
        print "["; chosen$; "]"; colour$; " "; face$
        """
    )
    assert io.get_text() == "[]red arial 10\n"


def test_delsegment_needs_a_segment():
    with pytest.raises(LBRuntimeError) as info:
        capture('open "t" for graphics as #g\nprint #g, "delsegment"\nclose #g')
    assert "needs a segment" in str(info.value)


def test_text_commands_work_on_a_textbox():
    io = run(
        """
        textbox #w.name, 1, 1, 60, 20
        open "t" for window as #w
        #w.name "hello"
        print #w.name, "!lines lines"
        print #w.name, "!modified? flag$"
        print #w.name, "!contents? text$"
        print lines; " "; flag$; " "; text$
        close #w
        """
    )
    assert io.get_text() == "1 false hello\n"


def test_playwave_modes_are_forwarded():
    io = run(
        """
        playwave "ding.wav"
        playwave "ding.wav", sync
        playwave "ding.wav", async
        playwave "ding.wav", loop
        playwave ""
        """
    )
    assert io.sounds == [
        "ding.wav",
        "ding.wav (sync)",
        "ding.wav (async)",
        "ding.wav (loop)",
        "",
    ]
    assert io.wave_mode == ""


def test_playwave_rejects_unknown_modes():
    with pytest.raises(LBRuntimeError) as info:
        run('playwave "x.wav", backwards')
    assert "PLAYWAVE mode" in str(info.value)


def test_playmidi_reports_the_length_and_position():
    io = run(
        """
        playmidi "song.mid", howLong
        print howLong
        print midipos()
        stopmidi
        """
    )
    assert io.get_text() == "0\n0\n"
    assert io.sounds == ["song.mid", "stop"]


def test_mouse_and_key_variables_start_empty():
    io = run(
        """
        print mousex; " "; mousey
        print "["; inkey$; "]"
        """
    )
    assert io.get_text() == "0 0\n[]\n"


def test_inkey_and_mouse_follow_the_graphics_events():
    from gui_support import Runner

    runner = Runner(
        """
        open "t" for graphics as #g
        print #g, "when characterInput [gotKey]"
        wait 3000
        close #g
        end
[gotKey]
        print "key="; inkey$
        print "mouse="; mousex; ","; mousey
        end
        """
    ).start()
    backend = None
    for _ in range(400):
        handle = runner.interpreter.handles.get("g")
        if handle is not None and getattr(handle, "backend", None) is not None:
            backend = handle.backend
            break
        time.sleep(0.005)
    assert backend is not None, "the graphics window never opened"
    backend.note_mouse(37, 12)
    backend.note_key("A")
    backend.fire("[gotKey]")
    runner.join()
    assert runner.output() == "key=A\nmouse=37,12\n"


def test_hbmp_is_zero_without_a_bitmap():
    assert capture('print hbmp("missing")') == "0\n"
