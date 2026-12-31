"""The Windows API calls that need no window, answered on every host.

A Liberty BASIC program written with a Windows form designer reaches into the API
long before it draws anything: it asks for the handle of the menu bar so it can
tick an item, polls a key, beeps, looks for the short form of a path, frees a
buffer the shell handed it.  None of those answers needs a widget, so they live
here: CALLDLL to ``user32``, ``kernel32``, ``shell32`` and ``ole32`` answers the
same way whether the port is running with wxPython, with another display, or with
no display at all.

Calls that do act on a window - ``SetWindowTextA``, ``MoveWindow``, ``ShowWindow``
- stay in :mod:`liberty_basic.winui`, which needs the wx widgets those calls name.
"""

from __future__ import annotations

DESKTOP_WINDOW = 0x0001_0000

_IDNO = 7


def _number(value: object) -> int:
    try:
        return int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _arg(values: list[tuple[str, object]], position: int) -> int:
    if position < len(values):
        return _number(values[position][1])
    return 0


def _get_parent(values: list[tuple[str, object]]) -> float:
    """The window a window sits in.

    ``HWND()`` names the frame here, so the frame is its own parent: the address
    a program keeps for retitling the form still names the form.
    """
    return float(_arg(values, 0))


def _get_menu(values: list[tuple[str, object]]) -> float:
    handle = _arg(values, 0)
    return float(handle) if handle else 0.0


def _get_sub_menu(values: list[tuple[str, object]]) -> float:
    """A menu handle for one drop-down, numbered so its items can be named."""
    menu = _arg(values, 0)
    if not menu:
        return 0.0
    return float(menu * 32 + _arg(values, 1) + 1)


def _get_menu_item_id(values: list[tuple[str, object]]) -> float:
    return float(_arg(values, 1) + 1)


def _get_desktop_window(values: list[tuple[str, object]]) -> float:
    return float(DESKTOP_WINDOW)


def _message_box(values: list[tuple[str, object]]) -> float:
    """A message box the port shows itself, answering "no".

    The buttons a program puts on the box are not drawn anywhere without a
    window, so the answer is the quiet one: the program carries on as if the user
    declined, which is what a save prompt should do when nobody is there.
    """
    return float(_IDNO)


# --------------------------------------------------------------------- answers
# Every handler takes the CALLDLL arguments as (type, value) pairs, as
# liberty_basic.winui's do, and returns the number the function reports.


def _success(values: list[tuple[str, object]]) -> float:
    return 1.0


def _zero(values: list[tuple[str, object]]) -> float:
    return 0.0


HANDLERS = {
    "getparent": _get_parent,
    "getmenu": _get_menu,
    "getsubmenu": _get_sub_menu,
    "getmenuitemid": _get_menu_item_id,
    "getdesktopwindow": _get_desktop_window,
    "getactivewindow": _zero,
    "getfocus": _zero,
    "getasynckeystate": _zero,
    "getshortpathnamea": _zero,
    "checkmenuitem": _zero,
    "sendmessagea": _zero,
    "sendmessagew": _zero,
    "postmessagea": _zero,
    "createwindowexa": _zero,
    "shbrowseforfolder": _zero,
    "cotaskmemfree": _zero,
    "getwindowlonga": _zero,
    "setwindowlonga": _zero,
    "setwindowtexta": _success,
    "setwindowtextw": _success,
    "movewindow": _success,
    "showwindow": _zero,
    "destroywindow": _success,
    "sleep": _success,
    "gettickcount": _zero,
    "getmodulehandlea": _success,
    "messageboxa": _message_box,
    "messageboxw": _message_box,
    "messagebeep": _success,
    "enablewindow": _success,
    "initcommoncontrols": _success,
    "initcommoncontrolsex": _success,
    "getversionexa": _success,
    "registerwindowmessagea": _zero,
}

__all__ = ["DESKTOP_WINDOW", "HANDLERS"]
