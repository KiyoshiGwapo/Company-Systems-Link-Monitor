"""Dark (default) and light themes."""

PALETTES = {
    "dark": {
        "bg": "#0f1419", "surface": "#171d26", "card": "#1e2631", "border": "#2a3342",
        "text": "#e6edf3", "text_muted": "#8b98a9", "accent": "#3b82f6",
        "sidebar": "#121821",
    },
    "light": {
        "bg": "#f3f5f8", "surface": "#ffffff", "card": "#ffffff", "border": "#d5dbe3",
        "text": "#1b2430", "text_muted": "#5b6878", "accent": "#2563eb",
        "sidebar": "#e8ecf1",
    },
}
PALETTE = PALETTES["dark"]   # kept for existing imports


def get_palette(theme: str) -> dict:
    return PALETTES.get(theme, PALETTES["dark"])


def build_stylesheet(theme: str = "dark") -> str:
    p = get_palette(theme)
    return f"""
    QMainWindow, QWidget {{
        background-color: {p['bg']};
        color: {p['text']};
        font-family: "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QLabel {{ background: transparent; }}
    #Sidebar {{
        background-color: {p['sidebar']};
        border-right: 1px solid {p['border']};
    }}
    #SidebarTitle {{
        font-size: 15px; font-weight: 600; padding: 18px 16px 14px 16px;
    }}
    #SidebarButton {{
        background: transparent; color: {p['text_muted']};
        text-align: left; padding: 10px 16px; border: none;
        border-left: 3px solid transparent; font-size: 13px;
    }}
    #SidebarButton:hover {{ background-color: {p['surface']}; color: {p['text']}; }}
    #SidebarButton:checked {{
        background-color: {p['card']}; color: {p['text']};
        border-left: 3px solid {p['accent']};
    }}
    #PageTitle {{ font-size: 22px; font-weight: 600; }}
    #PageSubtitle {{ color: {p['text_muted']}; }}
    #SectionTitle {{ font-size: 14px; font-weight: 600; }}
    #Card {{
        background-color: {p['card']};
        border: 1px solid {p['border']};
        border-radius: 12px;
    }}
    #CardTitle {{ color: {p['text_muted']}; font-size: 12px; }}
    #CardValue {{ font-size: 28px; font-weight: 700; }}
    #MutedText {{ color: {p['text_muted']}; }}
    QTableWidget {{
        background-color: {p['card']};
        alternate-background-color: {p['surface']};
        border: 1px solid {p['border']}; border-radius: 10px;
        gridline-color: transparent;
        selection-background-color: {p['border']};
        selection-color: {p['text']};
    }}
    QHeaderView::section {{
        background-color: {p['surface']}; color: {p['text_muted']};
        padding: 8px; border: none; border-bottom: 1px solid {p['border']};
        font-weight: 600;
    }}
    QLineEdit, QComboBox, QSpinBox, QDateEdit {{
        background-color: {p['surface']}; border: 1px solid {p['border']};
        border-radius: 6px; padding: 5px 8px;
    }}
    QPushButton {{
        background-color: {p['accent']}; color: white; border: none;
        border-radius: 6px; padding: 7px 14px;
    }}
    QPushButton:hover {{ background-color: #2563eb; }}
    QPushButton:disabled {{ background-color: {p['border']}; color: {p['text_muted']}; }}
    QScrollBar:vertical {{ background: {p['bg']}; width: 10px; }}
    QScrollBar::handle:vertical {{
        background: {p['border']}; border-radius: 5px; min-height: 24px;
    }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    """


def apply_theme(theme: str) -> None:
    """Re-style the running application."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet(build_stylesheet(theme))
