"""Drive a windowed Liberty BASIC program from a test, without a display."""

from __future__ import annotations

import threading
import time

from liberty_basic.parser import parse
from liberty_basic.runtime import Interpreter, ProgramIO


class Runner:
    """Runs a program on a worker thread and injects user actions into it."""

    def __init__(
        self,
        source: str,
        inputs: list[str] | None = None,
        program_dir: str | None = None,
    ):
        self.io = ProgramIO()
        self.pending_inputs = list(inputs or [])
        io = self.io

        def read_line(prompt: str = "") -> str:
            io.write(prompt)
            return self.pending_inputs.pop(0) if self.pending_inputs else ""

        io.read_line = read_line  # type: ignore[assignment]
        self.interpreter = Interpreter(parse(source), io, program_dir=program_dir)
        self.error: BaseException | None = None
        self.thread = threading.Thread(target=self._run, name="lb-test", daemon=True)

    def _run(self) -> None:
        try:
            self.interpreter.run()
        except BaseException as error:  # noqa: BLE001 - reported by join()
            self.error = error

    def start(self) -> "Runner":
        self.thread.start()
        return self

    def wait_for_window(self, name: str, timeout: float = 5.0):
        deadline = time.monotonic() + timeout
        key = name.lower().lstrip("#")
        while time.monotonic() < deadline:
            handle = self.interpreter.handles.get(key)
            if handle is not None:
                return handle.window
            if not self.thread.is_alive():
                raise AssertionError(
                    f"program finished before #{name} opened: {self.error!r}"
                    f" output={self.output()!r}"
                )
            time.sleep(0.005)
        raise AssertionError(f"#{name} did not open within {timeout}s")

    def window(self, name: str):
        handle = self.interpreter.handles.get(name.lower().lstrip("#"))
        assert handle is not None, f"#{name} is not open"
        return handle.window

    def click(self, window: str, control: str) -> None:
        self.window(window).click(control)

    def control(self, window: str, control: str):
        return self.window(window).control(control)

    def join(self, timeout: float = 5.0) -> None:
        self.thread.join(timeout)
        if self.thread.is_alive():
            raise AssertionError(f"program did not finish; output={self.output()!r}")
        if self.error is not None:
            raise self.error

    def output(self) -> str:
        return self.io.get_text()


def run_with_events(source: str) -> Runner:
    return Runner(source).start()
