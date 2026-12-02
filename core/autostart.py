"""Start with Windows, using the current user's Run key (no admin rights)."""
import sys
from pathlib import Path

try:
    import winreg
except ImportError:   # not Windows
    winreg = None

from core import app_config

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "CompanySystemsLinkMonitor"


class AutoStartError(Exception):
    pass


def build_command(frozen: bool, executable: str, script: str | None) -> str:
    """Command line stored in the Run key. Paths are quoted (they may contain
    spaces). `--minimized` starts the app in the system tray."""
    if frozen:
        return f'"{executable}" --minimized'
    pythonw = Path(executable).with_name("pythonw.exe")   # no console window
    exe = str(pythonw) if pythonw.exists() else executable
    return f'"{exe}" "{script}" --minimized'


def default_command() -> str:
    return build_command(bool(getattr(sys, "frozen", False)), sys.executable,
                         str(app_config.BASE_DIR / "main.py"))


class AutoStart:
    def __init__(self, key_path: str = RUN_KEY, value_name: str = VALUE_NAME):
        self.key_path = key_path
        self.value_name = value_name

    def _require_windows(self):
        if winreg is None:
            raise AutoStartError("Auto-start is only supported on Windows.")

    def command(self) -> str | None:
        if winreg is None:
            return None
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key_path, 0,
                                winreg.KEY_READ) as key:
                return winreg.QueryValueEx(key, self.value_name)[0]
        except OSError:
            return None

    def is_enabled(self) -> bool:
        return self.command() is not None

    def enable(self, command: str | None = None) -> None:
        self._require_windows()
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.key_path) as key:
                winreg.SetValueEx(key, self.value_name, 0, winreg.REG_SZ,
                                  command or default_command())
        except OSError as e:
            raise AutoStartError(f"Could not enable auto-start: {e}")

    def disable(self) -> None:
        self._require_windows()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.key_path, 0,
                                winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, self.value_name)
        except FileNotFoundError:
            return   # already off
        except OSError as e:
            raise AutoStartError(f"Could not disable auto-start: {e}")
