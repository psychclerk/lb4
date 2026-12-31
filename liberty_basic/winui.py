"""The window half of the Windows API, done with wxPython.

Liberty BASIC programs reach into ``user32`` to adjust the windows they already
own: ``SetWindowTextA`` retitles a button, ``MoveWindow``/``SetWindowPos`` move
and resize a dialog, ``ShowWindow`` hides or shows it, ``DeleteMenu`` takes an
item out of the system menu.  Those windows exist here as wx objects, so the
calls can be honoured instead of refused: :class:`liberty_basic.winapi.
WindowsShim` looks the widget up by the number ``HWND()`` handed out and this
module does the work on the GUI thread.

Only the calls a program makes about its own windows are covered.  Anything else
keeps the honest "needs Liberty BASIC for Windows" error, because there is no
widget to act on.
"""

from __future__ import annotations

import wx

from .errors import LBRuntimeError
from .wxgfx import call_in_main_thread
from .wxwidgets import (
    control_for_handle,
    forget_handle,
    widget_for_handle,
    window_for_handle,
)

_WM_HIDE = 0
_MF_BYCOMMAND = 0x0000
_MF_BYPOSITION = 0x0400

_SB_HORZ = 0
_SB_VERT = 1

_SYSTEM_MENU_STYLES = {
    2: ~(wx.RESIZE_BORDER | wx.MAXIMIZE_BOX),
    3: ~wx.MINIMIZE_BOX,
    4: ~wx.MAXIMIZE_BOX,
    6: ~wx.CLOSE_BOX,
}


def available() -> bool:
    """True when there is a display for the shim to act on."""
    try:
        return bool(wx.GetApp())
    except Exception:  # pragma: no cover - wx not usable here
        return False


def _number(value: object) -> int:
    try:
        return int(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0


def _text(value: object) -> str:
    return "" if value is None else str(value)


def _widget(handle: object) -> wx.Window | None:
    """The widget a CALLDLL names, or None when it names something else.

    The real call answers 0 and does nothing for a handle that is not a window,
    so a program that passes 0 or a handle from another program carries on.
    """
    return widget_for_handle(_number(handle))


def _set_text(values: list[tuple[str, object]]) -> float:
    handle = values[0][1]
    text = _text(values[1][1])

    def apply() -> None:
        widget = _widget(handle)
        if widget is None:
            return
        if isinstance(widget, wx.TopLevelWindow):
            widget.SetTitle(text)
        else:
            widget.SetLabel(text)
        owner = control_for_handle(handle)
        if owner is not None:
            _, control = owner
            control.label = text
            if getattr(control, "kind", "") in ("textbox", "texteditor"):
                control.text = text

    call_in_main_thread(apply)
    return 1.0


def _place(
    handle: object, x: object, y: object, width: object, height: object, function: str
) -> None:
    """Move and resize what a handle names, keeping an open window in step.

    A program resizes its own window this way, to make room for a control it
    placed beyond the window it opened; the window model has to grow with the
    frame, or a later refresh puts the control back out of sight.
    """
    widget = _widget(handle)
    if widget is None:
        return
    window = window_for_handle(handle)
    renderer = getattr(window, "renderer", None) if window is not None else None
    if isinstance(widget, wx.TopLevelWindow) and hasattr(renderer, "sync_size"):
        window.width = max(1, _number(width))
        window.height = max(1, _number(height))
        window.position = (_number(x), _number(y))
        renderer.sync_size(window)
        return
    widget.Move(widget.FromDIP(wx.Point(_number(x), _number(y))))
    size = wx.Size(max(1, _number(width)), max(1, _number(height)))
    widget.SetSize(widget.FromDIP(size))
    widget.Refresh()


def _move_window(values: list[tuple[str, object]]) -> float:
    handle, x, y, width, height = (value for _, value in values[:5])

    def apply() -> None:
        _place(handle, x, y, width, height, "MoveWindow")

    call_in_main_thread(apply)
    return 1.0


def _set_window_pos(values: list[tuple[str, object]]) -> float:
    handle, _after, x, y, width, height = (value for _, value in values[:6])

    def apply() -> None:
        _place(handle, x, y, width, height, "SetWindowPos")

    call_in_main_thread(apply)
    return 1.0


def _show_window(values: list[tuple[str, object]]) -> float:
    handle = values[0][1]
    command = _number(values[1][1]) if len(values) > 1 else 1

    def apply() -> None:
        widget = _widget(handle)
        if widget is None:
            return
        widget.Show(command != _WM_HIDE)
        if command != _WM_HIDE:
            widget.Raise()

    call_in_main_thread(apply)
    return 1.0


def _get_system_menu(values: list[tuple[str, object]]) -> float:
    handle = _number(values[0][1]) if values else 0
    if not handle or widget_for_handle(handle) is None:
        return 0.0
    return float(handle)


def _get_menu_item_id(values: list[tuple[str, object]]) -> float:
    menu = _number(values[0][1]) if values else 0
    if not menu or widget_for_handle(menu) is None:
        return 0.0
    return float(_number(values[1][1]) + 1 if len(values) > 1 else 0)


def _delete_menu(values: list[tuple[str, object]]) -> float:
    menu = _number(values[0][1]) if values else 0
    item = _number(values[1][1]) if len(values) > 1 else 0
    flags = _number(values[2][1]) if len(values) > 2 else _MF_BYCOMMAND
    if not menu or widget_for_handle(menu) is None:
        return 0.0
    if flags & _MF_BYPOSITION:
        index = item
    else:
        index = item - 1
    style_off = _SYSTEM_MENU_STYLES.get(index)
    if style_off is None:
        return 1.0

    def apply() -> None:
        widget = _widget(menu)
        if widget is None:
            return
        frame = widget.GetTopLevelParent() or widget
        frame.SetWindowStyle(frame.GetWindowStyle() & style_off)

    call_in_main_thread(apply)
    return 1.0


def _show_scroll_bar(values: list[tuple[str, object]]) -> float:
    return 1.0


def _init_common_controls(values: list[tuple[str, object]]) -> float:
    return 1.0


HANDLERS = {
    "setwindowtexta": _set_text,
    "setwindowtextw": _set_text,
    "movewindow": _move_window,
    "setwindowpos": _set_window_pos,
    "showwindow": _show_window,
    "getsystemmenu": _get_system_menu,
    "getmenuitemid": _get_menu_item_id,
    "deletemenu": _delete_menu,
    "showscrollbar": _show_scroll_bar,
    "initcommoncontrols": _init_common_controls,
    "initcommoncontrolsex": _init_common_controls,
}


def call(library: str, function: str, values: list[tuple[str, object]]) -> float:
    """Run one of the window calls on the widget the program passed HWND()."""
    handler = HANDLERS.get(function.lower())
    if handler is None:
        raise LBRuntimeError(f"{library!r} has no function called {function!r}")
    return float(handler(values))


def release_handle(handle: int) -> None:
    """Forget a window this shim can no longer act on."""
    forget_handle(handle)


__all__ = ["HANDLERS", "available", "call", "release_handle"]
