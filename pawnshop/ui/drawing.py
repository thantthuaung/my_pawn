# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Errors while drawing (11 Dec 2026, after the shop laptop's History table).

Drawing happens again and again (every repaint), so an error there used to open the error message
again the moment it was closed, and the app could not be used. Now a cell, a chip or a widget that
can't be drawn is left empty and the rest of the screen is drawn and keeps working. The first time an
error happens while drawing, staff see the usual message once (after the drawing, never inside it);
after that the same error is only written to the log, until the app starts again. Other errors
(collecting money, saving) still show the message each time (app.py).
"""
from __future__ import annotations

import functools
import logging
import traceback
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QPainter

log = logging.getLogger("pawnshop")

ERRORS: deque[str] = deque(maxlen=200)  # the latest errors while drawing, "KeyError: … (file.py:line)" (for the tests)
show_message: Callable[[], None] | None = None  # the app's friendly message (app.py sets it); None: none
_seen: dict[str, int] = {}  # each different error, and how many times it came
_showing = False


def _where(error: BaseException) -> str:
    frames = traceback.extract_tb(error.__traceback__)
    return f" ({Path(frames[-1].filename).name}:{frames[-1].lineno})" if frames else ""


def report(error: BaseException) -> None:
    """An error while drawing: the first time, logged in full and the message shown once; the same
    error again (the same kind, in the same place) only counted, with now and then a line in the
    log, until the app starts again."""
    where = _where(error)
    key = type(error).__name__ + where  # not its text, which may change on every row
    count = _seen.get(key, 0) + 1
    _seen[key] = count
    ERRORS.append(f"{type(error).__name__}: {error}{where}")
    if count == 1:  # its traceback as text: a log record keeping the error would keep its painter alive
        trace = "".join(traceback.format_exception(error)).rstrip()
        log.error("Error while drawing (left empty; from now on only written here)\n%s", trace)
        if show_message is not None:
            QTimer.singleShot(0, _show_once)  # after this drawing: never a dialog inside a paint
    elif count in (10, 100, 1_000) or count % 10_000 == 0:
        log.error("The same error while drawing, %d times: %s", count, key)
    traceback.clear_frames(error.__traceback__)  # the painter, the cell: freed now, never after their widget


def _show_once() -> None:
    global _showing
    if _showing or show_message is None:  # one message at a time
        return
    _showing = True
    try:
        show_message()
    finally:
        _showing = False


def safely(default: object = None) -> Callable:
    """For a drawing method (a model's data, a widget's paintEvent): an error is reported, and
    `default` given instead (an empty cell; nothing drawn)."""

    def wrap(method: Callable) -> Callable:
        @functools.wraps(method)
        def safe(*args: object, **kwargs: object) -> object:
            try:
                return method(*args, **kwargs)
            except Exception as error:  # noqa: BLE001 - the rest of the screen must still be drawn
                report(error)
                return default

        return safe

    return wrap


@contextmanager
def kept(painter: QPainter) -> Iterator[None]:
    """painter.save() … restore(), given back even when the drawing in between fails."""
    painter.save()
    try:
        yield
    finally:
        painter.restore()


@contextmanager
def guarded(painter: QPainter) -> Iterator[None]:
    """One cell or chip drawn with `painter`: its own state, given back however it ends; an error
    is reported and nothing more of that cell is drawn (History's cells look up first, so stay empty)."""
    with kept(painter):
        try:
            yield
        except Exception as error:  # noqa: BLE001 - the other cells must still be drawn
            report(error)


def forget() -> None:
    """Start again (the tests, between them)."""
    ERRORS.clear()
    _seen.clear()
