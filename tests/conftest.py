import gc
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _destroy_qt_objects_on_the_gui_thread():
    """Windows built by a test sit in reference cycles (window -> service ->
    context -> pages -> window). If Python's cyclic GC runs in a background
    monitoring thread, the widgets are destroyed on the wrong thread and Qt
    aborts, at random. Collect on the GUI thread after every test instead."""
    yield
    gc.collect()
    app = QApplication.instance()
    if app is not None:
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
    gc.collect()
