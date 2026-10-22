import os

# Draw the screens off screen, so the UI tests need no monitor.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    from pawnshop import app as app_module

    app = QApplication.instance() or QApplication([])
    app_module.apply_style(app)
    return app


@pytest.fixture
def shop(tmp_path, qapp):
    from helpers import Shop

    shop = Shop(tmp_path, qapp)
    yield shop
    shop.close()
