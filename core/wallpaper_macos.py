from ctypes import CDLL, Structure, c_uint8, c_uint32, c_void_p
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from AppKit import (
    NSColor,
    NSColorSpace,
    NSScreen,
    NSWorkspace,
    NSWorkspaceDesktopImageAllowClippingKey,
    NSWorkspaceDesktopImageFillColorKey,
    NSWorkspaceDesktopImageScalingKey,
)
from Foundation import NSURL


class CFUUIDBytes(Structure):
    _fields_ = [("value", c_uint8 * 16)]


color_sync = CDLL("/System/Library/Frameworks/ColorSync.framework/ColorSync")
core_foundation = CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")

color_sync.CGDisplayCreateUUIDFromDisplayID.argtypes = [c_uint32]
color_sync.CGDisplayCreateUUIDFromDisplayID.restype = c_void_p
core_foundation.CFUUIDGetUUIDBytes.argtypes = [c_void_p]
core_foundation.CFUUIDGetUUIDBytes.restype = CFUUIDBytes
core_foundation.CFRelease.argtypes = [c_void_p]
core_foundation.CFRelease.restype = None


def display_uuid(display_id):
    uuid = color_sync.CGDisplayCreateUUIDFromDisplayID(display_id)
    if not uuid:
        raise RuntimeError(f"Could not identify macOS display {display_id}.")
    try:
        return str(UUID(bytes=bytes(core_foundation.CFUUIDGetUUIDBytes(uuid).value)))
    finally:
        core_foundation.CFRelease(uuid)


@dataclass
class MacMonitor:
    monitor_id: str
    device_name: str
    width: int
    height: int
    screen: NSScreen


class WallpaperManager:
    def __init__(self):
        self.workspace = NSWorkspace.sharedWorkspace()

    def get_monitors(self):
        monitors = []
        for screen in NSScreen.screens():
            display = screen.deviceDescription()["NSScreenNumber"]
            size = screen.convertRectToBacking_(screen.frame()).size
            monitors.append(MacMonitor(
                monitor_id=display_uuid(int(display)),
                device_name=str(screen.localizedName()),
                width=round(size.width),
                height=round(size.height),
                screen=screen,
            ))
        return monitors

    def _get_screen(self, monitor_id):
        for monitor in self.get_monitors():
            if monitor.monitor_id == monitor_id:
                return monitor.screen
        raise RuntimeError(f"Display {monitor_id} is disconnected.")

    def capture_wallpaper(self, monitor_id):
        screen = self._get_screen(monitor_id)
        url = self.workspace.desktopImageURLForScreen_(screen)
        if url is None or not url.isFileURL() or not Path(str(url.path())).is_file():
            raise RuntimeError(
                f"macOS did not report a restorable wallpaper image for {screen.localizedName()}."
            )

        native_options = self.workspace.desktopImageOptionsForScreen_(screen) or {}
        options = {}
        for key in (NSWorkspaceDesktopImageScalingKey, NSWorkspaceDesktopImageAllowClippingKey):
            if key in native_options:
                options[str(key)] = int(native_options[key])

        color = native_options.get(NSWorkspaceDesktopImageFillColorKey)
        if color is not None:
            rgb = color.colorUsingColorSpace_(NSColorSpace.sRGBColorSpace())
            if rgb is not None:
                options[str(NSWorkspaceDesktopImageFillColorKey)] = [
                    rgb.redComponent(), rgb.greenComponent(), rgb.blueComponent(), rgb.alphaComponent()
                ]
        return {"path": str(url.path()), "options": options}

    def set_wallpaper(self, monitor_id, wallpaper_path, options=None):
        screen = self._get_screen(monitor_id)
        path = Path(wallpaper_path).resolve(strict=True)
        native_options = dict(options or {})
        color_key = str(NSWorkspaceDesktopImageFillColorKey)
        if color_key in native_options:
            native_options[color_key] = NSColor.colorWithSRGBRed_green_blue_alpha_(
                *native_options[color_key]
            )
        success, error = self.workspace.setDesktopImageURL_forScreen_options_error_(
            NSURL.fileURLWithPath_(str(path)), screen, native_options, None
        )
        if not success:
            raise OSError(str(error) if error else "macOS could not set the wallpaper.")

    def restore_wallpaper(self, monitor_id, snapshot):
        self.set_wallpaper(monitor_id, snapshot["path"], snapshot["options"])
