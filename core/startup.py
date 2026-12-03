import plistlib
import sys
from pathlib import Path

if sys.platform == "win32":
    from core.startup_windows import is_startup_enabled, set_startup_enabled

    STARTUP_LABEL = "Start with Windows"
else:
    STARTUP_LABEL = "Start at login"
    LOGIN_AGENT_LABEL = "com.todowallpaper.app"
    LOGIN_AGENT = Path.home() / "Library" / "LaunchAgents" / f"{LOGIN_AGENT_LABEL}.plist"

    def is_startup_enabled():
        return LOGIN_AGENT.is_file()

    def set_startup_enabled(enabled):
        if not enabled:
            LOGIN_AGENT.unlink(missing_ok=True)
            return

        arguments = [sys.executable]
        if not getattr(sys, "frozen", False):
            arguments.append(str(Path(__file__).resolve().parent.parent / "main.py"))

        LOGIN_AGENT.parent.mkdir(parents=True, exist_ok=True)
        LOGIN_AGENT.write_bytes(plistlib.dumps({
            "Label": LOGIN_AGENT_LABEL,
            "ProgramArguments": arguments,
            "RunAtLoad": True,
        }))
