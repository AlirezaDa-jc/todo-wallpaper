import sys

if sys.platform == "win32":
    from core.wallpaper_windows import WallpaperManager
elif sys.platform == "darwin":
    from core.wallpaper_macos import WallpaperManager
else:
    raise RuntimeError("Todo Wallpaper supports Windows and macOS.")
