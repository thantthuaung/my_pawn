# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The start-up intro (spec 6.9): it plays while the app opens, a click or a key skips
straight to the Counter, it holds on the logo while the database is still being
brought up to date, and the Counter opens after it. Its frames match the reference
(design/axora/frames); how fast it paints is for scripts/time_lists.py, not the tests."""
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from pawnshop import app as app_module
from pawnshop import backup, db, security
from pawnshop.repo import Repo
from pawnshop.ui import axora, intro
from pawnshop.ui import strings as s
from pawnshop.ui.intro import FINISH, HOLD, Intro, Scene
from pawnshop.ui.main_window import MIN_HEIGHT, MIN_WIDTH

FRAMES = Path(__file__).parent.parent / "design" / "axora" / "frames"


class Clock:
    """A clock the test moves on by hand."""

    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def play(startup_or_intro, seconds, step=.04):
    """Move the intro on by `seconds` of its time, a frame at a time."""
    intro_ = getattr(startup_or_intro, "intro", startup_or_intro)
    clock = intro_._clock
    intro_.tick()
    for _ in range(round(seconds / step)):
        clock.now += step
        intro_.tick()


def wait_for(qapp, done, seconds=10):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(.005)


@pytest.fixture
def opening(qapp, tmp_path):
    """The app opening with a new database: the intro over the main window, built."""
    startups = []

    def open_(db_path=None, wait=True):
        if db_path is None:  # a shop with its password set, so the Counter opens first
            db_path = tmp_path / "pawnshop.db"
            conn = db.connect(db_path)
            Repo(conn).set_password(*security.hash_password("1234"), "Set for the test")
            conn.close()
        startup = app_module.Startup(db_path, sample=False, clock=Clock())
        startups.append(startup)
        if wait:
            wait_for(qapp, lambda: startup.window is not None or startup.failed)
        return startup

    yield open_
    for startup in startups:
        startup.intro.finish()
        if startup.window:
            startup.window.close()
            startup.boss.close()
        if startup.conn:
            startup.conn.close()
    qapp.processEvents()


def test_the_intro_plays_and_then_the_counter_opens(qapp, opening):
    startup = opening()
    intro_, window = startup.intro, startup.window
    assert intro_.running and not intro_.done
    assert intro_.overlay.isVisible() and intro_.overlay.geometry() == window.rect()
    assert window.isVisible() and window.pages.currentWidget() is window.counter  # waiting beneath
    finished = []
    intro_.finished.connect(lambda: finished.append(True))
    play(startup, 3.0)
    assert 2.9 < intro_.t < 3.1 and not finished
    play(startup, FINISH - 3.0 - .1)
    assert not finished and intro_.overlay.isVisible()  # the logo still blurring away
    assert intro_.held == 0  # it was ready: no waiting on the logo
    play(startup, .2)  # the logo has gone: the Counter, at once
    assert finished and intro_.t == FINISH and intro_.done and intro_.overlay is None and intro_.alone is None
    qapp.processEvents()
    assert window.isVisible() and window.pages.currentWidget() is window.counter


def test_a_click_skips_straight_to_the_counter(qapp, opening):
    startup = opening()
    play(startup, 1.0)
    overlay = startup.intro.overlay
    QTest.mouseClick(overlay, Qt.MouseButton.LeftButton)
    assert startup.intro.done and startup.intro.overlay is None
    assert startup.window.pages.currentWidget() is startup.window.counter


def test_any_key_skips_and_reaches_nothing_beneath(qapp, opening):
    startup = opening()
    play(startup, 2.0)
    box = startup.window.counter.date_input.edit
    QTest.keyClick(box, Qt.Key.Key_1)  # a key meant to skip, not to type
    assert startup.intro.done and startup.intro.overlay is None
    assert box.text() == ""
    QTest.keyClick(box, Qt.Key.Key_1)  # after the intro, keys type again
    assert box.text() == "1"


def test_a_shortcut_only_skips(qapp, opening):
    startup = opening()
    window = startup.window
    QTest.keyPress(window, Qt.Key.Key_Control)  # Ctrl alone (or Alt, as in Alt+Tab) does not skip
    assert not startup.intro.done
    QTest.keyClick(window, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)  # Ctrl+2 would open Night entry
    assert startup.intro.done and window.tab_bar.currentIndex() == 0
    QTest.keyClick(window, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)  # now it does
    assert window.tab_bar.currentIndex() == 1


def test_a_click_before_the_window_is_built_shows_the_counter_as_soon_as_it_is(qapp, opening):
    startup = opening(wait=False)
    QTest.mouseClick(startup.intro.alone, Qt.MouseButton.LeftButton)
    assert startup.intro.skipped and not startup.intro.done
    wait_for(qapp, lambda: startup.intro.done)
    assert startup.window.isVisible() and startup.intro.alone is None


def test_it_holds_on_the_logo_until_the_app_is_ready(qapp, shop):
    """A long database upgrade: the finished logo waits at 6.8 s, then the ending plays."""
    clock = Clock()
    waiting = Intro(clock)
    waiting.show_alone(s.APP_TITLE, (MIN_WIDTH, MIN_HEIGHT))
    waiting.start()
    try:
        play(waiting, 9.0)
        assert waiting.t == HOLD and 2.1 < waiting.held < 2.3 and waiting.waiting and not waiting.done
        waiting.over(shop.window)  # loaded: the main window is built
        play(waiting, .2)
        assert waiting.t > HOLD and not waiting.done
        play(waiting, FINISH - HOLD)
        assert waiting.done and waiting.alone is None and waiting.overlay is None
    finally:
        waiting.finish()


def test_the_window_cannot_be_closed_while_the_database_opens(qapp):
    clock = Clock()
    alone = Intro(clock)
    view = alone.show_alone(s.APP_TITLE, (MIN_WIDTH, MIN_HEIGHT))
    try:
        assert view.isVisible() and view.windowTitle() == "Pawn Shop Counter"
        view.close()
        assert view.isVisible()
    finally:
        alone.finish()
    assert not view.isVisible()


def test_a_database_too_new_closes_the_intro_and_says_so(qapp, opening, tmp_path, monkeypatch):
    path = tmp_path / "newer.db"
    conn = db.connect(path)
    conn.execute("UPDATE settings SET value = '99' WHERE key = 'schema_version'")
    conn.close()
    said = []
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text: said.append(text))
    startup = opening(path)
    assert startup.failed and startup.window is None and startup.intro.done
    assert said == [s.DATABASE_TOO_NEW]


def test_without_a_copy_before_an_upgrade_it_says_so_and_changes_nothing(qapp, opening, tmp_path, monkeypatch):
    from test_add_money import version_11_database

    path = tmp_path / "older.db"
    version_11_database(path)

    def no_room(*args):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backup, "before_upgrade_copy", no_room)
    said = []
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text: said.append(text))
    startup = opening(path)
    assert startup.failed and startup.window is None and said == [s.DATABASE_NO_COPY]
    conn = db.sqlite3.connect(path)
    assert conn.execute("SELECT value FROM settings WHERE key = 'schema_version'").fetchone()[0] == "11"
    conn.close()


def test_the_corner_shows_the_app_version():
    assert s.INTRO_VERSION == "V1.0"


# ------------------------------------------------------------ the picture

def frame(t, scene=None, size=(1366, 690)):
    image = QImage(*size, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(image)
    (scene or Scene()).paint(p, *size, t)
    p.end()
    return image


def mean_difference(a, b):
    """The average difference of two pictures, in colour levels (0–255)."""
    diff = a.convertToFormat(QImage.Format.Format_RGB32)
    p = QPainter(diff)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    p.drawImage(0, 0, b.convertToFormat(QImage.Format.Format_RGB32))
    p.end()
    one = diff.scaled(1, 1, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    c = one.pixelColor(0, 0)
    return (c.red() + c.green() + c.blue()) / 3


@pytest.mark.parametrize("t", [1.5, 3.3, 5.5])
def test_the_frames_match_the_reference(qapp, t):
    """design/axora/frames, rendered by a browser from axora-intro.html at 1366 × 690."""
    reference = QImage(str(FRAMES / f"t{t:04.1f}.png"))
    assert mean_difference(frame(t), reference) < 2


WORD_AREA, LOGO_AREA = (470, 360, 900, 490), (430, 130, 940, 540)  # x0, y0, x1, y1 at 1366 × 690


def frame_at_scale(t, ratio):
    """The intro at t on a screen scaled by `ratio` (a Retina Mac: 2; Windows at 125% or
    150%), brought back to 1366 × 690 to compare."""
    image = QImage(round(1366 * ratio), round(690 * ratio), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    p = QPainter(image)
    Scene().paint(p, 1366, 690, t)
    p.end()
    image = image.scaled(1366, 690, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    image.setDevicePixelRatio(1)
    return image


def shape(image, area):
    """The bright thing in `area`: its centre (x, y), how far it spreads and how much light
    it gives, from how much brighter each pixel is than the area's edge."""
    x0, y0, x1, y1 = area
    points = [(x, y, sum(image.pixelColor(x, y).getRgb()[:3]) / 3) for y in range(y0, y1, 2) for x in range(x0, x1, 2)]
    edge = sorted(v for x, y, v in points if x in (x0, x1 - 2) or y in (y0, y1 - 2))
    background = edge[len(edge) // 2] + 6
    weights = [(x, y, max(0.0, v - background)) for x, y, v in points]
    light = sum(w for _, _, w in weights)
    cx, cy = sum(x * w for x, _, w in weights) / light, sum(y * w for _, y, w in weights) / light
    spread = (sum(((x - cx) ** 2 + (y - cy) ** 2) * w for x, y, w in weights) / light) ** .5
    return cx, cy, spread, light


@pytest.mark.parametrize("t, area", [(4.2, WORD_AREA), (4.95, WORD_AREA), (6.88, LOGO_AREA), (7.3, LOGO_AREA)])
def test_the_word_and_logo_are_the_same_on_sharper_screens(qapp, t, area):
    """AXORA blurred (4.2 s) and nearly sharp (4.95 s), and the logo starting to blur away
    (6.88 s) and blurred (7.3 s): the same size, place and light at 125%, 150% and 200% as
    at 100%. (They were once drawn at half size, up and to the left, on a sharper screen.)"""
    x, y, spread, light = shape(frame_at_scale(t, 1), area)
    for ratio in (1.25, 1.5, 2):
        x2, y2, spread2, light2 = shape(frame_at_scale(t, ratio), area)
        assert abs(x2 - x) < 1.5 and abs(y2 - y) < 1.5, ratio
        assert abs(spread2 / spread - 1) < .03 and abs(light2 / light - 1) < .06, ratio


def test_the_intro_ends_when_the_logo_has_gone(qapp):
    """At FINISH (7.74 s) the logo and the corner labels have blurred away and only the dark
    background is left; then the intro ends and the Counter is simply there (no fade, no rise)."""

    def brightest(image, area):
        x0, y0, x1, y1 = area
        return max(sum(image.pixelColor(x, y).getRgb()[:3]) / 3 for y in range(y0, y1, 2) for x in range(x0, x1, 2))

    corners = (20, 20, 220, 40)
    assert brightest(frame(6.0), LOGO_AREA) > 200 and brightest(frame(6.0), corners) > 70  # AXORA, the labels
    end = frame(FINISH)
    assert brightest(end, LOGO_AREA) < 100 and brightest(end, corners) < 40
    assert FINISH == pytest.approx(7.744)


def test_the_dark_glow_is_dithered_and_the_bare_background_is_exact(qapp):
    """Painted at 16 bits with a level of noise, so no rings; where nothing shines, exactly the navy."""
    image = frame(5.5)
    assert image.pixelColor(5, 5) == QColor("#0B1220") and image.pixelColor(5, 400) == QColor("#0B1220")
    row = {image.pixelColor(x, 300).blue() for x in range(400, 440)}
    assert len(row) >= 2  # grain, not one flat band


def test_a_slow_pc_gets_a_simpler_blur_before_frames_drop(qapp):
    clock = Clock()
    slow = Intro(clock)
    slow.running = True
    for _ in range(intro.Pace.FRAMES):
        slow.painted(.040)
    assert slow.scene.quality == 1
    for _ in range(intro.Pace.FRAMES):
        slow.painted(.040)
    assert slow.scene.quality == 0
    assert mean_difference(frame(4.2, slow.scene), QImage(str(FRAMES / "t04.2.png"))) < 6  # no blur, still the intro


@pytest.mark.parametrize("sigma", [2, 5, 8, 12, 15])
def test_the_blur_spreads_like_css(qapp, sigma):
    """A sharp edge blurred: from 10% to 90% takes 2.56 sigma, as a Gaussian's would."""
    width, height = 700, 300
    edge = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    edge.fill(Qt.GlobalColor.transparent)
    p = QPainter(edge)
    p.fillRect(QRectF(100, 0, 307.3 - 100, height), QColor("white"))
    p.end()
    out = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    axora.draw_blurred(p, QRectF(0, 0, width, height), axora.blur(edge, sigma))
    p.end()
    row = [out.pixelColor(x, height // 2).alphaF() for x in range(width)]

    def crossing(level):
        x = next(x for x in range(200, width - 1) if row[x] >= level > row[x + 1])
        return x + (row[x] - level) / (row[x] - row[x + 1])

    measured = (crossing(.1) - crossing(.9)) / 2.563
    assert abs(measured / sigma - 1) < .12


@pytest.mark.parametrize("ratio", [1.25, 1.5, 2])
@pytest.mark.parametrize("sigma", [.4, 3, 12])
def test_the_blur_is_the_same_on_a_sharper_screen(qapp, ratio, sigma):
    """The same blur in the same place whatever the screen's scale: the word, the logo and
    the A's drop shadow (also in About) all use it. Measured in CSS px."""
    width, height = 700, 200
    edge = axora.new_image(width, height, ratio)
    p = QPainter(edge)
    p.fillRect(QRectF(100, 0, 307.3 - 100, height), QColor("white"))
    p.end()
    out = axora.new_image(width, height, ratio)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    axora.draw_blurred(p, QRectF(0, 0, width, height), axora.blur(edge, sigma))
    p.end()
    row = [out.pixelColor(x, out.height() // 2).alphaF() for x in range(out.width())]

    def crossing(level):  # in CSS px, from the pixels' centres
        x = next(x for x in range(round(200 * ratio), out.width() - 1) if row[x] >= level > row[x + 1])
        return (x + .5 + (row[x] - level) / (row[x] - row[x + 1])) / ratio

    assert row[round(150 * ratio)] > .98 and row[round(450 * ratio)] < .02  # all of it, full size
    assert abs(crossing(.5) - 307.3) < .75
    if sigma >= 2:
        assert abs((crossing(.1) - crossing(.9)) / 2.563 / sigma - 1) < .12


def test_the_about_box_has_the_crystal_a_above_the_name(shop):
    shop.window.about_button.click()
    shop.settle()
    dialog = shop.window.about
    crystal, room = dialog.crystal, dialog.crystal_room
    assert not crystal.pixmap().isNull() and crystal.isVisible()
    names = [label for label in dialog.findChildren(type(crystal)) if label.text() == "Pawn Shop Counter"]
    assert room.geometry().bottom() < names[0].geometry().top()
    assert room.geometry().center().x() - 30 < crystal.geometry().center().x() < room.geometry().center().x() + 30
    dialog.close()



def test_the_timing_command_times_the_intro(qapp):
    """scripts/time_lists.py's last line, with a few frames so it is quick."""
    from scripts.time_lists import time_intro

    fps, at = time_intro(frames_per_second=5)
    assert fps > 0 and 0 <= at <= FINISH
