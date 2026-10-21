import os

# Draw the screens off screen, so the UI tests need no monitor.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
