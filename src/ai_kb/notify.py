"""Cross-platform desktop notifications.

Used to alert the user when the secret scanner finds a hit — these can fire from
a pre-commit hook or an unattended scheduled run, where stderr is never seen.
Best-effort: notification failures never raise into the caller.
"""

from __future__ import annotations

import shutil
import subprocess
import sys


def notify(title: str, message: str) -> bool:
    """Show a desktop notification. Returns True if a backend accepted it.

    Never raises: a missing notifier or a failed call just returns False so the
    security path (scan/abort) is unaffected.
    """
    try:
        if sys.platform == "darwin":
            return _notify_macos(title, message)
        if sys.platform == "win32":
            return _notify_windows(title, message)
        return _notify_linux(title, message)
    except Exception:
        return False


def _notify_macos(title: str, message: str) -> bool:
    script = f'display notification {_osa(message)} with title {_osa(title)} sound name "Basso"'
    result = subprocess.run(
        ["osascript", "-e", script], capture_output=True, text=True, check=False
    )
    return result.returncode == 0


def _notify_windows(title: str, message: str) -> bool:
    # PowerShell toast via Windows.UI.Notifications; falls back silently on older
    # hosts. Strings are passed as args, not interpolated into the script body.
    ps = (
        "param($t,$m)\n"
        "[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]>$null;"
        "$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent("
        "[Windows.UI.Notifications.ToastTemplateType]::ToastText02);"
        "$n=$x.GetElementsByTagName('text');"
        "$n.Item(0).AppendChild($x.CreateTextNode($t))>$null;"
        "$n.Item(1).AppendChild($x.CreateTextNode($m))>$null;"
        "$toast=[Windows.UI.Notifications.ToastNotification]::new($x);"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('ai-kb').Show($toast)"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps, "-t", title, "-m", message],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def _notify_linux(title: str, message: str) -> bool:
    if shutil.which("notify-send") is None:
        return False
    result = subprocess.run(
        ["notify-send", "-u", "critical", title, message],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def _osa(value: str) -> str:
    """Quote a string as an AppleScript literal."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
