"""
Entry point for the FileDestroyer application.

This module initializes the application by starting a local HTTP server in a background thread
and launching the frontend UI using PyWebView. If PyWebView is not installed, it gracefully
falls back to opening the application in the user's default web browser.

The architecture ensures that the Python backend (HTTP server) runs completely offline
and handles all filesystem operations, while the frontend UI communicates with it
via REST API endpoints.
"""

import os
import sys
import glob
import threading
import time
import socket
import webbrowser
from src import helpers, window_api
import logging
from src import logger_config
import subprocess
import ctypes

logger = logging.getLogger(__name__)

# -------------------------------------------------------------------------
# Set AppUserModelID for Windows Taskbar Icon Grouping
# -------------------------------------------------------------------------
# By setting an explicit AppUserModelID, Windows knows this process belongs
# to our application rather than generic Python, allowing it to use our
# custom icon and group correctly in the taskbar when pinned.
try:
    if sys.platform == 'win32':
        myappid = 'jlaughlin.filedestroyer.app.1' # Arbitrary unique ID
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
except Exception as e:
    logger.warning("Could not set AppUserModelID: %s", e)

# -------------------------------------------------------------------------
# Orphaned Executable Cleanup
# -------------------------------------------------------------------------
# When performing an in-place "executable" auto-update, the application renames
# its current running executable to "*_old.exe" so the new executable can take its place.
# We attempt to clean up any left-over "_old.exe" files on startup.
try:
    # Determine the directory where the application is running.
    # 'sys.frozen' is set by PyInstaller when running as a compiled binary.
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.getcwd()
    old_exes = glob.glob(os.path.join(exe_dir, "*_old.exe"))
    for old_exe in old_exes:
        try:
            os.remove(old_exe)
        except OSError:
            # The old executable might still be running/locked briefly, so we silently ignore failures.
            pass
except (socket.error, OSError) as e:
    logger.error("Cleanup error: %s", e)

# -------------------------------------------------------------------------
# PyWebView Initialization
# -------------------------------------------------------------------------
# We attempt to import webview gracefully to allow the application to still function
# (via a standard web browser) if the pywebview library is missing from the environment.
try:
    import webview
    PYWEBVIEW_AVAILABLE = True
except ImportError:
    PYWEBVIEW_AVAILABLE = False
    logger.warning("'pywebview' library is not installed.")


def find_free_port() -> int:
    """
    Finds and returns an available, unprivileged network port on the local machine.

    This ensures that the local HTTP server can always start, even if a default
    port (like 8080) is already in use by another application.

    Returns:
        int: A free port number.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        # Binding to port 0 lets the OS automatically assign an available port
        s.bind(('', 0))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return s.getsockname()[1]


def main():
    """
    Main application loop.

    Responsibilities:
    1. Discovers a free local port.
    2. Starts the WebAppAPIHandler HTTP server on a background daemon thread.
    3. Launches the PyWebView native window (or falls back to a web browser).
    4. Handles graceful shutdown of the HTTP server when the UI window is closed.
    """
    logger.info("--- File Destroyer (Airgapped / Offline Edition) ---")

    port = find_free_port()

    # Spawn the backend server as a separate process
    backend_proc = subprocess.Popen([sys.executable, "-m", "src.backend_server", str(port)])

    app_url = f"http://127.0.0.1:{port}"
    logger.info("Backend Server spawned securely on %s", app_url)
    
    # Wait for the backend to come online
    import urllib.request
    import urllib.error
    for _ in range(50):
        try:
            urllib.request.urlopen(app_url, timeout=0.5)
            break
        except urllib.error.URLError:
            time.sleep(0.1)

    if PYWEBVIEW_AVAILABLE:
        logger.info("Launching native window via PyWebView...")

        # Locate the application icon for the OS taskbar and window title
        icon_path = helpers.get_asset_path(os.path.join('static', 'images', 'icon.ico'))

        # Instantiate the JS-to-Python bridge object
        win_api = window_api.WindowAPI()
        win_api.set_backend_info(backend_proc, port)

        # Create a borderless (frameless) native window utilizing the OS's built-in web engine
        # (e.g., WebView2 on Windows, WebKit on macOS).
        webview.create_window(
            'File Destroyer',
            app_url,
            width=1280,
            height=800,
            background_color='#030712', # Matches the dark mode background in tailwind
            frameless=True,             # Hide default OS titlebar for custom styling
            easy_drag=False,            # Disable default dragging (handled by custom titlebar)
            js_api=win_api              # Expose WindowAPI methods to JavaScript frontend
        )

        # Launch the application event loop (this call blocks until the window is closed)
        if os.path.exists(icon_path):
            webview.start(icon=icon_path)
        else:
            webview.start()
    else:
        # Fallback mechanism if pywebview is missing
        logger.info("'pywebview' not found. Falling back to default web browser.")
        logger.info("Tip: Run 'pip install pywebview' for a native app experience.")
        webbrowser.open(app_url)
        logger.info("Web Engine running. Close terminal or press Ctrl+C to exit.")

        # Keep the main thread alive so the background daemon thread continues to serve requests
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            # Allow user to cleanly exit via Ctrl+C in terminal
            pass

    # This code executes after the webview window is closed (or Ctrl+C is caught)
    logger.info("Shutting down backend gracefully...")
    backend_proc.terminate()
    backend_proc.wait()


if __name__ == "__main__":
    main()
