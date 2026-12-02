import logging
import sys
import traceback

from PySide6.QtWidgets import QApplication, QMessageBox

from components.theme import apply_theme, build_stylesheet
from components.tray import make_app_icon
from core.app_config import APP_NAME, DATA_DIR, DATABASE_PATH, LOG_DIR
from core.autostart import AutoStart
from core.single_instance import SingleInstance
from database.errors import DatabaseError
from main_window import MainWindow


def _selftest(args: list[str]) -> int:
    """`--selftest <result file>`: verify the installation and write a report."""
    i = args.index("--selftest")
    out = args[i + 1] if len(args) > i + 1 else None
    app = QApplication.instance() or QApplication(sys.argv)   # noqa: F841
    try:
        from core.selftest import run_selftest
        lines = run_selftest()
    except Exception:
        lines = ["FAIL selftest crashed:", traceback.format_exc()]
    ok = not any(line.startswith("FAIL") for line in lines)
    text = "\n".join(lines) + ("\nSELFTEST OK" if ok else "\nSELFTEST FAILED") + "\n"
    if out:
        with open(out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 0 if ok else 1


def main() -> int:
    args = sys.argv[1:]
    if "--selftest" in args:
        return _selftest(args)

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=LOG_DIR / "app.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(make_app_icon())
    app.setStyleSheet(build_stylesheet())

    # Two copies would both check systems and both write the workbook.
    lock = SingleInstance(DATA_DIR / ".monitor.lock")
    if not lock.acquire():
        QMessageBox.information(
            None, APP_NAME,
            f"{APP_NAME} is already running.\n\nLook for its icon in the system tray "
            "(next to the clock) and double-click it to open the window.")
        return 0

    try:
        window = MainWindow(autostart_monitoring=True, use_tray=True)
    except DatabaseError as e:
        logging.exception("Cannot open database")
        QMessageBox.critical(
            None, APP_NAME,
            f"The Excel database could not be opened:\n\n{e}\n\n{DATABASE_PATH}\n\n"
            "Close the file if it is open in Excel, or restore it from a backup. "
            "The file was not modified.")
        lock.release()
        return 1

    window.context.autostart = AutoStart()
    try:
        apply_theme(window.context.settings.get("theme"))
    except DatabaseError:
        pass
    # With a tray icon the app lives on after the window is closed; without
    # one, closing the window must end the program.
    app.setQuitOnLastWindowClosed(not window.tray_active)
    app.aboutToQuit.connect(window.context.monitor.stop)   # also on sign-out/shutdown

    if "--minimized" in args and window.tray_active:
        logging.info("Started minimized to the system tray")
    else:
        window.show()
    code = app.exec()
    lock.release()
    return code


if __name__ == "__main__":
    sys.exit(main())
