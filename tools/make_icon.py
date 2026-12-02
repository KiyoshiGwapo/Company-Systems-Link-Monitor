"""Generate assets/icons/app.ico (used by PyInstaller for the EXE icon)."""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from components.tray import make_app_icon  # noqa: E402


def main() -> int:
    app = QApplication.instance() or QApplication([])
    out = ROOT / "assets" / "icons" / "app.ico"
    out.parent.mkdir(parents=True, exist_ok=True)
    ok = make_app_icon().pixmap(256, 256).toImage().save(str(out), "ICO")
    print(("wrote " if ok else "FAILED to write ") + str(out))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
