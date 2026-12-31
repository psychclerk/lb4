"""The Windows API answers that need no window.

A form program asks user32 for its menu handles, beeps, frees a shell buffer and
polls a key long before it draws anything.  Those calls are answered here rather
than by a widget, so they work with no display and on every host.
"""

from __future__ import annotations

import pytest

from liberty_basic import capture
from liberty_basic.errors import LBRuntimeError
from liberty_basic.win32api import DESKTOP_WINDOW, HANDLERS
from liberty_basic.winapi import (
    SHIMMED_LIBRARIES,
    call_windows_api,
    is_windows,
    window_shim,
)


def answer(function: str, *values: object) -> float:
    return call_windows_api("user32", function, [("long", value) for value in values])


def test_a_frame_is_its_own_parent():
    assert answer("GetParent", 1234) == 1234
    assert capture(
        'calldll #user32, "GetParent", 77 as long, parent as long\nprint parent\n'
    ) == "77\n"


def test_menu_handles_can_be_walked_to_a_menu_item():
    menu = answer("GetMenu", 99)
    sub_menu = answer("GetSubMenu", menu, 4)
    assert menu and sub_menu
    assert sub_menu != menu
    assert answer("GetMenuItemID", sub_menu, 3) == 4


def test_the_quiet_answers_keep_a_headless_form_out_of_dialogs():
    assert answer("GetActiveWindow") == 0
    assert answer("GetFocus") == 0
    assert answer("GetAsyncKeyState", 45) == 0
    assert answer("MessageBoxA") == 7, "IDNO: a save prompt is declined"
    assert answer("CheckMenuItem") == 0
    assert answer("MessageBeep") == 1


def test_a_call_the_port_cannot_answer_is_an_error():
    with pytest.raises(LBRuntimeError) as info:
        answer("NoSuchCall")
    assert "has no function called" in str(info.value)


def test_the_libraries_a_form_program_names_are_shimmed():
    for library in ("user32", "comctl32", "shell32", "ole32", "kernel32"):
        assert library in SHIMMED_LIBRARIES
        shim = window_shim(library)
        if is_windows():
            assert shim is None, "Windows loads the real library"
        else:
            assert shim is not None


def test_every_handler_takes_the_calls_arguments():
    for name, handler in HANDLERS.items():
        assert handler([("long", 0), ("long", 0), ("long", 0)]) is not None, name


def test_the_desktop_window_is_a_handle_a_program_can_keep():
    assert answer("GetDesktopWindow") == DESKTOP_WINDOW
    assert DESKTOP_WINDOW != 0
