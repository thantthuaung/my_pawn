# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""14 Dec 2026: one copy of the app at a time (pawnshop/ui/one_copy.py, app.main), what
tests/test_one_copy.py checks with a real second process as the open copy."""

FILES = ["tests/test_one_copy.py"]
C = "pawnshop/ui/one_copy.py"
A = "pawnshop/app.py"
BREAKS = [
    ("No lock: every press of the icon opens another copy", C,
     "    if lock.tryLock(wait_ms):\n", "    if lock.tryLock(wait_ms) or True:\n",
     ["test_a_second_start_brings_the_open_window_forward", "test_the_practice_app_and_the_real_one",
      "test_the_app_opened_twice_from_its_icon_is_one_app"]),
    ("A minimized app stays on the taskbar", C,
     "        window.setWindowState((state & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)\n",
     "        pass\n",
     ["test_a_second_start_brings_the_open_window_forward"]),
    ("The practice app and the real one open together", C,
     "    if their_kind != kind:  # the practice app", "    if False:  # the practice app",
     ["test_the_practice_app_and_the_real_one"]),
    ("A copy that isn't answering is taken as gone: a second copy opens on top of it", C,
     "        tell(s.ALREADY_OPEN_NOT_ANSWERING)\n        return NOT_ANSWERING\n",
     "        return Held(None, folder, kind)\n",
     ["test_a_copy_that_isnt_answering_is_never_opened_twice"]),
    # Both ways a crashed copy's line is cleared (on the Mac, the access option alone replaces a left file)
    ("A crashed copy's line is left: the next copy can't open its own", C,
     "        QLocalServer.removeServer(name)  # one left by a copy that crashed: this copy has the lock, so none is in use\n"
     "        server = QLocalServer()\n        # This Windows user's only (on the Mac, it also replaces a line's file left by a crash)\n"
     "        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)\n",
     "        server = QLocalServer()\n",
     ["test_after_a_crash_the_next_start_opens"]),
    ("A lock from another computer is kept for ever", C,
     "    return host != QSysInfo.machineHostName() and machine != ours\n", "    return False\n",
     ["test_a_lock_from_another_computer_is_cleared"]),
    ("Started again by itself, it doesn't wait for the old copy", C,
     "    if lock.tryLock(wait_ms):\n", "    if lock.tryLock(0):\n",
     ["test_started_again_by_itself_it_waits_for_the_old_copy_to_close"]),
    ("The app says it was started again but asks for no wait", A,
     "wait_ms=one_copy.RESTART_WAIT_MS if args.restarted else 0", "wait_ms=0",
     ["test_the_app_asks_for_its_turn_before_anything_else"]),
    ("The app never asks for its turn", A,
     "    held = one_copy.claim(db_path.parent,", "    held = one_copy.Held(None, db_path.parent, 'real') or one_copy.claim(db_path.parent,",
     ["test_the_app_opened_twice_from_its_icon_is_one_app", "test_the_app_asks_for_its_turn_before_anything_else"]),
    ("The practice icon's app is taken as the real one", A,
     "one_copy.PRACTICE if args.sample else one_copy.REAL", "one_copy.REAL",
     ["test_the_app_asks_for_its_turn_before_anything_else"]),
]
