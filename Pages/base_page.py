from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class BasePage(QWidget):
    """Common page scaffold: title, subtitle and a content layout."""

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(28, 24, 28, 24)
        self.root.setSpacing(16)
        t = QLabel(title)
        t.setObjectName("PageTitle")
        self.root.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setObjectName("PageSubtitle")
            self.root.addWidget(s)


class PlaceholderPage(BasePage):
    """Honest placeholder for a page scheduled for a later phase."""

    def __init__(self, title: str, phase: int, parent=None):
        super().__init__(title, parent=parent)
        note = QLabel(f"This page will be implemented in Phase {phase}.")
        note.setObjectName("MutedText")
        self.root.addWidget(note)
        self.root.addStretch(1)
